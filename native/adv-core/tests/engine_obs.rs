//! Prueba del motor con libobs real: necesita Windows y una carpeta de libobs (OBS_BIN). Sin ella se salta y lo dice.
#![cfg(windows)]
use adv_core::{Engine, EngineStatus};
use std::path::PathBuf;

fn bmp(path: &std::path::Path, w: u32, h: u32) {
    let row = (w * 3 + 3) / 4 * 4;
    let size = 54 + row * h;
    let mut b = vec![0u8; size as usize];
    b[0..2].copy_from_slice(b"BM");
    b[2..6].copy_from_slice(&size.to_le_bytes());
    b[10..14].copy_from_slice(&54u32.to_le_bytes());
    b[14..18].copy_from_slice(&40u32.to_le_bytes());
    b[18..22].copy_from_slice(&w.to_le_bytes());
    b[22..26].copy_from_slice(&h.to_le_bytes());
    b[26..28].copy_from_slice(&1u16.to_le_bytes());
    b[28..30].copy_from_slice(&24u16.to_le_bytes());
    for px in b[54..].chunks_mut(3) {
        px.copy_from_slice(&[200, 80, 20]);
    }
    std::fs::write(path, b).unwrap();
}

#[test]
fn escenas_inputs_y_transiciones_con_libobs_real() {
    let Ok(dir) = std::env::var("OBS_BIN") else {
        eprintln!("SALTADA: falta OBS_BIN");
        return;
    };
    let mut e = Engine::start(&PathBuf::from(&dir));
    assert!(matches!(e.status(), EngineStatus::Running { .. }), "{}", e.status().text());
    eprintln!("modulos con error: {:?}", e.failed_modules());
    let tipos: Vec<String> = e.type_options().iter().map(|t| format!("{}:{}", t.key, t.supported)).collect();
    eprintln!("tipos: {tipos:?}");
    assert!(e.transition_list().iter().any(|t| t.0 == "fade"), "falta el fundido");

    let img_path = std::env::temp_dir().join("adv_prueba.bmp");
    bmp(&img_path, 64, 32);
    let img = e.add_input_value("image", img_path.to_str().unwrap()).expect("imagen");
    assert_eq!(e.input_size(img), (64, 32), "libobs no cargo la imagen");
    let txt = e.add_input_value("text", "Hola").expect("texto");
    let color = e.add_input("raw:color_source_v3", Some("Fondo"), None).expect("color");
    assert!(e.add_input("camera", None, None).unwrap_err().contains("ninguna c"), "sin camara conectada debe avisarlo");
    assert_eq!(e.model().inputs.len(), 3, "un input fallido no debe quedar en el modelo");

    e.ensure_default_scene().expect("escena inicial");
    assert_eq!(e.model().scenes.len(), 3);
    let (a, b) = (e.model().program.unwrap(), e.model().preview.unwrap());
    assert_ne!(a, b);

    // varias capas, orden, visibilidad, bloqueo
    let s = e.new_scene(Some("Prueba")).unwrap();
    let e1 = e.scene_add(s, color).unwrap();
    let e2 = e.scene_add(s, img).unwrap();
    let e3 = e.scene_add(s, txt).unwrap();
    assert_eq!(e.model().scene(s).unwrap().entries[0].transform.pct, Some(100.0));
    e.scene_move(s, e3, -1).unwrap();
    e.scene_set_visible(s, e2, false).unwrap();
    e.scene_set_locked(s, e1, true).unwrap();
    let order: Vec<u32> = e.model().scene(s).unwrap().entries.iter().map(|x| x.eid).collect();
    assert_eq!(order, vec![e1, e3, e2]);
    assert!(e.remove_input(img).is_err(), "img esta en la escena en vivo");
    assert!(e.remove_input(color).is_ok()); // su escena propia no esta en vivo ni en previa
    assert_eq!(e.model().scene(s).unwrap().entries.len(), 2);
    assert!(e.scene_add(s, txt).is_ok());

    // previa -> en vivo con corte y con fundido
    e.set_preview(Some(s)).unwrap();
    assert!(e.take("cut", 0).unwrap());
    assert_eq!(e.model().program, Some(s));
    assert!(e.remove_scene(s).is_err(), "no se puede quitar la escena en vivo");
    e.set_preview(Some(a)).unwrap();
    assert!(e.take("fade", 200).unwrap());
    std::thread::sleep(std::time::Duration::from_millis(500));
    assert_eq!(e.model().program, Some(a));
    assert!(e.stats().unwrap().total_frames > 0);

    // duplicar y quitar
    let c = e.duplicate_scene(s).unwrap();
    assert_eq!(e.model().scene(c).unwrap().entries.len(), 3);
    e.remove_scene(c).unwrap();

    // guardar y reabrir en un motor nuevo (formato de la version Python)
    let json = serde_json::to_string(&e.export_project()).unwrap();
    let n_scenes = e.model().scenes.len();
    drop(e);
    let mut e2 = Engine::start(&PathBuf::from(&dir));
    let p: adv_core::project::Project = serde_json::from_str(&json).unwrap();
    let problems = e2.import_project(&p);
    assert!(problems.is_empty(), "{problems:?}");
    assert_eq!(e2.model().scenes.len(), n_scenes);
    e2.ensure_default_scene().unwrap();
    drop(e2); // obs_shutdown sin caerse
    eprintln!("ENGINE_OBS_OK");
}
