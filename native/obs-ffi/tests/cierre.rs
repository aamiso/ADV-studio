//! Necesita una carpeta de libobs real (OBS_BIN) y Windows. Sin ella, la prueba se salta y lo dice.
#![cfg(windows)]
use obs_ffi::{Obs, VideoSettings};
use std::path::PathBuf;

#[test]
fn iniciar_y_cerrar_varias_veces_sin_caerse() {
    let Ok(dir) = std::env::var("OBS_BIN") else {
        eprintln!("SALTADA: falta OBS_BIN");
        return;
    };
    let v = VideoSettings { fps: 30, width: 1280, height: 720 };
    for i in 0..3 {
        let obs = Obs::start(&PathBuf::from(&dir), &v).unwrap_or_else(|e| panic!("ciclo {i}: {e}"));
        std::thread::sleep(std::time::Duration::from_millis(700)); // deja correr el hilo de video
        assert!(obs.stats().total_frames > 0, "ciclo {i}: el video no avanzo");
        drop(obs); // obs_shutdown
        eprintln!("CIERRE_OK ciclo {i}");
    }
}
