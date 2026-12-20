//! Atajos de teclado: mismas acciones y teclas por defecto que shortcuts.py de la version Python.
use serde_json::{Map, Value};

/// (clave, nombre, tecla por defecto)
pub const ACTIONS: [(&str, &str, &str); 17] = [
    ("cut", "Corte", "Return"),
    ("effect", "Transición", "Space"),
    ("overlay1", "Overlay 1", "Ctrl+1"),
    ("overlay2", "Overlay 2", "Ctrl+2"),
    ("overlay3", "Overlay 3", "Ctrl+3"),
    ("overlay4", "Overlay 4", "Ctrl+4"),
    ("overlay5", "Overlay 5", "Ctrl+5"),
    ("overlay6", "Overlay 6", "Ctrl+6"),
    ("overlay7", "Overlay 7", "Ctrl+7"),
    ("overlay8", "Overlay 8", "Ctrl+8"),
    ("record", "Grabar / detener", "Ctrl+R"),
    ("stream", "Transmitir / detener", ""),
    ("multiview", "Abrir Multiview", "Ctrl+M"),
    ("title", "Mostrar / ocultar título", "Ctrl+L"),
    ("bible", "Mostrar / ocultar Biblia", "Ctrl+B"),
    ("subs", "Iniciar / detener subtítulos", "Ctrl+U"),
    ("playlist_next", "Lista: siguiente", "Ctrl+Right"),
];

/// Teclas por defecto con lo que el usuario cambio (`config["shortcuts"]`).
pub fn merged(overrides: Option<&Value>) -> Vec<(&'static str, String)> {
    let empty = Map::new();
    let o = overrides.and_then(Value::as_object).unwrap_or(&empty);
    ACTIONS.iter().map(|(k, _, d)| (*k, o.get(*k).and_then(Value::as_str).map_or(d.to_string(), String::from))).collect()
}

pub fn label(action: &str) -> &'static str {
    ACTIONS.iter().find(|a| a.0 == action).map_or("?", |a| a.1)
}

/// Pares de acciones con la misma tecla.
pub fn conflicts(map: &[(&'static str, String)]) -> Vec<(&'static str, &'static str)> {
    let mut seen: Vec<(String, &'static str)> = vec![];
    let mut dup = vec![];
    for (k, key) in map.iter().filter(|(_, v)| !v.is_empty()) {
        let n = normalize(key);
        if let Some(prev) = seen.iter().find(|s| s.0 == n) {
            dup.push((prev.1, *k));
        }
        seen.push((n, k));
    }
    dup
}

/// "ctrl+r", "Ctrl+R" y "R+Ctrl" son la misma tecla; el orden queda Ctrl, Alt, Shift, tecla.
pub fn normalize(seq: &str) -> String {
    let (mut ctrl, mut alt, mut shift, mut key) = (false, false, false, String::new());
    for part in seq.split('+').map(str::trim).filter(|p| !p.is_empty()) {
        match part.to_lowercase().as_str() {
            "ctrl" | "control" => ctrl = true,
            "alt" => alt = true,
            "shift" => shift = true,
            "enter" => key = "return".into(),
            k => key = k.to_string(),
        }
    }
    chord_string(ctrl, alt, shift, &key)
}

fn chord_string(ctrl: bool, alt: bool, shift: bool, key: &str) -> String {
    format!("{}{}{}{}", if ctrl { "ctrl+" } else { "" }, if alt { "alt+" } else { "" }, if shift { "shift+" } else { "" }, key)
}

/// Convierte lo que manda Slint (texto de la tecla y modificadores) al mismo formato que `normalize`.
/// Con Ctrl, Windows entrega a veces el caracter de control (Ctrl+R = U+0012): se vuelve a la letra.
pub fn chord_of_event(text: &str, ctrl: bool, alt: bool, shift: bool) -> Option<String> {
    let c = text.chars().next()?;
    let key = match c {
        '\n' | '\r' => "return".to_string(),
        ' ' => "space".into(),
        '\u{F703}' => "right".into(),
        '\u{F702}' => "left".into(),
        '\u{F700}' => "up".into(),
        '\u{F701}' => "down".into(),
        '\u{1}'..='\u{1A}' if ctrl => ((c as u8 + 96) as char).to_string(),
        c if c.is_control() || ('\u{F700}'..='\u{F8FF}').contains(&c) => return None,
        c => c.to_lowercase().to_string(),
    };
    Some(chord_string(ctrl, alt, shift && !(key.len() == 1 && key.chars().all(char::is_alphabetic)) || shift && ctrl, &key))
}

/// Accion que corresponde a esta tecla (None si ninguna).
pub fn action_for(map: &[(&'static str, String)], chord: &str) -> Option<&'static str> {
    map.iter().find(|(_, v)| !v.is_empty() && normalize(v) == chord).map(|(k, _)| *k)
}

/// Teclas 1..9 sin modificadores.
pub fn number_key(chord: &str) -> Option<usize> {
    chord.parse::<usize>().ok().filter(|n| (1..=9).contains(n))
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn por_defecto_y_cambios() {
        let m = merged(None);
        assert_eq!(action_for(&m, "return"), Some("cut"));
        assert_eq!(action_for(&m, "space"), Some("effect"));
        assert_eq!(action_for(&m, "ctrl+r"), Some("record"));
        assert_eq!(action_for(&m, "ctrl+right"), Some("playlist_next"));
        let m = merged(Some(&json!({"record": "Ctrl+Shift+G", "cut": "", "stream": "F9"})));
        assert_eq!(action_for(&m, "ctrl+shift+g"), Some("record"));
        assert_eq!(action_for(&m, "return"), None, "una tecla vacia deja la accion sin atajo");
        assert_eq!(action_for(&m, "f9"), Some("stream"));
    }

    #[test]
    fn teclas_de_slint() {
        assert_eq!(chord_of_event("\n", false, false, false).unwrap(), "return");
        assert_eq!(chord_of_event(" ", false, false, false).unwrap(), "space");
        assert_eq!(chord_of_event("\u{12}", true, false, false).unwrap(), "ctrl+r"); // Ctrl+R como caracter de control
        assert_eq!(chord_of_event("r", true, false, false).unwrap(), "ctrl+r");
        assert_eq!(chord_of_event("R", true, false, true).unwrap(), "ctrl+shift+r");
        assert_eq!(chord_of_event("\u{F703}", true, false, false).unwrap(), "ctrl+right");
        assert_eq!(chord_of_event("1", true, false, false).unwrap(), "ctrl+1");
        assert!(chord_of_event("\u{F704}", false, false, false).is_none()); // F1 no es una tecla de texto conocida
        assert_eq!(number_key("3"), Some(3));
        assert_eq!(number_key("ctrl+3"), None);
        assert_eq!(number_key("0"), None);
    }

    #[test]
    fn repetidas() {
        let m = merged(Some(&json!({"stream": "ctrl+R"})));
        assert_eq!(conflicts(&m), vec![("record", "stream")]);
        assert!(conflicts(&merged(None)).is_empty());
        assert_eq!(normalize("Enter"), "return");
    }
}
