//! Posicion y tamano de un elemento en el lienzo. Mismas reglas que core/transform.py.
//! Dos modos: "fit" (pct, x, y: llena el lienzo sin deformar) y "free" (centro x,y y escala sx,sy).
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Transform {
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub mode: Option<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub pct: Option<f64>,
    #[serde(default)]
    pub x: f64,
    #[serde(default)]
    pub y: f64,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub sx: Option<f64>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub sy: Option<f64>,
}

impl Default for Transform {
    fn default() -> Self {
        Transform::fit(100.0, 0.0, 0.0)
    }
}

/// Lo que se le pide a libobs para colocar el elemento.
#[derive(Clone, Debug, PartialEq)]
pub enum Placement {
    /// Sin limites: posicion (centro del objeto en su esquina, alineacion 0) y escala.
    Free { pos: (f32, f32), scale: (f32, f32) },
    /// Escalar al interior de un rectangulo `bounds` centrado en `pos`.
    Fit { bounds: (f32, f32), pos: (f32, f32) },
}

impl Transform {
    pub fn fit(pct: f64, x: f64, y: f64) -> Self {
        Transform { mode: None, pct: Some(pct), x, y, sx: None, sy: None }
    }

    /// Libre: (cx, cy) centro y (w, h) tamano en pixeles del lienzo; `src` = tamano de la fuente.
    pub fn free(cx: f64, cy: f64, w: f64, h: f64, src: (u32, u32)) -> Option<Self> {
        let (sw, sh) = (src.0 as f64, src.1 as f64);
        (sw > 0.0 && sh > 0.0).then(|| Transform { mode: Some("free".into()), pct: None, x: cx, y: cy, sx: Some(w.max(4.0) / sw), sy: Some(h.max(4.0) / sh) })
    }

    fn free_scale(&self) -> Option<(f64, f64)> {
        (self.mode.as_deref() == Some("free")).then_some(()).and(self.sx.zip(self.sy))
    }

    /// A partir de la segunda fuente de una escena entra a medio tamano y centrada.
    pub fn half_size(canvas: (u32, u32), src: (u32, u32)) -> Transform {
        let (w, h) = (canvas.0 as f64, canvas.1 as f64);
        if src.0 > 0 && src.1 > 0 {
            let k = (w / 2.0 / src.0 as f64).min(h / 2.0 / src.1 as f64);
            Transform::free(w / 2.0, h / 2.0, src.0 as f64 * k, src.1 as f64 * k, src).unwrap()
        } else {
            Transform::fit(50.0, 0.0, 0.0)
        }
    }

    pub fn placement(&self, canvas: (u32, u32)) -> Placement {
        let (w, h) = (canvas.0 as f64, canvas.1 as f64);
        if let Some((sx, sy)) = self.free_scale() {
            return Placement::Free { pos: (self.x as f32, self.y as f32), scale: (sx as f32, sy as f32) };
        }
        let pct = self.pct.unwrap_or(100.0).max(1.0);
        Placement::Fit { bounds: ((w * pct / 100.0) as f32, (h * pct / 100.0) as f32), pos: ((w / 2.0 + self.x) as f32, (h / 2.0 + self.y) as f32) }
    }

    /// (cx, cy, ancho, alto) de lo que se ve, en pixeles del lienzo. None si la fuente aun no tiene tamano.
    pub fn content_rect(&self, canvas: (u32, u32), src: (u32, u32)) -> Option<(f64, f64, f64, f64)> {
        let (sw, sh) = (src.0 as f64, src.1 as f64);
        if sw <= 0.0 || sh <= 0.0 {
            return None;
        }
        if let Some((sx, sy)) = self.free_scale() {
            return Some((self.x, self.y, sw * sx, sh * sy));
        }
        let (w, h) = (canvas.0 as f64, canvas.1 as f64);
        let pct = self.pct.unwrap_or(100.0).max(1.0);
        let k = (w * pct / 100.0 / sw).min(h * pct / 100.0 / sh);
        Some((w / 2.0 + self.x, h / 2.0 + self.y, sw * k, sh * k))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const C: (u32, u32) = (1280, 720);

    #[test]
    fn fit_llena_y_se_centra() {
        assert_eq!(Transform::default().placement(C), Placement::Fit { bounds: (1280.0, 720.0), pos: (640.0, 360.0) });
        assert_eq!(Transform::fit(50.0, 10.0, -5.0).placement(C), Placement::Fit { bounds: (640.0, 360.0), pos: (650.0, 355.0) });
    }
    #[test]
    fn pct_minimo_es_uno() {
        assert_eq!(Transform::fit(0.0, 0.0, 0.0).placement(C), Placement::Fit { bounds: (12.8, 7.2), pos: (640.0, 360.0) });
    }
    #[test]
    fn medio_tamano_conserva_proporcion() {
        let t = Transform::half_size(C, (1920, 1080));
        assert_eq!(t.content_rect(C, (1920, 1080)), Some((640.0, 360.0, 640.0, 360.0)));
        assert_eq!(Transform::half_size(C, (0, 0)), Transform::fit(50.0, 0.0, 0.0)); // fuente sin tamano todavia
    }
    #[test]
    fn libre_exige_fuente_con_tamano_y_minimo_4px() {
        assert!(Transform::free(1.0, 1.0, 10.0, 10.0, (0, 0)).is_none());
        let t = Transform::free(100.0, 50.0, 1.0, 1.0, (100, 100)).unwrap();
        assert_eq!((t.sx, t.sy), (Some(0.04), Some(0.04)));
    }
    #[test]
    fn json_compatible_con_python() {
        let fit: Transform = serde_json::from_str(r#"{"pct": 100, "x": 0, "y": 0}"#).unwrap();
        assert_eq!(fit, Transform::default());
        assert_eq!(serde_json::to_string(&fit).unwrap(), r#"{"pct":100.0,"x":0.0,"y":0.0}"#);
        let free: Transform = serde_json::from_str(r#"{"mode":"free","x":640.0,"y":360.0,"sx":0.5,"sy":0.5}"#).unwrap();
        assert!(matches!(free.placement(C), Placement::Free { scale: (0.5, 0.5), .. }));
    }
}
