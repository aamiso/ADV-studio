//! Configuracion y proyecto en disco. Mismo formato que config.json de la version Python
//! ({"config": {...}, "inputs": [...]}); lo que esta version no conoce se conserva al guardar.
use crate::project::Project;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};
use std::path::{Path, PathBuf};

fn d_res() -> String { "1280x720".into() }
fn d_fps() -> u32 { 30 }
fn d_vb() -> u32 { 4000 }
fn d_ab() -> u32 { 160 }
fn d_preset() -> String { "YouTube".into() }
fn d_url() -> String { "rtmp://a.rtmp.youtube.com/live2".into() }
fn d_tr() -> String { "fade".into() }
fn d_ms() -> u32 { 500 }

#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Config {
    #[serde(default = "d_res")]
    pub resolution: String,
    #[serde(default = "d_fps")]
    pub fps: u32,
    #[serde(default = "d_vb")]
    pub video_bitrate: u32,
    #[serde(default = "d_ab")]
    pub audio_bitrate: u32,
    #[serde(default = "d_preset")]
    pub stream_preset: String,
    #[serde(default = "d_url")]
    pub stream_url: String,
    // shortcut: la clave queda en texto plano como en la version Python; cifrarla cuando haya almacen de credenciales.
    #[serde(default)]
    pub stream_key: String,
    #[serde(default)]
    pub record_dir: String,
    #[serde(default = "d_tr")]
    pub transition: String,
    #[serde(default = "d_ms")]
    pub transition_ms: u32,
    #[serde(default)]
    pub rec_bus: u32,
    #[serde(default)]
    pub stream_bus: u32,
    #[serde(flatten)]
    pub extra: Map<String, Value>,
}

impl Default for Config {
    fn default() -> Self {
        serde_json::from_str("{}").unwrap()
    }
}

impl Config {
    /// (ancho, alto); si el texto no es valido, 1280x720 (igual que Python).
    pub fn size(&self) -> (u32, u32) {
        parse_resolution(&self.resolution)
    }
}

pub fn parse_resolution(text: &str) -> (u32, u32) {
    let ok = || -> Option<(u32, u32)> {
        let (w, h) = text.to_lowercase().split_once('x').map(|(w, h)| (w.trim().to_string(), h.trim().to_string()))?;
        let (w, h) = (w.parse::<u32>().ok()?, h.parse::<u32>().ok()?);
        (w > 0 && h > 0).then_some((w, h))
    };
    ok().unwrap_or((1280, 720))
}

/// Donde puede estar libobs (carpeta con obs.dll), mirando junto al programa y en la instalacion de la version Python
/// (la del release: apps/ADV-Transmiter-Studio/_internal/pylibobs/_libs/windows/x86_64). Devuelve la primera que existe.
pub fn find_obs_dir(exe_dir: &Path) -> Option<PathBuf> {
    const PY: &str = "_internal/pylibobs/_libs/windows/x86_64";
    let rel = [
        "libobs".to_string(),
        ".".to_string(),
        PY.to_string(),
        format!("../ADV-Transmiter-Studio/{PY}"),
        format!("../../apps/ADV-Transmiter-Studio/{PY}"),
        format!("apps/ADV-Transmiter-Studio/{PY}"),
        format!("../apps/ADV-Transmiter-Studio/{PY}"),
    ];
    rel.iter().map(|r| exe_dir.join(r)).find(|d| d.join("obs.dll").exists())
}

/// %APPDATA%\ADV-Studio-Slint (otra carpeta que la de Python: las dos apps no se pisan).
pub fn config_path() -> PathBuf {
    let base = std::env::var_os("APPDATA").map(PathBuf::from).or_else(|| std::env::var_os("HOME").map(PathBuf::from)).unwrap_or_else(|| PathBuf::from("."));
    base.join("ADV-Studio-Slint").join("config.json")
}

/// El config.json de la app Python (solo se lee, nunca se escribe).
pub fn python_config_path() -> PathBuf {
    let base = std::env::var_os("APPDATA").map(PathBuf::from).unwrap_or_default();
    base.join("ADV-Transmiter-Studio").join("config.json")
}

pub fn parse(text: &str) -> Result<(Config, Project), String> {
    let v: Value = serde_json::from_str(text).map_err(|e| format!("config.json no es JSON valido: {e}"))?;
    let mut cfg: Config = serde_json::from_value(v.get("config").cloned().unwrap_or(Value::Object(Map::new()))).map_err(|e| format!("config invalida: {e}"))?;
    let project = Project::from_config_json(text)?;
    for k in ["scenes", "schema", "master_volume"] {
        cfg.extra.remove(k); // los maneja el proyecto
    }
    Ok((cfg, project))
}

pub fn render(cfg: &Config, p: &Project) -> Result<String, String> {
    let mut c = serde_json::to_value(cfg).map_err(|e| e.to_string())?;
    let o = c.as_object_mut().unwrap();
    o.insert("schema".into(), p.schema.unwrap_or(2).into());
    if let Some(m) = p.master_volume {
        o.insert("master_volume".into(), m.into());
    }
    o.insert("scenes".into(), serde_json::to_value(&p.scenes).map_err(|e| e.to_string())?);
    let inputs = serde_json::to_value(&p.inputs).map_err(|e| e.to_string())?;
    serde_json::to_string_pretty(&serde_json::json!({"config": c, "inputs": inputs})).map_err(|e| e.to_string())
}

