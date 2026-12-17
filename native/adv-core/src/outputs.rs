//! Reglas puras de grabacion y transmision (mismas validaciones y mensajes que core/outputs.py).

#[derive(Debug, PartialEq)]
pub struct StreamPlan {
    pub output_id: &'static str,
}

/// Que salida usar para esta direccion. Los errores son los mismos textos de la version Python.
pub fn stream_plan(url: &str, key: &str, available: &[String]) -> Result<StreamPlan, String> {
    let (url, key) = (url.trim(), key.trim());
    if url.is_empty() {
        return Err("Falta la dirección del servidor. Se pone en Configuración > Transmisión.".into());
    }
    let scheme = url.split_once("://").map(|s| s.0.to_lowercase()).unwrap_or_default();
    if scheme == "srt" || scheme == "rist" {
        if !available.iter().any(|a| a == "ffmpeg_mpegts_muxer") {
            return Err("Este motor no trae la salida SRT.".into());
        }
        return Ok(StreamPlan { output_id: "ffmpeg_mpegts_muxer" });
    }
    if key.is_empty() {
        return Err("Falta la clave de transmisión. Se pone en Configuración > Transmisión.".into());
    }
    Ok(StreamPlan { output_id: "rtmp_output" })
}

/// "mp4_output" si el motor lo trae; si no, el muxer de ffmpeg.
pub fn record_output_id(available: &[String]) -> &'static str {
    if available.iter().any(|a| a == "mp4_output") { "mp4_output" } else { "ffmpeg_muxer" }
}

/// Mezcla valida (0 = Master, 1 = A, 2 = B); cualquier otro valor cae a Master.
pub fn valid_bus(b: u32) -> u32 {
    if b <= 2 { b } else { 0 }
}

pub fn record_file_name(stamp: &str) -> String {
    format!("culto-{stamp}.mp4")
}

#[cfg(test)]
mod tests {
    use super::*;
    fn all() -> Vec<String> { ["rtmp_output", "ffmpeg_mpegts_muxer", "mp4_output"].map(String::from).to_vec() }

    #[test]
    fn transmision_valida_como_python() {
        assert!(stream_plan("", "k", &all()).unwrap_err().starts_with("Falta la dirección"));
        assert!(stream_plan("rtmp://x/live", "  ", &all()).unwrap_err().starts_with("Falta la clave"));
        assert_eq!(stream_plan("rtmp://x/live", "k", &all()).unwrap().output_id, "rtmp_output");
        assert_eq!(stream_plan("rtmps://x/live", "k", &all()).unwrap().output_id, "rtmp_output");
        assert_eq!(stream_plan("SRT://host:9000", "", &all()).unwrap().output_id, "ffmpeg_mpegts_muxer");
        assert!(stream_plan("srt://h", "", &[]).unwrap_err().contains("SRT"));
    }

    #[test]
    fn grabacion() {
        assert_eq!(record_output_id(&all()), "mp4_output");
        assert_eq!(record_output_id(&[]), "ffmpeg_muxer");
        assert_eq!((valid_bus(2), valid_bus(7)), (2, 0));
        assert_eq!(record_file_name("2026-12-17_09-00-00"), "culto-2026-12-17_09-00-00.mp4");
    }
}
