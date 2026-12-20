//! ADV Core: estado y reglas de ADV Studio. No dibuja; habla con libobs solo por obs-ffi.
pub mod config;
pub mod engine;
pub mod mixer;
pub mod model;
pub mod outputs;
pub mod project;
pub mod shortcuts;
pub mod transform;
pub mod types;

pub use engine::{Engine, EngineStatus, TypeOption};
pub use obs_ffi::{Display, DisplayMode, Stats};

pub const VERSION: &str = env!("CARGO_PKG_VERSION");
