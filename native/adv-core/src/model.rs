//! Escenas, inputs y que hay en Vista previa / En vivo. Logica pura (sin libobs), igual que core/scenes.py.
//! Las escenas guardan referencias a inputs por `uid`. Cada elemento de una escena tiene su propio `eid`.
use crate::transform::Transform;
use crate::types::{input_type, MAX_AUDIO_INPUTS};

#[derive(Clone, Debug, PartialEq)]
pub struct Input {
    pub uid: u32,
    pub type_key: String,
    pub name: String,
    pub video: bool,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Entry {
    pub eid: u32,
    pub input: u32,
    pub transform: Transform,
    pub visible: bool,
    pub locked: bool,
}

#[derive(Clone, Debug, PartialEq)]
pub struct Scene {
    pub uid: u32,
    pub name: String,
    /// De abajo hacia arriba.
    pub entries: Vec<Entry>,
}

#[derive(Default)]
pub struct Model {
    pub inputs: Vec<Input>,
    pub scenes: Vec<Scene>,
    pub preview: Option<u32>,
    pub program: Option<u32>,
    next: u32,
}

impl Model {
    fn uid(&mut self) -> u32 {
        self.next += 1;
        self.next
    }

    pub fn input(&self, uid: u32) -> Option<&Input> {
        self.inputs.iter().find(|i| i.uid == uid)
    }
    pub fn scene(&self, uid: u32) -> Option<&Scene> {
        self.scenes.iter().find(|s| s.uid == uid)
    }
    fn scene_mut(&mut self, uid: u32) -> Result<&mut Scene, String> {
        self.scenes.iter_mut().find(|s| s.uid == uid).ok_or_else(|| "esa escena ya no existe".into())
    }

    // ---- inputs ----------------------------------------------------------
    pub fn unique_name(&self, base: &str) -> String {
        (1..).map(|n| format!("{base} {n}")).find(|c| self.inputs.iter().all(|i| &i.name != c)).unwrap()
    }

    /// Registra un input nuevo. `type_key` puede ser de la tabla o un tipo extra (`raw:...`, con `video` dado).
    pub fn add_input(&mut self, type_key: &str, name: Option<&str>, base: &str, video: bool) -> Result<u32, String> {
        if !video && self.inputs.iter().filter(|i| !i.video).count() >= MAX_AUDIO_INPUTS {
            return Err(format!("Por ahora se permiten hasta {MAX_AUDIO_INPUTS} inputs de audio."));
        }
        let name = match name.map(str::trim) {
            Some(n) if !n.is_empty() => n.to_string(),
            _ => self.unique_name(base),
        };
        let uid = self.uid();
        self.inputs.push(Input { uid, type_key: type_key.into(), name, video });
        Ok(uid)
    }

    pub fn rename_input(&mut self, uid: u32, name: &str) {
        let name = name.trim();
        if let (false, Some(i)) = (name.is_empty(), self.inputs.iter_mut().find(|i| i.uid == uid)) {
            i.name = name.into();
        }
    }

    /// Inputs de video que estan visibles en la escena en vivo.
    pub fn program_inputs(&self) -> Vec<u32> {
        self.program.and_then(|p| self.scene(p)).map(|s| s.entries.iter().filter(|e| e.visible).map(|e| e.input).collect()).unwrap_or_default()
    }

    pub fn input_is_live(&self, uid: u32) -> bool {
        self.program_inputs().contains(&uid)
    }

    /// Quita el input de la lista y de todas las escenas. Devuelve los (escena, eid) que habia que soltar en libobs.
    pub fn remove_input(&mut self, uid: u32) -> Result<Vec<(u32, u32)>, String> {
        if self.input_is_live(uid) {
            return Err("Ese input está en vivo. Cambia a otro antes de quitarlo.".into());
        }
        let mut dropped = vec![];
        for s in &mut self.scenes {
            for e in s.entries.iter().filter(|e| e.input == uid) {
                dropped.push((s.uid, e.eid));
            }
            s.entries.retain(|e| e.input != uid);
        }
        self.inputs.retain(|i| i.uid != uid);
        Ok(dropped)
    }