/// Lee la configuracion propia; si no existe, la de Python (solo lectura); si tampoco, valores por defecto.
pub fn load(own: &Path, python: &Path) -> (Config, Project, Option<String>) {
    for (path, from_python) in [(own, false), (python, true)] {
        match std::fs::read_to_string(path) {
            Ok(t) => match parse(&t) {
                Ok((c, p)) => return (c, p, from_python.then(|| format!("Se importo la configuracion de la version Python ({})", path.display()))),
                Err(e) => return (Config::default(), Project::default(), Some(format!("No se pudo leer {}: {e}. Se usan los valores por defecto.", path.display()))),
            },
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => continue,
            Err(e) => return (Config::default(), Project::default(), Some(format!("No se pudo abrir {}: {e}", path.display()))),
        }
    }
    (Config::default(), Project::default(), None)
}

/// Guarda de forma atomica: escribe un temporal y lo renombra, asi un corte de luz no deja el archivo a medias.
pub fn save(path: &Path, cfg: &Config, p: &Project) -> Result<(), String> {
    let text = render(cfg, p)?;
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| format!("no se pudo crear {}: {e}", dir.display()))?;
    }
    let tmp = path.with_extension("tmp");
    std::fs::write(&tmp, text).map_err(|e| format!("no se pudo escribir {}: {e}", tmp.display()))?;
    std::fs::rename(&tmp, path).map_err(|e| format!("no se pudo reemplazar {}: {e}", path.display()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn valores_por_defecto_como_python() {
        let c = Config::default();
        assert_eq!((c.size(), c.fps, c.video_bitrate, c.audio_bitrate), ((1280, 720), 30, 4000, 160));
        assert_eq!((c.transition.as_str(), c.transition_ms), ("fade", 500));
    }

    #[test]
    fn resolucion_invalida_cae_a_720p() {
        assert_eq!(parse_resolution("1920X1080"), (1920, 1080));
        assert_eq!(parse_resolution("basura"), (1280, 720));
        assert_eq!(parse_resolution("0x0"), (1280, 720));
    }

    #[test]
    fn ida_y_vuelta_conserva_lo_desconocido() {
        let src = r#"{"config":{"fps":60,"stream_key":"k","algo_nuevo":{"a":1},"schema":2,"master_volume":0.6,"scenes":[{"name":"A","items":[]}]},"inputs":[{"type":"text","name":"T","settings":{},"filters":[]}]}"#;
        let (c, p) = parse(src).unwrap();
        assert_eq!((c.fps, c.stream_key.as_str()), (60, "k"));
        assert!(!c.extra.contains_key("scenes") && c.extra.contains_key("algo_nuevo"));
        let (c2, p2) = parse(&render(&c, &p).unwrap()).unwrap();
        assert_eq!(c, c2);
        assert_eq!((p2.scenes.len(), p2.inputs.len(), p2.master_volume, p2.schema), (1, 1, Some(0.6), Some(2)));
    }

    #[test]
    fn guardado_atomico_y_lectura() {
        let dir = std::env::temp_dir().join(format!("adv_cfg_{}", std::process::id()));
        let f = dir.join("config.json");
        let mut c = Config::default();
        c.stream_key = "abc".into();
        save(&f, &c, &Project::default()).unwrap();
        assert!(!f.with_extension("tmp").exists());
        let (c2, _, note) = load(&f, &dir.join("no.json"));
        assert_eq!((c2.stream_key.as_str(), note), ("abc", None));
        std::fs::write(&f, "{roto").unwrap();
        let (c3, _, note) = load(&f, &dir.join("no.json"));
        assert_eq!(c3, Config::default());
        assert!(note.unwrap().contains("No se pudo leer"));
        std::fs::remove_dir_all(dir).ok();
    }

    #[test]
    fn busca_libobs_en_varios_lugares() {
        let base = std::env::temp_dir().join(format!("adv_obs_{}", std::process::id()));
        let mk = |p: &str| {
            let d = base.join(p);
            std::fs::create_dir_all(&d).unwrap();
            std::fs::write(d.join("obs.dll"), b"x").unwrap();
            d
        };
        let exe = base.join("apps/ADV-Studio-Slint");
        std::fs::create_dir_all(&exe).unwrap();
        assert_eq!(find_obs_dir(&exe), None);
        let py = mk("apps/ADV-Transmiter-Studio/_internal/pylibobs/_libs/windows/x86_64");
        assert_eq!(find_obs_dir(&exe).map(|d| d.canonicalize().unwrap()), Some(py.canonicalize().unwrap()), "junto a la version Python");
        let own = mk("apps/ADV-Studio-Slint/libobs");
        assert_eq!(find_obs_dir(&exe).map(|d| d.canonicalize().unwrap()), Some(own.canonicalize().unwrap()), "la propia gana");
        std::fs::remove_dir_all(base).ok();
    }

    #[test]
    fn sin_archivos_no_hay_aviso() {
        let d = std::env::temp_dir().join("adv_no_existe_xyz");
        assert!(load(&d.join("a.json"), &d.join("b.json")).2.is_none());
    }
}
