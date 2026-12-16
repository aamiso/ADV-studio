//! ADV Core (Rust). Etapa 0: solo el contrato de estado del motor.
//! libobs se conectara en la etapa 2 (ver docs/MIGRACION_SLINT_RUST.md).

pub const VERSION: &str = env!("CARGO_PKG_VERSION");

pub enum EngineStatus {
    NotIntegrated,
}

impl EngineStatus {
    pub fn detect() -> Self {
        EngineStatus::NotIntegrated
    }
    pub fn connected(&self) -> bool {
        false
    }
    pub fn text(&self) -> &'static str {
        match self {
            EngineStatus::NotIntegrated => "Motor libobs: aun no integrado en la version Slint",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn motor_no_se_finge_conectado() {
        assert!(!EngineStatus::detect().connected());
    }
}
