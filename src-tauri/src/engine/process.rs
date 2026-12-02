//! The engine process: its own group, pipes always drained and nothing left behind.
//!
//! Layers against orphan processes:
//! 1. requested stop: close stdin, wait and kill the group;
//! 2. engine that dies by itself: the rest of the group (worker, recording) is killed before reaping it;
//! 3. app that crashes: stdin reaches EOF, the kernel sends SIGTERM (`PR_SET_PDEATHSIG`) and a
//!    `/bin/sh` watchdog kills the group if the engine does not exit in time.

use std::io::{self, BufRead, BufReader, Read};
use std::os::unix::process::CommandExt;
use std::process::{Child, ChildStderr, ChildStdin, ChildStdout, Command, ExitStatus, Stdio};
use std::sync::mpsc::{self, Receiver, Sender};
use std::sync::{Arc, Condvar, Mutex, PoisonError};
use std::thread;
use std::time::Duration;

use super::logtail::LogTail;
use super::ready::{parse_line, Line};
use super::{EngineInfo, EngineSpec};

/// How much of the end of stderr is kept.
const LOG_TAIL_BYTES: usize = 8 * 1024;
/// Lines longer than this on stdout cannot be the readiness line.
const MAX_STDOUT_LINE: u64 = 64 * 1024;
/// Wait for reaping after a SIGKILL.
const KILL_WAIT: Duration = Duration::from_secs(2);
/// Wait for the end of stderr after the engine exited.
const STDERR_WAIT: Duration = Duration::from_millis(500);

/// Watchdog: blocks until the app closes the pipe (crashes included), gives the engine its grace period and
/// kills the group. `$1` = grace in seconds, `$2` = group (the guard repeats [`is_signalable_group`]).
const WATCHDOG_SCRIPT: &str = r#"[ "$2" -gt 1 ] || exit 1
trap '' HUP INT TERM
while read -r _; do :; done
sleep "$1"
kill -KILL "-$2" 2>/dev/null"#;

/// Only groups of our own children may be signaled: `kill(-0)` hits our own group and
/// `kill(-1)` hits **every** process of the user.
fn is_signalable_group(group: libc::pid_t) -> bool {
    group > 1
}

#[derive(Debug)]
pub enum ProcessEvent {
    Ready(EngineInfo),
    InvalidReady(&'static str),
    /// Always the last event; the whole group was already terminated.
    Exited(Option<ExitStatus>),
}

#[derive(Default)]
struct Reaping {
    reaped: Mutex<bool>,
    changed: Condvar,
}

impl Reaping {
    fn wait(&self, limit: Duration) -> bool {
        let guard = self.reaped.lock().unwrap_or_else(PoisonError::into_inner);
        let (guard, _) = self
            .changed
            .wait_timeout_while(guard, limit, |reaped| !*reaped)
            .unwrap_or_else(PoisonError::into_inner);
        *guard
    }

    /// Kills the group only while the leader is not reaped (the group number is still ours).
    fn kill_if_running(&self, group: libc::pid_t) {
        let reaped = self.reaped.lock().unwrap_or_else(PoisonError::into_inner);
        if !*reaped {
            kill_group(group);
        }
    }
}

pub struct EngineProcess {
    pid: libc::pid_t,
    stdin: Option<ChildStdin>,
    reaping: Arc<Reaping>,
    log: Arc<Mutex<LogTail>>,
}

impl EngineProcess {
    /// Starts the engine. **The calling thread must live as long as the engine does**:
    /// `PR_SET_PDEATHSIG` fires when the creating thread ends, not only the process.
    pub fn spawn(
        spec: &EngineSpec,
        watchdog_grace: Duration,
        events: Sender<ProcessEvent>,
    ) -> io::Result<Self> {
        let mut command = Command::new(&spec.program);
        command.args(&spec.args);
        for key in &spec.env_remove {
            command.env_remove(key);
        }
        command.envs(spec.env.iter().map(|(key, value)| (key, value)));
        if let Some(cwd) = &spec.cwd {
            command.current_dir(cwd);
        }
        command
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .process_group(0);

        let parent = std::process::id() as libc::pid_t;
        // SAFETY: between fork and exec there are only async-signal-safe system calls.
        unsafe {
            command.pre_exec(move || {
                // SIGTERM, not SIGKILL: the engine needs a chance to stop the worker and the recording.
                if libc::prctl(libc::PR_SET_PDEATHSIG, libc::SIGTERM as libc::c_ulong) != 0 {
                    return Err(io::Error::last_os_error());
                }
                if libc::getppid() != parent {
                    return Err(io::Error::from_raw_os_error(libc::ESRCH));
                }
                Ok(())
            });
        }

        let mut child = command.spawn()?;
        let pid = child.id() as libc::pid_t;
        let stdin = child.stdin.take();
        let stdout = child.stdout.take().expect("stdout is a pipe");
        let stderr = child.stderr.take().expect("stderr is a pipe");
        let watchdog = spawn_watchdog(pid, watchdog_grace)
            .inspect_err(|error| eprintln!("Warning: the engine watchdog did not start: {error}"))
            .ok();

        let reaping = Arc::new(Reaping::default());
        let log = Arc::new(Mutex::new(LogTail::new(LOG_TAIL_BYTES)));
        // If a thread cannot be created, the `Drop` below terminates the group.
        let process = Self {
            pid,
            stdin,
            reaping: Arc::clone(&reaping),
            log: Arc::clone(&log),
        };

        let (stderr_done, stderr_finished) = mpsc::channel();
        spawn_thread("engine-monitor", {
            let events = events.clone();
            move || monitor(child, watchdog, &reaping, &stderr_finished, &events)
        })?;
        spawn_thread("engine-stderr", move || {
            drain_stderr(stderr, &log);
            let _ = stderr_done.send(());
        })?;
        spawn_thread("engine-stdout", move || read_stdout(stdout, &events))?;
        Ok(process)
    }

