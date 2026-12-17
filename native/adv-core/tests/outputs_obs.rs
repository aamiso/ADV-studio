//! Grabar y transmitir con libobs real (Windows + OBS_BIN). Graba un tono generado y revisa el MP4.
#![cfg(windows)]
use adv_core::config::Config;
use adv_core::{Engine, EngineStatus};
use serde_json::json;
use std::path::PathBuf;
use std::time::Duration;

fn wav(path: &std::path::Path, secs: u32) {
    let (rate, n) = (44100u32, 44100 * secs);
    let mut b = Vec::new();
    for part in [&b"RIFF"[..], &(36 + n * 4).to_le_bytes(), b"WAVEfmt ", &16u32.to_le_bytes(), &1u16.to_le_bytes(), &2u16.to_le_bytes(), &rate.to_le_bytes(), &(rate * 4).to_le_bytes(), &4u16.to_le_bytes(), &16u16.to_le_bytes(), b"data", &(n * 4).to_le_bytes()] {
        b.extend(part);
    }
    for i in 0..n {
        let v = ((i as f32 * 440.0 * std::f32::consts::TAU / rate as f32).sin() * 0.5 * 32767.0) as i16;
        b.extend(v.to_le_bytes());
        b.extend(v.to_le_bytes());
    }
    std::fs::write(path, b).unwrap();
}

#[test]
fn grabacion_y_transmision_con_libobs_real() {
    let Ok(dir) = std::env::var("OBS_BIN") else {
        eprintln!("SALTADA: falta OBS_BIN");
        return;
    };
    let dir = PathBuf::from(dir);
    let out = std::env::temp_dir().join(format!("adv_rec_{}", std::process::id()));
    let wavp = std::env::temp_dir().join("adv_tono_rec.wav");
    wav(&wavp, 12);

    let mut cfg = Config::default();
    cfg.record_dir = out.to_string_lossy().into();
    cfg.resolution = "640x360".into();
    cfg.video_bitrate = 1500;
    let mut e = Engine::start_with(&dir, cfg);
    assert!(matches!(e.status(), EngineStatus::Running { .. }), "{}", e.status().text());
    assert_eq!(e.canvas(), (640, 360), "la resolucion de la configuracion no llego al motor");

    e.add_input("raw:color_source_v3", Some("Fondo"), None).unwrap();
    e.add_input("video", Some("Tono"), Some(&json!({"local_file": wavp.to_str().unwrap(), "is_local_file": true, "looping": true}))).unwrap();
    e.ensure_default_scene().unwrap();

    // errores de transmision con los textos de la version Python
    e.set_config({ let mut c = e.config().clone(); c.stream_url = "".into(); c });
    assert!(e.start_stream().unwrap_err().starts_with("Falta la dirección"));
    e.set_config({ let mut c = e.config().clone(); c.stream_url = "rtmp://127.0.0.1:1/live".into(); c.stream_key = "".into(); c });
    assert!(e.start_stream().unwrap_err().starts_with("Falta la clave"));
    assert!(!e.streaming());

    // grabar
    let path = e.start_recording().expect("iniciar grabacion");
    assert!(e.recording());
    assert!(e.start_recording().is_err(), "no se puede grabar dos veces");
    std::thread::sleep(Duration::from_secs(4));
    let b1 = e.rec_bytes();
    std::thread::sleep(Duration::from_secs(1));
    assert!(e.rec_bytes() > b1, "la grabacion no avanza");
    e.stop_recording();
    assert!(!e.recording());
    let bytes = std::fs::read(&path).expect("archivo de grabacion");
    eprintln!("GRABACION {} bytes en {}", bytes.len(), path.display());
    assert!(bytes.len() > 20_000, "archivo muy chico: {}", bytes.len());
    assert!(bytes.windows(4).any(|w| w == b"moov"), "el MP4 no esta cerrado (sin moov)");
    assert!(bytes.windows(4).any(|w| w == b"mp4a"), "el MP4 no tiene audio");
    assert!(bytes.windows(4).any(|w| w == b"avc1"), "el MP4 no tiene video H.264");

    // transmitir a un puerto cerrado: no debe colgarse ni dejar nada a medias
    e.set_config({ let mut c = e.config().clone(); c.stream_key = "clave".into(); c });
    match e.start_stream() {
        Ok(()) => {
            assert!(e.streaming());
            std::thread::sleep(Duration::from_secs(3));
            eprintln!("STREAM a puerto cerrado: reconectando={:?}", e.stream_stats().map(|s| s.reconnecting));
            let t = std::time::Instant::now();
            e.stop_stream();
            assert!(t.elapsed() < Duration::from_secs(15), "detener la transmision se colgo");
        }
        Err(m) => eprintln!("STREAM rechazado por libobs: {m}"),
    }
    assert!(!e.streaming());
    // grabar otra vez despues de una transmision: los encoders se reutilizan sin problema
    e.start_recording().expect("segunda grabacion");
    std::thread::sleep(Duration::from_secs(1));
    e.stop_recording();
    drop(e);
    std::fs::remove_dir_all(&out).ok();
    eprintln!("OUTPUTS_OBS_OK");
}
