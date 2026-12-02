// The fake engine and the signal checks are Unix-only (the release pipeline tests on Linux).
#![cfg(unix)]

//! Engine lifecycle against a fake process (`fake_engine.py`).

use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::mpsc::{self, Receiver};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use voicegui::engine::{Config, EngineError, EngineSpec, Supervisor};

static COUNTER: AtomicUsize = AtomicUsize::new(0);

/// Temporary test folder, deleted at the end.
struct Scratch(PathBuf);

impl Scratch {
    fn new(name: &str) -> Self {
        let n = COUNTER.fetch_add(1, Ordering::SeqCst);
        let dir = Path::new(env!("CARGO_TARGET_TMPDIR"))
            .join(format!("{name}-{}-{n}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        Scratch(dir)
    }

    fn pid(&self, name: &str) -> i32 {
        wait_until("the PID to be recorded", || self.0.join(name).exists());
        std::fs::read_to_string(self.0.join(name))
            .unwrap()
            .parse()
            .unwrap()
    }

    fn has(&self, name: &str) -> bool {
        self.0.join(name).exists()
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn fake_spec(mode: &str, dir: &Path) -> EngineSpec {
    EngineSpec {
        program: "/usr/bin/python3".into(),
        args: vec![Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("tests/fake_engine.py")
            .into()],
        env: vec![
            ("FAKE_MODE".into(), mode.into()),
            ("FAKE_DIR".into(), dir.into()),
        ],
        env_remove: vec![],
        cwd: None,
    }
}

const FAST: Config = Config {
    ready_timeout: Duration::from_secs(10),
    stop_grace: Duration::from_millis(800),
};

fn supervisor_with(config: Config, mode: &str, dir: &Path) -> (Supervisor, Receiver<EngineError>) {
    let (tx, rx) = mpsc::channel();
    let tx = Mutex::new(tx);
    let spec = fake_spec(mode, dir);
    let supervisor = Supervisor::new(
        config,
        move || Ok(spec.clone()),
        move |error| {
            let _ = tx.lock().unwrap().send(error);
        },
    );
    (supervisor, rx)
}

fn supervisor(mode: &str, dir: &Path) -> (Supervisor, Receiver<EngineError>) {
    supervisor_with(FAST, mode, dir)
}

/// Really alive: a zombie waiting to be reaped counts as dead.
fn alive(pid: i32) -> bool {
    match std::fs::read_to_string(format!("/proc/{pid}/stat")) {
        Ok(stat) => !stat
            .rsplit_once(") ")
            .is_some_and(|(_, rest)| rest.starts_with('Z') || rest.starts_with('X')),
        Err(_) => false,
    }
}

fn wait_until(what: &str, mut condition: impl FnMut() -> bool) {
    let deadline = Instant::now() + Duration::from_secs(10);
    while !condition() {
        assert!(Instant::now() < deadline, "tempo esgotado esperando {what}");
        thread::sleep(Duration::from_millis(10));
    }
}

#[test]
fn reports_the_ready_engine() {
    let dir = Scratch::new("ready");
    let (supervisor, _exits) = supervisor("ok", &dir.0);
    supervisor.start();
    let info = supervisor.info().unwrap();
    assert_eq!(info.base_url, "http://127.0.0.1:45678");
    assert_eq!(info.token, format!("token-{}", dir.pid("engine.pid")));
    // Asking again does not start another process.
    assert_eq!(supervisor.info().unwrap(), info);
    supervisor.shutdown();
}

#[test]
fn info_starts_the_engine_when_nobody_did() {
    let dir = Scratch::new("lazy");
    let (supervisor, _exits) = supervisor("ok", &dir.0);
    assert!(supervisor.info().is_ok());
}

#[test]
fn passes_environment_and_working_directory() {
    let dir = Scratch::new("env");
    let mut spec = fake_spec("report_env", &dir.0);
    spec.env.push(("HF_HUB_OFFLINE".into(), "1".into()));
    spec.env.push(("VOICEGUI_DATA_DIR".into(), "/dados".into()));
    spec.env_remove.push("PYTHONPATH".into());
    spec.cwd = Some(dir.0.clone());
    std::env::set_var("PYTHONPATH", "/should/not/arrive");
    let supervisor = Supervisor::new(FAST, move || Ok(spec.clone()), |_| {});
    supervisor.info().unwrap();
    let seen = std::fs::read_to_string(dir.0.join("env.json")).unwrap();
    assert!(seen.contains(r#""HF_HUB_OFFLINE": "1""#), "{seen}");
    assert!(seen.contains(r#""VOICEGUI_DATA_DIR": "/dados""#), "{seen}");
    assert!(seen.contains(r#""PYTHONPATH": null"#), "{seen}");
    assert!(seen.contains(dir.0.to_str().unwrap()), "{seen}");
}

#[test]
fn skips_noise_before_the_ready_line() {
    let dir = Scratch::new("noisy");
    let (supervisor, _exits) = supervisor("noisy", &dir.0);
    assert!(supervisor.info().is_ok());
}

#[test]
fn never_blocks_on_a_chatty_engine() {
    let dir = Scratch::new("flood");
    let (supervisor, _exits) = supervisor("flood", &dir.0);
    supervisor.info().unwrap();
    wait_until("stdout to be drained", || dir.has("flooded"));
    supervisor.shutdown();
    assert!(dir.has("clean_exit"));
}

#[test]
fn early_crash_returns_the_end_of_stderr() {
    let dir = Scratch::new("crash");
    let (supervisor, exits) = supervisor("crash_early", &dir.0);
    let error = supervisor.info().unwrap_err();
    assert!(
        error.message.contains("before it was ready"),
        "{}",
        error.message
    );
    assert!(error.message.contains('3'), "{}", error.message);
    assert!(
        error.log_tail.contains("ModuleNotFoundError"),
        "{}",
        error.log_tail
    );
    // A startup failure is answered by the command; it is not the "died" event.
    assert!(exits.recv_timeout(Duration::from_millis(300)).is_err());
    // The error stays available without retrying by itself.
    assert_eq!(supervisor.info().unwrap_err().message, error.message);
}

#[test]
fn missing_interpreter_explains_how_to_fix() {
    let spec = EngineSpec {
        program: "/nao/existe/python".into(),
        args: vec![],
        env: vec![],
        env_remove: vec![],
        cwd: None,
    };
    let supervisor = Supervisor::new(FAST, move || Ok(spec.clone()), |_| {});
    let error = supervisor.info().unwrap_err();
    assert!(
        error.message.contains("/nao/existe/python"),
        "{}",
        error.message
    );
    assert!(error.message.contains("Reinstall VoiceGui"), "{}", error.message);
}

#[test]
fn spec_errors_reach_the_caller() {
    let supervisor = Supervisor::new(FAST, || Err("no HOME".to_owned()), |_| {});
    assert_eq!(supervisor.info().unwrap_err().message, "no HOME");
}

#[test]
fn invalid_ready_line_fails_without_leaking_the_token() {
    let dir = Scratch::new("invalid");
    let (supervisor, _exits) = supervisor("invalid", &dir.0);
    let error = supervisor.info().unwrap_err();
    assert!(error.message.contains("port"), "{}", error.message);
    assert!(!format!("{error:?}").contains("secret"));
    let pid = dir.pid("engine.pid");
    wait_until("the invalid engine to be terminated", || !alive(pid));
}

#[test]
fn times_out_and_kills_a_silent_engine() {
    let dir = Scratch::new("hang");
    let config = Config {
        ready_timeout: Duration::from_millis(1500),
        ..FAST
    };
    let (supervisor, _exits) = supervisor_with(config, "hang", &dir.0);
    let started = Instant::now();
    let error = supervisor.info().unwrap_err();
    assert!(started.elapsed() >= Duration::from_millis(1400));
    assert!(started.elapsed() < Duration::from_secs(6));
    assert!(
        error.message.contains("was not ready"),
        "{}",
        error.message
    );
    assert!(
        error.log_tail.contains("loading forever"),
        "{}",
        error.log_tail
    );
    let pid = dir.pid("engine.pid");
    wait_until("the stuck engine to be terminated", || !alive(pid));
}

#[test]
fn unexpected_death_is_announced_with_the_log() {
    let dir = Scratch::new("die");
    let (supervisor, exits) = supervisor("die_after_ready", &dir.0);
    supervisor.info().unwrap();
    let event = exits.recv_timeout(Duration::from_secs(5)).unwrap();
    assert!(
        event.message.contains("unexpectedly"),
        "{}",
        event.message
    );
    assert!(event.message.contains('7'), "{}", event.message);
    assert!(
        event.log_tail.contains("died on purpose"),
        "{}",
        event.log_tail
    );
    assert_eq!(supervisor.info().unwrap_err().message, event.message);
    assert!(exits.recv_timeout(Duration::from_millis(300)).is_err());
}

#[test]
fn a_crashed_engine_leaves_no_children_behind() {
    let dir = Scratch::new("die-child");
    let (supervisor, exits) = supervisor("die_with_child", &dir.0);
    supervisor.info().unwrap();
    let child = dir.pid("child.pid");
    exits.recv_timeout(Duration::from_secs(5)).unwrap();
    wait_until("the orphan child to be terminated", || !alive(child));
}

#[test]
fn shutdown_closes_stdin_and_lets_the_engine_finish() {
    let dir = Scratch::new("graceful");
    let (supervisor, exits) = supervisor("ok", &dir.0);
    supervisor.info().unwrap();
    let pid = dir.pid("engine.pid");
    supervisor.shutdown();
    assert!(dir.has("clean_exit"), "the engine should have seen the EOF");
    assert!(!alive(pid));
    assert!(
        exits.try_recv().is_err(),
        "a requested stop is not an unexpected death"
    );
    // After shutting down, nothing restarts; shutting down again is harmless.
    assert!(supervisor.info().is_err());
    assert!(supervisor.restart().is_err());
    supervisor.shutdown();
}

#[test]
fn shutdown_also_removes_what_the_engine_left_running() {
    let dir = Scratch::new("leftover");
    let (supervisor, _exits) = supervisor("child", &dir.0);
    supervisor.info().unwrap();
    let child = dir.pid("child.pid");
    supervisor.shutdown();
    wait_until("the child to be terminated", || !alive(child));
}

#[test]
fn shutdown_kills_the_whole_group_of_a_stubborn_engine() {
    let dir = Scratch::new("stubborn");
    let (supervisor, _exits) = supervisor("stubborn", &dir.0);
    supervisor.info().unwrap();
    let (engine, child) = (dir.pid("engine.pid"), dir.pid("child.pid"));
    let started = Instant::now();
    supervisor.shutdown();
    assert!(started.elapsed() >= FAST.stop_grace);
    assert!(started.elapsed() < Duration::from_secs(5));
    wait_until("the group to be terminated", || !alive(engine) && !alive(child));
}

#[test]
fn dropping_the_supervisor_stops_the_engine() {
    let dir = Scratch::new("drop");
    let (supervisor, _exits) = supervisor("ok", &dir.0);
    supervisor.info().unwrap();
    let pid = dir.pid("engine.pid");
    drop(supervisor);
    assert!(!alive(pid));
}

#[test]
fn shutdown_during_startup_does_not_wait_for_the_timeout() {
    let dir = Scratch::new("early-shutdown");
    let (supervisor, _exits) = supervisor("hang", &dir.0);
    let supervisor = Arc::new(supervisor);
    supervisor.start();
    let pid = dir.pid("engine.pid");
    let waiter = {
        let supervisor = Arc::clone(&supervisor);
        thread::spawn(move || supervisor.info())
    };
    thread::sleep(Duration::from_millis(100));
    let started = Instant::now();
    supervisor.shutdown();
    assert!(waiter.join().unwrap().is_err());
    assert!(started.elapsed() < Duration::from_secs(5));
    assert!(!alive(pid));
}

#[test]
fn restart_replaces_the_process() {
    let dir = Scratch::new("restart");
    let (supervisor, exits) = supervisor("ok", &dir.0);
    let first = supervisor.info().unwrap();
    let old = dir.pid("engine.pid");
    let second = supervisor.restart().unwrap();
    assert_ne!(first.token, second.token);
    assert!(!alive(old));
    assert_eq!(supervisor.info().unwrap(), second);
    assert!(exits.recv_timeout(Duration::from_millis(300)).is_err());
}

#[test]
fn restart_recovers_after_a_failure() {
    let dir = Scratch::new("recover");
    let attempts = Arc::new(AtomicUsize::new(0));
    let path = dir.0.clone();
    let counter = Arc::clone(&attempts);
    let supervisor = Supervisor::new(
        FAST,
        move || {
            let first = counter.fetch_add(1, Ordering::SeqCst) == 0;
            Ok(fake_spec(if first { "crash_early" } else { "ok" }, &path))
        },
        |_| {},
    );
    assert!(supervisor.info().is_err());
    assert!(supervisor.restart().is_ok());
    assert!(supervisor.info().is_ok());
    assert_eq!(attempts.load(Ordering::SeqCst), 2);
}

#[test]
fn concurrent_restarts_leave_a_single_engine() {
    let dir = Scratch::new("concurrent");
    let (supervisor, _exits) = supervisor("ok", &dir.0);
    let supervisor = Arc::new(supervisor);
    supervisor.info().unwrap();
    let threads: Vec<_> = (0..4)
        .map(|_| {
            let supervisor = Arc::clone(&supervisor);
            thread::spawn(move || supervisor.restart())
        })
        .collect();
    for handle in threads {
        assert!(handle.join().unwrap().is_ok());
    }
    let current = supervisor.info().unwrap();
    let survivor: i32 = current.token.trim_start_matches("token-").parse().unwrap();
    assert!(alive(survivor));
    assert_eq!(engines_using(&dir.0), vec![survivor]);
}

/// PIDs of the live fake engines that belong to this test.
fn engines_using(dir: &Path) -> Vec<i32> {
    let marker = format!("FAKE_DIR={}", dir.display());
    let mut found: Vec<i32> = std::fs::read_dir("/proc")
        .unwrap()
        .filter_map(|entry| entry.ok()?.file_name().to_str()?.parse().ok())
        .filter(|&pid| alive(pid))
        .filter(|pid| {
            std::fs::read(format!("/proc/{pid}/environ"))
                .is_ok_and(|env| env.split(|&b| b == 0).any(|v| v == marker.as_bytes()))
        })
        .collect();
    found.sort_unstable();
    found
}

#[test]
fn the_engine_outlives_the_thread_that_asked_for_it() {
    // PR_SET_PDEATHSIG applies to the THREAD that created the process: the supervisor thread creates it.
    let dir = Scratch::new("thread");
    let (supervisor, exits) = supervisor("ok", &dir.0);
    let supervisor = Arc::new(supervisor);
    for restart in [false, true] {
        let worker = Arc::clone(&supervisor);
        thread::spawn(move || {
            if restart {
                worker.restart().unwrap();
            } else {
                worker.info().unwrap();
            }
        })
        .join()
        .unwrap();
        assert!(exits.recv_timeout(Duration::from_millis(500)).is_err());
        let info = supervisor.info().unwrap();
        let pid: i32 = info.token.trim_start_matches("token-").parse().unwrap();
        assert!(alive(pid));
    }
}

/// An "app" process that the crash tests kill with SIGKILL.
#[test]
fn crash_host() {
    let (Ok(mode), Ok(dir)) = (
        std::env::var("VOICEGUI_TEST_HOST_MODE"),
        std::env::var("VOICEGUI_TEST_HOST_DIR"),
    ) else {
        return; // normal suite run
    };
    let (supervisor, _exits) = supervisor(&mode, Path::new(&dir));
    supervisor.info().unwrap();
    std::fs::write(Path::new(&dir).join("host.ready"), "").unwrap();
    // Limit so it is never left behind if the parent test fails.
    thread::sleep(Duration::from_secs(60));
}

fn kill_the_app_while_running(mode: &str) -> (Scratch, i32, i32) {
    let dir = Scratch::new(&format!("host-{mode}"));
    let mut host = std::process::Command::new(std::env::current_exe().unwrap())
        .args(["--exact", "crash_host", "--nocapture", "--test-threads=1"])
        .env("VOICEGUI_TEST_HOST_MODE", mode)
        .env("VOICEGUI_TEST_HOST_DIR", &dir.0)
        .stdout(std::process::Stdio::null())
        .spawn()
        .unwrap();
    wait_until("the test app to be ready", || {
        dir.has("host.ready")
    });
    let (engine, child) = (dir.pid("engine.pid"), dir.pid("child.pid"));
    assert!(alive(engine) && alive(child));
    host.kill().unwrap(); // SIGKILL: no cleanup code runs
    host.wait().unwrap();
    (dir, engine, child)
}

#[test]
fn app_crash_leaves_no_orphans() {
    let (_dir, engine, child) = kill_the_app_while_running("child");
    wait_until("engine and child to die", || !alive(engine) && !alive(child));
}

#[test]
fn app_crash_kills_even_an_engine_that_ignores_everything() {
    let (_dir, engine, child) = kill_the_app_while_running("stubborn");
    wait_until("stubborn engine and child to die", || {
        !alive(engine) && !alive(child)
    });
}