    pub fn log_tail(&self) -> String {
        self.log
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .text()
    }

    /// Closes stdin (exit request), waits up to `grace` and kills the group.
    pub fn stop(&mut self, grace: Duration) {
        drop(self.stdin.take());
        if !self.reaping.wait(grace) {
            self.reaping.kill_if_running(self.pid);
            self.reaping.wait(KILL_WAIT);
        }
    }
}

impl Drop for EngineProcess {
    fn drop(&mut self) {
        self.stop(Duration::ZERO);
    }
}

fn spawn_thread(name: &str, body: impl FnOnce() + Send + 'static) -> io::Result<()> {
    thread::Builder::new().name(name.into()).spawn(body)?;
    Ok(())
}

fn spawn_watchdog(group: libc::pid_t, grace: Duration) -> io::Result<Child> {
    if !is_signalable_group(group) {
        return Err(io::Error::from(io::ErrorKind::InvalidInput));
    }
    Command::new("/bin/sh")
        .args(["-c", WATCHDOG_SCRIPT, "voicegui-watchdog"])
        .arg(format!("{:.1}", grace.as_secs_f64()))
        .arg(group.to_string())
        .env_clear()
        .env("PATH", "/usr/bin:/bin")
        .current_dir("/")
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        // Its own group: a Ctrl+C in the terminal must not take the watchdog down with the app.
        .process_group(0)
        .spawn()
}

fn monitor(
    mut child: Child,
    watchdog: Option<Child>,
    reaping: &Reaping,
    stderr_finished: &Receiver<()>,
    events: &Sender<ProcessEvent>,
) {
    let pid = child.id() as libc::pid_t;
    wait_without_reaping(pid);
    let status = {
        let mut reaped = reaping
            .reaped
            .lock()
            .unwrap_or_else(PoisonError::into_inner);
        // While the leader is a zombie, the group is still its own: killing the rest is safe.
        kill_group(pid);
        if let Some(mut watchdog) = watchdog {
            // `kill` before the watchdog's stdin is closed: it never gets to act.
            let _ = watchdog.kill();
            let _ = watchdog.wait();
        }
        let status = child.wait().ok();
        *reaped = true;
        reaping.changed.notify_all();
        status
    };
    // So the error message comes out with the complete end of the log.
    let _ = stderr_finished.recv_timeout(STDERR_WAIT);
    let _ = events.send(ProcessEvent::Exited(status));
}

fn wait_without_reaping(pid: libc::pid_t) {
    loop {
        // SAFETY: `info` is a valid C struct, only written by the kernel.
        let result = unsafe {
            let mut info: libc::siginfo_t = std::mem::zeroed();
            libc::waitid(
                libc::P_PID,
                pid as libc::id_t,
                &mut info,
                libc::WEXITED | libc::WNOWAIT,
            )
        };
        if result == 0 || io::Error::last_os_error().kind() != io::ErrorKind::Interrupted {
            return;
        }
    }
}

fn kill_group(group: libc::pid_t) {
    if is_signalable_group(group) {
        // SAFETY: system call without pointers.
        unsafe { libc::kill(-group, libc::SIGKILL) };
    }
}

/// Looks for the readiness line and then discards the rest, so the engine never blocks.
fn read_stdout(stdout: ChildStdout, events: &Sender<ProcessEvent>) {
    let mut reader = BufReader::new(stdout);
    let mut line = Vec::new();
    loop {
        line.clear();
        match (&mut reader)
            .take(MAX_STDOUT_LINE)
            .read_until(b'\n', &mut line)
        {
            Ok(0) | Err(_) => return,
            Ok(_) => {}
        }
        let event = match parse_line(&String::from_utf8_lossy(&line)) {
            Line::Other => continue,
            Line::Ready(info) => ProcessEvent::Ready(info),
            Line::Invalid(reason) => ProcessEvent::InvalidReady(reason),
        };
        let _ = events.send(event);
        break;
    }
    let _ = io::copy(&mut reader, &mut io::sink());
}

fn drain_stderr(mut stderr: ChildStderr, log: &Mutex<LogTail>) {
    let mut chunk = [0u8; 4096];
    loop {
        match stderr.read(&mut chunk) {
            Ok(0) => return,
            Ok(read) => log
                .lock()
                .unwrap_or_else(PoisonError::into_inner)
                .push(&chunk[..read]),
            Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
            Err(_) => return,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // Only the pure function is tested: no signal is sent here.
    #[test]
    fn never_signals_special_process_groups() {
        for group in [libc::pid_t::MIN, -1234, -1, 0, 1] {
            assert!(!is_signalable_group(group), "{group}");
        }
        assert!(is_signalable_group(2));
        assert!(is_signalable_group(4_194_304));
    }
}
