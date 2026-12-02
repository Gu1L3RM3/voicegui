//! The engine state machine.
//!
//! A single thread (the "actor") creates, watches and terminates the process. It lives as long as the supervisor
//! does, which also satisfies `PR_SET_PDEATHSIG` (tied to the thread that created the process).

use std::io;
use std::process::ExitStatus;
use std::sync::mpsc::{self, Receiver, RecvTimeoutError, Sender};
use std::sync::{Arc, Condvar, Mutex, MutexGuard, PoisonError};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

use serde::Serialize;

use super::process::{EngineProcess, ProcessEvent};
use super::{EngineInfo, EngineSpec};

const CLOSING: &str = "VoiceGui is shutting down.";

#[derive(Debug, Clone, Copy)]
pub struct Config {
    /// Deadline, from process start, for the readiness line.
    pub ready_timeout: Duration,
    /// Grace period for the engine to exit after stdin is closed.
    pub stop_grace: Duration,
}

impl Default for Config {
    fn default() -> Self {
        Self {
            ready_timeout: Duration::from_secs(30),
            stop_grace: Duration::from_secs(5),
        }
    }
}

/// Contract error format: a message for the user and the end of the engine stderr.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct EngineError {
    pub message: String,
    pub log_tail: String,
}

impl EngineError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            log_tail: String::new(),
        }
    }
}

enum Phase {
    Idle,
    Starting,
    Ready(EngineInfo),
    Failed(EngineError),
    Closed,
}

struct State {
    phase: Phase,
    /// Number of the latest start request; results of older requests are discarded.
    epoch: u64,
}

struct Shared {
    state: Mutex<State>,
    changed: Condvar,
}

impl Shared {
    fn lock(&self) -> MutexGuard<'_, State> {
        self.state.lock().unwrap_or_else(PoisonError::into_inner)
    }

    fn is_current(&self, epoch: u64) -> bool {
        let state = self.lock();
        state.epoch == epoch && !matches!(state.phase, Phase::Closed)
    }

    /// Publishes the result of a request, if it is still the current one.
    fn publish(&self, epoch: u64, phase: Phase) -> bool {
        let mut state = self.lock();
        let current = state.epoch == epoch && !matches!(state.phase, Phase::Closed);
        if current {
            state.phase = phase;
            self.changed.notify_all();
        }
        current
    }
}

enum Message {
    Launch(u64),
    Process(u64, ProcessEvent),
    Shutdown,
}

pub struct Supervisor {
    shared: Arc<Shared>,
    commands: Sender<Message>,
    actor: Mutex<Option<JoinHandle<()>>>,
    /// Safety cap for whoever waits for an answer.
    wait_limit: Duration,
}

impl Supervisor {
    /// `spec` is queried on every start; `on_exit` reports when a ready engine dies by itself
    /// (it is called on the supervisor thread and must not call back into the supervisor).
    pub fn new(
        config: Config,
        spec: impl FnMut() -> Result<EngineSpec, String> + Send + 'static,
        on_exit: impl Fn(EngineError) + Send + 'static,
    ) -> Self {
        let shared = Arc::new(Shared {
            state: Mutex::new(State {
                phase: Phase::Idle,
                epoch: 0,
            }),
            changed: Condvar::new(),
        });
        let (commands, inbox) = mpsc::channel();
        let actor = Actor {
            config,
            spec: Box::new(spec),
            on_exit: Box::new(on_exit),
            shared: Arc::clone(&shared),
            commands: commands.clone(),
            running: None,
        };
        let actor = thread::Builder::new()
            .name("engine-supervisor".into())
            .spawn(move || actor.run(inbox))
            .expect("could not create the supervisor thread");
        Self {
            shared,
            commands,
            actor: Mutex::new(Some(actor)),
            wait_limit: config.ready_timeout + config.stop_grace * 2 + Duration::from_secs(5),
        }
    }

    /// Starts the engine without waiting. Does nothing if there was already a request.
    pub fn start(&self) {
        let mut state = self.shared.lock();
        if matches!(state.phase, Phase::Idle) {
            self.request_launch(&mut state);
        }
    }

    /// Waits for the engine to be ready (starting it on the first request). Blocks.
    pub fn info(&self) -> Result<EngineInfo, EngineError> {
        let mut state = self.shared.lock();
        if matches!(state.phase, Phase::Idle) {
            self.request_launch(&mut state);
        }
        self.wait(state)
    }

    /// Stops the current engine, starts another and waits. Blocks.
    pub fn restart(&self) -> Result<EngineInfo, EngineError> {
        let mut state = self.shared.lock();
        if !matches!(state.phase, Phase::Closed) {
            self.request_launch(&mut state);
        }
        self.wait(state)
    }

    /// Stops the engine and the supervisor. Blocks; may be called several times.
    pub fn shutdown(&self) {
        // Holding this lock makes concurrent calls wait for the first one to finish.
        let mut actor = self.actor.lock().unwrap_or_else(PoisonError::into_inner);
        self.shared.lock().phase = Phase::Closed;
        self.shared.changed.notify_all();
        if let Some(handle) = actor.take() {
            let _ = self.commands.send(Message::Shutdown);
            let _ = handle.join();
        }
    }

    fn request_launch(&self, state: &mut State) {
        state.epoch += 1;
        state.phase = Phase::Starting;
        if self.commands.send(Message::Launch(state.epoch)).is_err() {
            state.phase = Phase::Failed(EngineError::new("The engine supervisor stopped."));
        }
    }

