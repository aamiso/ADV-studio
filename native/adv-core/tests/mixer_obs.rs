//! Mezclador con libobs real: necesita Windows y OBS_BIN. La fuente es un WAV de 440 Hz generado aqui
//! (suena sin tarjeta de sonido), asi los medidores se prueban con audio de verdad.
#![cfg(windows)]
use adv_core::{Engine, EngineStatus};
use serde_json::json;
use std::path::PathBuf;
use std::time::{Duration, Instant};

fn wav(path: &std::path::Path, secs: u32) {
    let (rate, n) = (44100u32, 44100 * secs);
    let mut b = Vec::new();
    b.extend(b"RIFF");
    b.extend((36 + n * 4).to_le_bytes());
    b.extend(b"WAVEfmt ");
    b.extend(16u32.to_le_bytes());
    b.extend(1u16.to_le_bytes());
    b.extend(2u16.to_le_bytes());
    b.extend(rate.to_le_bytes());
    b.extend((rate * 4).to_le_bytes());
    b.extend(4u16.to_le_bytes());
    b.extend(16u16.to_le_bytes());
    b.extend(b"data");
    b.extend((n * 4).to_le_bytes());
    for i in 0..n {
        let v = ((i as f32 * 440.0 * std::f32::consts::TAU / rate as f32).sin() * 0.5 * 32767.0) as i16;
        b.extend(v.to_le_bytes());
        b.extend(v.to_le_bytes());
    }
    std::fs::write(path, b).unwrap();
}

/// Mayor nivel de la entrada (y de las mezclas) en `ms` milisegundos de lecturas.
fn peak_over(e: &mut Engine, uid: u32, ms: u64) -> (f32, f32, f32) {
    let t = Instant::now();
    let (mut i, mut m, mut a) = (-100f32, -100f32, -100f32);
    while t.elapsed() < Duration::from_millis(ms) {
        let l = e.poll_levels();
        i = i.max(l.inputs.iter().find(|x| x.0 == uid).map_or(-100.0, |x| x.1));
        m = m.max(l.master);
        a = a.max(l.buses[0]);
        std::thread::sleep(Duration::from_millis(20));
    }
    (i, m, a)
}