    // ---- escenas ----------------------------------------------------------
    pub fn unique_scene_name(&self) -> String {
        (1..).map(|n| format!("Escena {n}")).find(|c| self.scenes.iter().all(|s| &s.name != c)).unwrap()
    }

    pub fn new_scene(&mut self, name: Option<&str>) -> u32 {
        let name = match name.map(str::trim) {
            Some(n) if !n.is_empty() => n.to_string(),
            _ => self.unique_scene_name(),
        };
        let uid = self.uid();
        self.scenes.push(Scene { uid, name, entries: vec![] });
        uid
    }

    pub fn rename_scene(&mut self, uid: u32, name: &str) {
        let name = name.trim();
        if let (false, Ok(s)) = (name.is_empty(), self.scene_mut(uid)) {
            s.name = name.into();
        }
    }

    /// Quita la escena. Devuelve los eid que habia que soltar en libobs.
    /// La escena en vivo no se puede quitar; si era la de Vista previa, la previa pasa a la que esta en vivo.
    pub fn remove_scene(&mut self, uid: u32) -> Result<Vec<u32>, String> {
        if self.program == Some(uid) {
            return Err("Esa escena está en vivo. Cambia a otra antes de quitarla.".into());
        }
        let s = self.scene(uid).ok_or("esa escena ya no existe")?;
        let eids = s.entries.iter().map(|e| e.eid).collect();
        if self.preview == Some(uid) {
            self.preview = self.program;
        }
        self.scenes.retain(|s| s.uid != uid);
        Ok(eids)
    }

    // ---- elementos de una escena ---------------------------------------------
    /// Agrega un input a una escena. `src` = tamano de la fuente (para la regla de medio tamano).
    /// Sin transformacion: la primera fuente llena el lienzo; las siguientes entran a medio tamano.
    pub fn scene_add(&mut self, scene: u32, input: u32, transform: Option<Transform>, visible: bool, locked: bool, canvas: (u32, u32), src: (u32, u32)) -> Result<u32, String> {
        if !self.input(input).ok_or("ese input ya no existe")?.video {
            return Err("En una escena solo se pueden poner fuentes de video.".into());
        }
        let eid = self.uid();
        let s = self.scene_mut(scene)?;
        let transform = transform.unwrap_or_else(|| if s.entries.is_empty() { Transform::default() } else { Transform::half_size(canvas, src) });
        s.entries.push(Entry { eid, input, transform, visible, locked });
        Ok(eid)
    }

    pub fn scene_remove(&mut self, scene: u32, eid: u32) -> Result<(), String> {
        self.scene_mut(scene)?.entries.retain(|e| e.eid != eid);
        Ok(())
    }

    /// `delta` +1 sube una capa, -1 baja una capa. Devuelve el orden nuevo (eid de abajo hacia arriba) si cambio.
    pub fn scene_move(&mut self, scene: u32, eid: u32, delta: i32) -> Result<Option<Vec<u32>>, String> {
        let s = self.scene_mut(scene)?;
        let i = s.entries.iter().position(|e| e.eid == eid).ok_or("ese elemento ya no existe")?;
        let j = (i as i64 + delta as i64).clamp(0, s.entries.len() as i64 - 1) as usize;
        if i == j {
            return Ok(None);
        }
        let e = s.entries.remove(i);
        s.entries.insert(j, e);
        Ok(Some(s.entries.iter().map(|e| e.eid).collect()))
    }

    pub fn entry_mut(&mut self, scene: u32, eid: u32) -> Result<&mut Entry, String> {
        self.scene_mut(scene)?.entries.iter_mut().find(|e| e.eid == eid).ok_or_else(|| "ese elemento ya no existe".into())
    }

    // ---- que se ve y que se edita ----------------------------------------------
    pub fn set_preview(&mut self, scene: Option<u32>) {
        self.preview = scene;
    }

    /// Pasa Vista previa a En vivo y viceversa. false si no hay nada que pasar.
    pub fn take(&mut self) -> bool {
        match (self.preview, self.program) {
            (Some(p), g) if Some(p) != g => {
                self.preview = g;
                self.program = Some(p);
                true
            }
            _ => false,
        }
    }

