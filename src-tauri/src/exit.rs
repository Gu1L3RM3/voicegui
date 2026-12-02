//! Two-step exit: the window disappears at once and the engine is shut down off the UI thread.

use std::sync::atomic::{AtomicU8, Ordering};

const RUNNING: u8 = 0;
const STOPPING: u8 = 1;
const STOPPED: u8 = 2;

#[derive(Debug, PartialEq, Eq)]
pub enum ExitDecision {
    /// Postpone the exit and shut the engine down in the background.
    StartShutdown,
    /// Postpone: the shutdown is already in progress.
    KeepWaiting,
    /// Ready to exit.
    Exit,
}

#[derive(Debug, Default)]
pub struct ExitGate(AtomicU8);

impl ExitGate {
    /// Called on every app exit request.
    pub fn request(&self) -> ExitDecision {
        match self
            .0
            .compare_exchange(RUNNING, STOPPING, Ordering::SeqCst, Ordering::SeqCst)
        {
            Ok(_) => ExitDecision::StartShutdown,
            Err(STOPPED) => ExitDecision::Exit,
            Err(_) => ExitDecision::KeepWaiting,
        }
    }

    /// The engine was shut down.
    pub fn finished(&self) {
        self.0.store(STOPPED, Ordering::SeqCst);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn first_request_starts_the_shutdown_only_once() {
        let gate = ExitGate::default();
        assert_eq!(gate.request(), ExitDecision::StartShutdown);
        assert_eq!(gate.request(), ExitDecision::KeepWaiting);
        assert_eq!(gate.request(), ExitDecision::KeepWaiting);
    }

    #[test]
    fn exits_after_the_engine_stopped() {
        let gate = ExitGate::default();
        gate.request();
        gate.finished();
        assert_eq!(gate.request(), ExitDecision::Exit);
        assert_eq!(gate.request(), ExitDecision::Exit);
    }
}
