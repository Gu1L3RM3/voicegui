//! The engine process: its own group (Job Object on Windows), pipes always drained and nothing left behind.
//! The platform layers against orphan processes are described in `group_unix.rs` and `group_windows.rs`.

use std::io::{self, BufRead, BufReader, Read};
use std::process::{Child, ChildStderr, ChildStdin, ChildStdout, Command, ExitStatus, Stdio};
use std::sync::mpsc::{self, Receiver, Sender};
use std::sync::{Arc, Condvar, Mutex, PoisonError};
use std::thread;
use std::time::Duration;

#[cfg_attr(unix, path = "group_unix.rs")]
#[cfg_attr(windows, path = "group_windows.rs")]
mod group;

use group::Group;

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
    fn kill_if_running(&self, group: &Group) {
        let reaped = self.reaped.lock().unwrap_or_else(PoisonError::into_inner);
        if !*reaped {
            group.kill();
        }
    }
}

pub struct EngineProcess {
    group: Arc<Group>,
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
            .stderr(Stdio::piped());
        group::prepare(&mut command);

        let mut child = command.spawn()?;
        let group = Arc::new(Group::attach(&mut child, watchdog_grace)?);
        let stdin = child.stdin.take();
        let stdout = child.stdout.take().expect("stdout is a pipe");
        let stderr = child.stderr.take().expect("stderr is a pipe");

        let reaping = Arc::new(Reaping::default());
        let log = Arc::new(Mutex::new(LogTail::new(LOG_TAIL_BYTES)));
        // If a thread cannot be created, the `Drop` below terminates the group.
        let process = Self {
            group: Arc::clone(&group),
            stdin,
            reaping: Arc::clone(&reaping),
            log: Arc::clone(&log),
        };

        let (stderr_done, stderr_finished) = mpsc::channel();
        spawn_thread("engine-monitor", {
            let events = events.clone();
            move || monitor(child, &group, &reaping, &stderr_finished, &events)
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
            self.reaping.kill_if_running(&self.group);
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

fn monitor(
    mut child: Child,
    group: &Group,
    reaping: &Reaping,
    stderr_finished: &Receiver<()>,
    events: &Sender<ProcessEvent>,
) {
    group.wait_exit(&child);
    let status = {
        let mut reaped = reaping
            .reaped
            .lock()
            .unwrap_or_else(PoisonError::into_inner);
        // While the leader is not reaped, the group is still its own: killing the rest is safe.
        group.kill();
        group.dismiss_watchdog();
        let status = child.wait().ok();
        *reaped = true;
        reaping.changed.notify_all();
        status
    };
    // So the error message comes out with the complete end of the log.
    let _ = stderr_finished.recv_timeout(STDERR_WAIT);
    let _ = events.send(ProcessEvent::Exited(status));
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