    /// El primer video con linea de tiempo de la escena, o el elegido si esta en ella.
    pub fn media_input(&self, scene: u32, selected: Option<u32>) -> Option<u32> {
        let s = self.scene(scene)?;
        let is_video = |uid: u32| self.input(uid).map_or(false, |i| i.type_key == "video");
        selected.filter(|u| s.entries.iter().any(|e| e.input == *u) && is_video(*u)).or_else(|| s.entries.iter().find(|e| e.visible && is_video(e.input)).map(|e| e.input))
    }

    /// El elemento mas alto (visible, no bloqueado) bajo el punto (coordenadas del lienzo).
    pub fn pick_entry(&self, scene: u32, cx: f64, cy: f64, canvas: (u32, u32), size_of: impl Fn(u32) -> (u32, u32)) -> Option<u32> {
        self.scene(scene)?.entries.iter().rev().filter(|e| e.visible && !e.locked).find_map(|e| {
            let (x, y, w, h) = e.transform.content_rect(canvas, size_of(e.input))?;
            ((cx - x).abs() <= w / 2.0 && (cy - y).abs() <= h / 2.0).then_some(e.eid)
        })
    }
}

pub fn type_is_video(type_key: &str) -> Option<bool> {
    input_type(type_key).map(|t| t.video)
}

#[cfg(test)]
mod tests {
    use super::*;
    const C: (u32, u32) = (1280, 720);

    fn model() -> (Model, u32, u32, u32) {
        let mut m = Model::default();
        let cam = m.add_input("camera", None, "Cámara", true).unwrap();
        let img = m.add_input("image", None, "Imagen", true).unwrap();
        let mic = m.add_input("mic", None, "Micrófono", false).unwrap();
        (m, cam, img, mic)
    }

    #[test]
    fn nombres_unicos_con_numero() {
        let (mut m, ..) = model();
        assert_eq!(m.inputs[0].name, "Cámara 1");
        let c2 = m.add_input("camera", None, "Cámara", true).unwrap();
        assert_eq!(m.input(c2).unwrap().name, "Cámara 2");
        let c3 = m.add_input("camera", Some("  Mi cámara "), "Cámara", true).unwrap();
        assert_eq!(m.input(c3).unwrap().name, "Mi cámara");
        m.rename_input(c3, "   "); // nombre vacio: se queda como estaba
        assert_eq!(m.input(c3).unwrap().name, "Mi cámara");
    }

    #[test]
    fn maximo_de_inputs_de_audio() {
        let mut m = Model::default();
        for _ in 0..MAX_AUDIO_INPUTS {
            m.add_input("mic", None, "Micrófono", false).unwrap();
        }
        assert!(m.add_input("mic", None, "Micrófono", false).unwrap_err().contains("hasta 32"));
        assert!(m.add_input("camera", None, "Cámara", true).is_ok()); // el limite es solo de audio
    }

    #[test]
    fn escena_solo_acepta_video() {
        let (mut m, _, _, mic) = model();
        let s = m.new_scene(None);
        assert_eq!(m.scenes[0].name, "Escena 1");
        assert!(m.scene_add(s, mic, None, true, false, C, (0, 0)).unwrap_err().contains("solo se pueden poner fuentes de video"));
    }

    #[test]
    fn primera_fuente_llena_y_la_segunda_entra_a_medio_tamano() {
        let (mut m, cam, img, _) = model();
        let s = m.new_scene(None);
        let e1 = m.scene_add(s, cam, None, true, false, C, (1920, 1080)).unwrap();
        let e2 = m.scene_add(s, img, None, true, false, C, (1920, 1080)).unwrap();
        let sc = m.scene(s).unwrap();
        assert_eq!(sc.entries[0].transform, Transform::default());
        assert_eq!(sc.entries[1].transform.content_rect(C, (1920, 1080)), Some((640.0, 360.0, 640.0, 360.0)));
        assert_eq!((sc.entries[0].eid, sc.entries[1].eid), (e1, e2));
    }