    fn wait(&self, state: MutexGuard<'_, State>) -> Result<EngineInfo, EngineError> {
        let (state, _) = self
            .shared
            .changed
            .wait_timeout_while(state, self.wait_limit, |state| {
                matches!(state.phase, Phase::Starting)
            })
            .unwrap_or_else(PoisonError::into_inner);
        match &state.phase {
            Phase::Ready(info) => Ok(info.clone()),
            Phase::Failed(error) => Err(error.clone()),
            Phase::Closed => Err(EngineError::new(CLOSING)),
            Phase::Idle | Phase::Starting => {
                Err(EngineError::new("The engine did not answer in time."))
            }
        }
    }
}

impl Drop for Supervisor {
    fn drop(&mut self) {
        self.shutdown();
    }
}

struct Running {
    epoch: u64,
    process: EngineProcess,
    /// Present while the readiness line has not arrived.
    deadline: Option<Instant>,
}

struct Actor {
    config: Config,
    spec: Box<dyn FnMut() -> Result<EngineSpec, String> + Send>,
    on_exit: Box<dyn Fn(EngineError) + Send>,
    shared: Arc<Shared>,
    commands: Sender<Message>,
    running: Option<Running>,
}

impl Actor {
    fn run(mut self, inbox: Receiver<Message>) {
        loop {
            let message = match self.running.as_ref().and_then(|running| running.deadline) {
                Some(deadline) => {
                    inbox.recv_timeout(deadline.saturating_duration_since(Instant::now()))
                }
                None => inbox.recv().map_err(|_| RecvTimeoutError::Disconnected),
            };
            match message {
                Ok(Message::Launch(epoch)) => self.launch(epoch),
                Ok(Message::Process(epoch, event)) => self.handle(epoch, event),
                Err(RecvTimeoutError::Timeout) => self.fail_startup(format!(
                    "The engine was not ready within {} s.",
                    self.config.ready_timeout.as_secs_f32().ceil()
                )),
                Ok(Message::Shutdown) | Err(RecvTimeoutError::Disconnected) => break,
            }
        }
        self.stop_running();
    }

    fn stop_running(&mut self) {
        if let Some(mut running) = self.running.take() {
            running.process.stop(self.config.stop_grace);
        }
    }

    fn launch(&mut self, epoch: u64) {
        // Piled-up restarts collapse into one.
        if !self.shared.is_current(epoch) {
            return;
        }
        self.stop_running();
        if !self.shared.is_current(epoch) {
            return;
        }
        match (self.spec)().and_then(|spec| self.spawn(epoch, &spec)) {
            Ok(process) => {
                self.running = Some(Running {
                    epoch,
                    process,
                    deadline: Some(Instant::now() + self.config.ready_timeout),
                });
            }
            Err(message) => {
                self.shared
                    .publish(epoch, Phase::Failed(EngineError::new(message)));
            }
        }
    }

    fn spawn(&self, epoch: u64, spec: &EngineSpec) -> Result<EngineProcess, String> {
        let (events, received) = mpsc::channel();
        let process = EngineProcess::spawn(spec, self.config.stop_grace, events)
            .map_err(|error| spawn_error(spec, &error))?;
        // Forwards the events to the actor mailbox, tagged with the request number.
        let commands = self.commands.clone();
        thread::Builder::new()
            .name("engine-events".into())
            .spawn(move || {
                for event in received {
                    if commands.send(Message::Process(epoch, event)).is_err() {
                        break;
                    }
                }
            })
            .map_err(|error| spawn_error(spec, &error))?;
        Ok(process)
    }

    fn handle(&mut self, epoch: u64, event: ProcessEvent) {
        let Some(running) = self.running.as_mut().filter(|r| r.epoch == epoch) else {
            return; // event from a process that was already replaced
        };
        match event {
            ProcessEvent::Ready(info) => {
                if running.deadline.take().is_some() {
                    self.shared.publish(epoch, Phase::Ready(info));
                }
            }
            ProcessEvent::InvalidReady(reason) => self.fail_startup(format!(
                "The engine sent an invalid startup response: {reason}."
            )),
            ProcessEvent::Exited(status) => {
                let starting = running.deadline.is_some();
                let cause = describe_exit(status);
                let error = EngineError {
                    message: if starting {
                        format!("The engine exited before it was ready ({cause}).")
                    } else {
                        format!("The engine exited unexpectedly ({cause}).")
                    },
                    log_tail: running.process.log_tail(),
                };
                self.running = None;
                // Publish before notifying: whoever gets the notice already sees the new state.
                if self.shared.publish(epoch, Phase::Failed(error.clone())) && !starting {
                    (self.on_exit)(error);
                }
            }
        }
    }

    /// Kills an engine that failed to start and records why.
    fn fail_startup(&mut self, message: String) {
        if let Some(mut running) = self.running.take() {
            running.process.stop(Duration::ZERO);
            let error = EngineError {
                message,
                log_tail: running.process.log_tail(),
            };
            self.shared.publish(running.epoch, Phase::Failed(error));
        }
    }
}

fn spawn_error(spec: &EngineSpec, error: &io::Error) -> String {
    let program = spec.program.display();
    if error.kind() == io::ErrorKind::NotFound {
        format!("Engine not found at {program}. Reinstall VoiceGui (run the installer again, or `make install`).")
    } else {
        format!("Could not start the engine ({program}): {error}.")
    }
}

fn describe_exit(status: Option<ExitStatus>) -> String {
    match status.map(|status| (status.code(), exit_signal(status))) {
        Some((Some(code), _)) => format!("code {code}"),
        Some((None, Some(signal))) => format!("signal {signal}"),
        _ => "unknown reason".to_owned(),
    }
}

#[cfg(unix)]
fn exit_signal(status: ExitStatus) -> Option<i32> {
    use std::os::unix::process::ExitStatusExt;
    status.signal()
}

/// Windows has no signals: every exit has a code.
#[cfg(not(unix))]
fn exit_signal(_status: ExitStatus) -> Option<i32> {
    None
}
