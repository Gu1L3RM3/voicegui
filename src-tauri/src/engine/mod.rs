//! Lifecycle of the engine process (see `contracts/README.md`).

pub mod location;
pub mod logtail;
pub mod process;
pub mod ready;
pub mod supervisor;

pub use location::EngineSpec;
pub use ready::EngineInfo;
pub use supervisor::{Config, EngineError, Supervisor};
