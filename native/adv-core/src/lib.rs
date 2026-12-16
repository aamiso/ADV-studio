//! ADV Core. Etapa 1: ciclo de vida del motor. Escenas, inputs, mezclador y salidas llegan en etapas siguientes.

use std::path::Path;

pub use obs_ffi::{Display, Stats};
use obs_ffi::{Obs, VideoSettings};

pub const VERSION: &str = env!("CARGO_PKG_VERSION");

/// Video base provisional (igual que la prueba verificada). Se reemplaza al portar config.py.
const VIDEO: VideoSettings = VideoSettings { fps: 30, width: 1280, height: 720 };

#[derive(Debug, PartialEq)]
pub enum EngineStatus {
    NotStarted,
    Running { version: String },
    Failed(String),
}

impl EngineStatus {
    pub fn running(&self) -> bool {
        matches!(self, EngineStatus::Running { .. })
    }
    pub fn text(&self) -> String {
        match self {
            EngineStatus::NotStarted => "Motor libobs: no iniciado (indica la carpeta con --obs-dir o OBS_BIN)".into(),
            EngineStatus::Running { version } => format!("Motor libobs {version} activo. Sin escenas todavia"),
            EngineStatus::Failed(e) => format!("Motor libobs con error: {e}"),
        }
    }
}

pub struct Engine {
    obs: Option<Obs>,
    status: EngineStatus,
}

impl Engine {
    pub fn not_started() -> Engine {
        Engine { obs: None, status: EngineStatus::NotStarted }
    }

    pub fn start(obs_dir: &Path) -> Engine {
        match Obs::start(obs_dir, &VIDEO) {
            Ok(obs) => {
                let status = EngineStatus::Running { version: obs.version().to_string() };
                Engine { obs: Some(obs), status }
            }
            Err(e) => Engine { obs: None, status: EngineStatus::Failed(e) },
        }
    }

    pub fn status(&self) -> &EngineStatus {
        &self.status
    }

    pub fn stats(&self) -> Option<Stats> {
        self.obs.as_ref().map(|o| o.stats())
    }

    pub fn create_display(&self, handle: usize, width: u32, height: u32) -> Result<Display, String> {
        let obs = self.obs.as_ref().ok_or("el motor no esta activo")?;
        Display::create(obs, handle, width, height)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sin_iniciar_no_finge_estar_activo() {
        let e = Engine::not_started();
        assert!(!e.status().running());
        assert!(e.create_display(1, 10, 10).is_err());
    }
    #[test]
    fn carpeta_mala_queda_en_error() {
        let e = Engine::start(Path::new("no-existe"));
        assert!(matches!(e.status(), EngineStatus::Failed(_)));
    }
}
