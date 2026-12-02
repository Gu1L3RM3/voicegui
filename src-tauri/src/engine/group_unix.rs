//! Linux: the engine leads its own process group.
//!
//! Layers against orphan processes:
//! 1. requested stop: close stdin, wait and kill the group;
//! 2. engine that dies by itself: the rest of the group (worker, recording) is killed before reaping it;
//! 3. app that crashes: stdin reaches EOF, the kernel sends SIGTERM (`PR_SET_PDEATHSIG`) and a
//!    `/bin/sh` watchdog kills the group if the engine does not exit in time.

use std::io;
use std::os::unix::process::CommandExt;
use std::process::{Child, Command, Stdio};
use std::sync::{Mutex, PoisonError};
use std::time::Duration;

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

pub struct Group {
    id: libc::pid_t,
    watchdog: Mutex<Option<Child>>,
}

/// Before spawning: its own group, and SIGTERM if the creating thread goes away.
/// **The calling thread must live as long as the engine does**: `PR_SET_PDEATHSIG` fires when the
/// creating thread ends, not only the process.
pub fn prepare(command: &mut Command) {
    command.process_group(0);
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
}

impl Group {
    /// After spawning: the group is the child's pid; the watchdog is best effort.
    pub fn attach(child: &mut Child, watchdog_grace: Duration) -> io::Result<Self> {
        let id = child.id() as libc::pid_t;
        let watchdog = spawn_watchdog(id, watchdog_grace)
            .inspect_err(|error| eprintln!("Warning: the engine watchdog did not start: {error}"))
            .ok();
        Ok(Self {
            id,
            watchdog: Mutex::new(watchdog),
        })
    }

    /// Blocks until the leader exits, **without reaping it**: while it is a zombie the group is still ours.
    pub fn wait_exit(&self, _child: &Child) {
        loop {
            // SAFETY: `info` is a valid C struct, only written by the kernel.
            let result = unsafe {
                let mut info: libc::siginfo_t = std::mem::zeroed();
                libc::waitid(
                    libc::P_PID,
                    self.id as libc::id_t,
                    &mut info,
                    libc::WEXITED | libc::WNOWAIT,
                )
            };
            if result == 0 || io::Error::last_os_error().kind() != io::ErrorKind::Interrupted {
                return;
            }
        }
    }

    /// Kills the whole group. Only while the leader is not reaped (the caller guarantees it).
    pub fn kill(&self) {
        if is_signalable_group(self.id) {
            // SAFETY: system call without pointers.
            unsafe { libc::kill(-self.id, libc::SIGKILL) };
        }
    }

    /// The engine is gone: the watchdog must not act any more.
    pub fn dismiss_watchdog(&self) {
        let watchdog = self
            .watchdog
            .lock()
            .unwrap_or_else(PoisonError::into_inner)
            .take();
        if let Some(mut watchdog) = watchdog {
            // `kill` before the watchdog's stdin is closed: it never gets to act.
            let _ = watchdog.kill();
            let _ = watchdog.wait();
        }
    }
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
