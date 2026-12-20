//! Tipos de input y transiciones. Misma tabla que core/types.py de la version Python.

pub struct InputType {
    pub key: &'static str,
    pub label: &'static str,
    /// Ids internos de libobs, en orden de preferencia.
    pub kinds: &'static [&'static str],
    pub video: bool,
    pub base: &'static str,
}

pub const INPUT_TYPES: &[InputType] = &[
    InputType { key: "camera", label: "Cámara o capturadora de video", kinds: &["dshow_input"], video: true, base: "Cámara" },
    InputType { key: "screen", label: "Captura de pantalla", kinds: &["monitor_capture", "display_capture"], video: true, base: "Pantalla" },
    InputType { key: "image", label: "Imagen", kinds: &["image_source"], video: true, base: "Imagen" },
    InputType { key: "video", label: "Video", kinds: &["ffmpeg_source"], video: true, base: "Video" },
    InputType { key: "stream", label: "Stream / SRT", kinds: &["ffmpeg_source"], video: true, base: "Stream" },
    InputType { key: "text", label: "Título o texto", kinds: &["text_gdiplus_v3", "text_gdiplus_v2", "text_gdiplus"], video: true, base: "Título" },
    InputType { key: "mic", label: "Entrada de audio (micrófono)", kinds: &["wasapi_input_capture"], video: false, base: "Micrófono" },
    InputType { key: "desktop_audio", label: "Audio de la computadora", kinds: &["wasapi_output_capture"], video: false, base: "Audio PC" },
];

/// clave, nombre en pantalla, id de libobs
pub const TRANSITIONS: &[(&str, &str, &str)] = &[
    ("cut", "Corte", "cut_transition"),
    ("fade", "Fundido", "fade_transition"),
    ("swipe", "Barrido", "swipe_transition"),
    ("slide", "Deslizar", "slide_transition"),
    ("fade_black", "Fundido a negro", "fade_to_color_transition"),
];

pub const MAX_AUDIO_INPUTS: usize = 32;
/// Textos internos de Biblia, titulos y subtitulos: no se muestran como una fuente mas (como `Input.tool`).
pub const TOOL_INPUT_NAMES: [&str; 5] = ["Biblia (texto)", "Subtítulos (texto)", "Título (texto)", "Voz (texto)", "Título (fondo)"];

pub fn is_tool(type_key: &str, name: &str) -> bool {
    match type_key {
        "text" => TOOL_INPUT_NAMES[..4].contains(&name),
        "image" | "video" => name == TOOL_INPUT_NAMES[4],
        _ => false,
    }
}

/// Ajustes de libobs a partir del unico dato que pide la interfaz (ruta, direccion o texto).
pub fn settings_from_value(type_key: &str, value: &str) -> Result<serde_json::Value, String> {
    use serde_json::json;
    let v = value.trim();
    let need = |what: &str| if v.is_empty() { Err(format!("Escribe {what}.")) } else { Ok(()) };
    Ok(match type_key {
        "image" => { need("la ruta de la imagen")?; json!({"file": v}) }
        "video" => { need("la ruta del video")?; json!({"local_file": v, "is_local_file": true, "looping": false}) }
        "stream" => { need("la dirección del stream")?; json!({"input": v, "is_local_file": false}) }
        "text" => json!({"text": value}),
        "camera" => json!({}), // el dispositivo se elige con la pista del texto (ver Engine::add_input_value)
        _ => json!({}),
    })
}

pub fn input_type(key: &str) -> Option<&'static InputType> {
    INPUT_TYPES.iter().find(|t| t.key == key)
}

/// Primer `kind` del tipo que libobs tiene registrado.
pub fn resolve_kind(t: &InputType, available: &[String]) -> Option<&'static str> {
    t.kinds.iter().copied().find(|k| available.iter().any(|a| a == k))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn ajustes_desde_valor() {
        assert_eq!(settings_from_value("image", " a.png ").unwrap()["file"], "a.png");
        assert!(settings_from_value("video", "  ").is_err());
        assert_eq!(settings_from_value("text", "Hola").unwrap()["text"], "Hola");
        assert!(settings_from_value("screen", "").unwrap().as_object().unwrap().is_empty());
    }

    #[test]
    fn resuelve_el_primer_kind_disponible() {
        let t = input_type("text").unwrap();
        assert_eq!(resolve_kind(t, &["text_gdiplus_v2".into(), "text_gdiplus".into()]), Some("text_gdiplus_v2"));
        assert_eq!(resolve_kind(t, &[]), None);
    }
    #[test]
    fn audio_no_es_video() {
        assert!(!input_type("mic").unwrap().video && input_type("camera").unwrap().video);
    }
}