    #[test]
    fn mover_capas_y_limites() {
        let (mut m, cam, img, _) = model();
        let s = m.new_scene(None);
        let a = m.scene_add(s, cam, None, true, false, C, (10, 10)).unwrap();
        let b = m.scene_add(s, img, None, true, false, C, (10, 10)).unwrap();
        assert_eq!(m.scene_move(s, a, 1).unwrap(), Some(vec![b, a]));
        assert_eq!(m.scene_move(s, a, 1).unwrap(), None); // ya esta arriba
        assert_eq!(m.scene_move(s, a, -5).unwrap(), Some(vec![a, b])); // se limita al fondo
    }

    #[test]
    fn la_escena_en_vivo_no_se_quita_y_la_previa_se_reasigna() {
        let (mut m, ..) = model();
        let (a, b) = (m.new_scene(None), m.new_scene(None));
        m.program = Some(a);
        m.preview = Some(b);
        assert!(m.remove_scene(a).unwrap_err().contains("está en vivo"));
        m.remove_scene(b).unwrap();
        assert_eq!(m.preview, Some(a)); // la previa nunca queda en una escena borrada
    }

    #[test]
    fn quitar_input_en_vivo_se_rechaza_y_si_no_se_suelta_de_todas_las_escenas() {
        let (mut m, cam, img, _) = model();
        let (a, b) = (m.new_scene(None), m.new_scene(None));
        let ea = m.scene_add(a, cam, None, true, false, C, (10, 10)).unwrap();
        let eb = m.scene_add(b, cam, None, true, false, C, (10, 10)).unwrap();
        m.scene_add(b, img, None, true, false, C, (10, 10)).unwrap();
        m.program = Some(a);
        assert!(m.remove_input(cam).unwrap_err().contains("está en vivo"));
        m.program = Some(b);
        m.scene_move(b, eb, 1).unwrap();
        m.entry_mut(a, ea).unwrap().visible = false; // oculto en la escena en vivo no cuenta
        m.program = Some(a);
        let mut dropped = m.remove_input(cam).unwrap();
        dropped.sort();
        assert_eq!(dropped, vec![(a, ea), (b, eb)]);
        assert!(m.input(cam).is_none() && m.scene(b).unwrap().entries.len() == 1);
    }

    #[test]
    fn pasar_intercambia_previa_y_en_vivo() {
        let (mut m, ..) = model();
        let (a, b) = (m.new_scene(None), m.new_scene(None));
        m.program = Some(a);
        m.preview = Some(a);
        assert!(!m.take()); // previa == en vivo: nada que pasar
        m.preview = Some(b);
        assert!(m.take());
        assert_eq!((m.program, m.preview), (Some(b), Some(a)));
    }

    #[test]
    fn elegir_elemento_bajo_el_punto_ignora_ocultos_y_bloqueados() {
        let (mut m, cam, img, _) = model();
        let s = m.new_scene(None);
        let _fondo = m.scene_add(s, cam, None, true, false, C, (1280, 720)).unwrap();
        let top = m.scene_add(s, img, None, true, false, C, (1280, 720)).unwrap(); // medio tamano, centrado
        let size = |_| (1280, 720);
        assert_eq!(m.pick_entry(s, 640.0, 360.0, C, size), Some(top));
        assert_eq!(m.pick_entry(s, 10.0, 10.0, C, size).map(|e| e != top), Some(true)); // fuera del pequeno: el de abajo
        m.entry_mut(s, top).unwrap().locked = true;
        assert_ne!(m.pick_entry(s, 640.0, 360.0, C, size), Some(top));
    }

    #[test]
    fn video_con_linea_de_tiempo() {
        let mut m = Model::default();
        let img = m.add_input("image", None, "Imagen", true).unwrap();
        let vid = m.add_input("video", None, "Video", true).unwrap();
        let s = m.new_scene(None);
        m.scene_add(s, img, None, true, false, C, (1, 1)).unwrap();
        m.scene_add(s, vid, None, true, false, C, (1, 1)).unwrap();
        assert_eq!(m.media_input(s, None), Some(vid));
        assert_eq!(m.media_input(s, Some(img)), Some(vid)); // el elegido no es un video
    }
}
