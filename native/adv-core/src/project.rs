//! Formato de config.json de la version Python (secciones "inputs" y config.scenes), para abrir y guardar sin perder nada.
//! Lo que todavia no se migra (filtros, volumen, mezclas...) viaja en `extra` y se guarda tal cual.
use crate::transform::Transform;
use serde::{Deserialize, Serialize};
use serde_json::{Map, Value};

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct InputJson {
    #[serde(rename = "type")]
    pub type_key: String,
    #[serde(default)]
    pub name: Option<String>,
    #[serde(default)]
    pub settings: Value,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub transform: Option<Transform>,
    #[serde(flatten)]
    pub extra: Map<String, Value>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct ItemJson {
    /// Posicion del input en la lista guardada.
    pub input: usize,
    #[serde(default)]
    pub transform: Option<Transform>,
    #[serde(default = "yes")]
    pub visible: bool,
    #[serde(default)]
    pub locked: bool,
}

fn yes() -> bool {
    true
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct SceneJson {
    #[serde(default)]
    pub name: Option<String>,
    #[serde(default)]
    pub items: Vec<ItemJson>,
}

#[derive(Clone, Debug, Default, Serialize, Deserialize)]
pub struct Project {
    pub inputs: Vec<InputJson>,
    pub scenes: Vec<SceneJson>,
    /// Version del formato (Python: las menores a 2 guardaron el volumen mal y se ignora).
    #[serde(default)]
    pub schema: Option<u32>,
    #[serde(default)]
    pub master_volume: Option<f64>,
}

impl Project {
    /// Lee un config.json completo ({"config": {..., "scenes": [...]}, "inputs": [...]}). Tolerante con lo que falte.
    pub fn from_config_json(text: &str) -> Result<Project, String> {
        let v: Value = serde_json::from_str(text).map_err(|e| format!("config.json invalido: {e}"))?;
        let inputs = serde_json::from_value(v.get("inputs").cloned().unwrap_or(Value::Array(vec![]))).map_err(|e| format!("inputs: {e}"))?;
        let scenes = serde_json::from_value(v.pointer("/config/scenes").cloned().unwrap_or(Value::Array(vec![]))).map_err(|e| format!("scenes: {e}"))?;
        let schema = v.pointer("/config/schema").and_then(Value::as_u64).unwrap_or(1) as u32;
        let master_volume = v.pointer("/config/master_volume").and_then(Value::as_f64);
        Ok(Project { inputs, scenes, schema: Some(schema), master_volume })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SAMPLE: &str = r#"{"config":{"resolution":"1280x720","scenes":[{"name":"Escena 1","items":[{"input":0,"transform":{"pct":100,"x":0,"y":0},"visible":true,"locked":false},{"input":1,"transform":{"mode":"free","x":640.0,"y":360.0,"sx":0.5,"sy":0.5},"visible":false,"locked":true}]}]},
      "inputs":[{"type":"camera","name":"Cámara 1","settings":{"video_device_id":"abc"},"filters":[{"kind":"x"}],"volume":0.8,"muted":true,"buses":5,"mono":false,"audio_enabled":true,"transform":{"pct":100,"x":0,"y":0}},
                {"type":"image","name":"Logo","settings":{"file":"a.png"},"transform":{"pct":50,"x":1,"y":2}}]}"#;

    #[test]
    fn lee_version_y_volumen_general() {
        let p = Project::from_config_json(r#"{"config":{"schema":2,"master_volume":0.7},"inputs":[]}"#).unwrap();
        assert_eq!((p.schema, p.master_volume), (Some(2), Some(0.7)));
        assert_eq!(Project::from_config_json("{}").unwrap().schema, Some(1));
    }

    #[test]
    fn lee_el_formato_de_python() {
        let p = Project::from_config_json(SAMPLE).unwrap();
        assert_eq!(p.inputs.len(), 2);
        assert_eq!(p.scenes[0].items[1].transform.as_ref().unwrap().sx, Some(0.5));
        assert!(!p.scenes[0].items[1].visible && p.scenes[0].items[1].locked);
    }

    #[test]
    fn lo_que_no_se_migra_no_se_pierde_al_guardar() {
        let p = Project::from_config_json(SAMPLE).unwrap();
        let back = serde_json::to_value(&p.inputs[0]).unwrap();
        for k in ["filters", "volume", "muted", "buses", "mono", "audio_enabled"] {
            assert!(back.get(k).is_some(), "se perdio {k}");
        }
        assert_eq!(back["type"], "camera");
        assert_eq!(back["settings"]["video_device_id"], "abc");
    }

    #[test]
    fn config_vacio_o_sin_escenas() {
        let p = Project::from_config_json(r#"{"config":{},"inputs":[]}"#).unwrap();
        assert!(p.inputs.is_empty() && p.scenes.is_empty());
        assert!(Project::from_config_json("no es json").is_err());
    }
}