#[test]
fn mezclador_con_audio_real() {
    let Ok(dir) = std::env::var("OBS_BIN") else {
        eprintln!("SALTADA: falta OBS_BIN");
        return;
    };
    let dir = PathBuf::from(dir);
    let path = std::env::temp_dir().join("adv_tono.wav");
    wav(&path, 12);
    let mut e = Engine::start(&dir);
    assert!(matches!(e.status(), EngineStatus::Running { .. }), "{}", e.status().text());
    let uid = e.add_input("video", Some("Tono"), Some(&json!({"local_file": path.to_str().unwrap(), "is_local_file": true, "looping": true}))).expect("wav");
    e.ensure_default_scene().unwrap(); // el tono queda En vivo
    assert_eq!(e.strips().len(), 1, "el input con audio debe estar en el mezclador");
    assert_eq!(e.engine_audio_state(uid).unwrap(), (1.0, false, false, 1), "valores iniciales en libobs");

    // medidores con audio real: 0.5 de amplitud = -6 dB
    let (i, m, _) = peak_over(&mut e, uid, 4000);
    eprintln!("MEDIDORES entrada={i:.1} dB master={m:.1} dB llamadas={:?}", e.tap_calls());
    assert!(i > -9.0 && i < -3.0, "entrada fuera de rango: {i}");
    assert!(m > -9.0 && m < -3.0, "master fuera de rango: {m}");

    // volumen por entrada: 0.5 = -6 dB mas
    e.set_input_volume(uid, 0.5).unwrap();
    assert_eq!(e.engine_audio_state(uid).unwrap().0, 0.5);
    peak_over(&mut e, uid, 600); // deja bajar el medidor
    let (i, _, _) = peak_over(&mut e, uid, 800);
    assert!(i > -15.0 && i < -9.0, "con volumen 0.5 se esperaba cerca de -12 dB: {i}");

    // volumen general
    e.set_master_volume(0.5);
    assert_eq!(e.engine_audio_state(uid).unwrap().0, 0.25);
    e.set_master_volume(1.0);

    // silenciar: libobs queda con volumen 0 y el medidor baja al piso
    e.set_muted(uid, true).unwrap();
    assert_eq!(e.engine_audio_state(uid).unwrap().0, 0.0);
    assert!(e.engine_audio_state(uid).unwrap().1);
    peak_over(&mut e, uid, 1500);
    let l = e.poll_levels();
    assert!(l.inputs[0].1 < -40.0, "silenciado debe bajar: {}", l.inputs[0].1);
    e.set_muted(uid, false).unwrap();
    assert_eq!(e.engine_audio_state(uid).unwrap().0, 0.5);

    // mono
    e.set_mono(uid, true).unwrap();
    assert!(e.engine_audio_state(uid).unwrap().2);
    e.set_mono(uid, false).unwrap();
    assert!(!e.engine_audio_state(uid).unwrap().2);

    // buses: al mandar a A, la mezcla A recibe el audio
    e.set_route(uid, 1, true).unwrap();
    assert_eq!(e.engine_audio_state(uid).unwrap().3, 0b011);
    let (_, _, a) = peak_over(&mut e, uid, 2500);
    assert!(a > -20.0, "la mezcla A no recibio audio: {a}");
    e.set_route(uid, 1, false).unwrap();
    assert_eq!(e.input_buses(uid), Some(1));

    // solo y escuchar (lo que se escucha sale por el dispositivo; aqui se comprueba que llega el pedido a libobs)
    assert!(!e.input_monitoring(uid));
    e.set_listen(true);
    assert!(e.input_monitoring(uid), "escuchar debe activar el monitoreo de lo que esta en vivo");
    e.set_listen(false);
    e.set_solo(uid, true).unwrap();
    assert!(e.input_monitoring(uid));
    e.set_solo(uid, false).unwrap();
    assert!(!e.input_monitoring(uid));

    // filtros (como en la version Python, un input de video solo ofrece filtros de video: se prueba con uno de solo audio)
    let mic = e.add_input("mic", Some("Microfono"), None).expect("mic");
    assert!(e.filter_types(uid).unwrap().iter().all(|t| t.0 != "gain_filter"), "el video no ofrece filtros de audio");
    let types = e.filter_types(mic).unwrap();
    eprintln!("FILTROS de audio disponibles: {types:?}");
    assert!(types.iter().any(|t| t.0 == "gain_filter"), "falta gain_filter");
    e.add_filter(mic, "gain_filter", None).unwrap();
    e.add_filter(mic, "limiter_filter", None).unwrap();
    let names = |e: &Engine| e.list_filters(mic).into_iter().map(|f| f.kind).collect::<Vec<_>>();
    assert_eq!(names(&e), ["gain_filter", "limiter_filter"]);
    e.update_filter(mic, 0, r#"{"db": -6.0}"#).unwrap();
    assert!(e.filter_settings(mic, 0).unwrap().contains("-6"), "{}", e.filter_settings(mic, 0).unwrap());
    assert!(e.update_filter(mic, 0, "no es json").is_err());
    e.move_filter(mic, 1, -1).unwrap(); // sube el segundo
    assert_eq!(names(&e), ["limiter_filter", "gain_filter"], "el orden se lee de libobs");
    e.set_filter_enabled(mic, 0, false).unwrap();
    assert!(!e.list_filters(mic)[0].enabled);
    e.set_filter_enabled(mic, 0, true).unwrap();

    // quitar y restaurar el audio de un input de video sin perder el video
    e.set_route(uid, 2, true).unwrap();
    e.set_input_audio_enabled(uid, false).unwrap();
    assert!(e.strips().iter().all(|s| s.uid != uid), "sin audio no debe salir en el mezclador");
    assert_eq!(e.strips().len(), 1); // queda el microfono
    assert_eq!(e.engine_audio_state(uid).unwrap().3, 0);
    e.set_input_audio_enabled(uid, true).unwrap();
    assert_eq!(e.engine_audio_state(uid).unwrap().3, 0b101, "vuelven los buses de antes");
    e.set_mono(uid, true).unwrap();

    // guardar y abrir: todo vuelve
    e.set_master_volume(0.8);
    let json = serde_json::to_string(&e.export_project()).unwrap();
    let p: adv_core::project::Project = serde_json::from_str(&json).unwrap();
    drop(e);
    let mut e2 = Engine::start(&dir);
    let problems = e2.import_project(&p);
    assert!(problems.is_empty(), "{problems:?}");
    let u2 = e2.model().inputs[0].uid;
    assert_eq!(e2.input_volume(u2), Some(0.5));
    assert_eq!(e2.master_volume(), 0.8);
    assert_eq!(e2.engine_audio_state(u2).unwrap().3, 0b101);
    assert!(e2.engine_audio_state(u2).unwrap().2, "mono guardado");
    let m2 = e2.model().inputs[1].uid;
    assert_eq!(e2.list_filters(m2).len(), 2);
    assert_eq!(e2.list_filters(m2)[0].kind, "limiter_filter");
    drop(e2); // cierra con medidores y filtros vivos
    eprintln!("MIXER_OBS_OK");
}
