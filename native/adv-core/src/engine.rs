//! El motor: el modelo de escenas/inputs (model.rs) unido a los objetos reales de libobs (obs-ffi).
//! Cada operacion valida con el modelo primero y despues toca libobs; si algo falla, el modelo no cambia.
use crate::model::Model;
use crate::project::{InputJson, ItemJson, Project, SceneJson};
use crate::transform::{Placement, Transform};
use crate::types::{input_type, is_tool, resolve_kind, INPUT_TYPES, TRANSITIONS};
use obs_ffi::{Display, DisplayMode, Obs, Scene, SceneItem, Settings, Source, Stats, Transition, VideoSettings};
use serde_json::{Map, Value};
use std::collections::HashMap;
use std::path::Path;
use std::rc::Rc;

/// Video base provisional. Se reemplaza al portar la configuracion (resolution/fps de config.json).
const VIDEO: VideoSettings = VideoSettings { fps: 30, width: 1280, height: 720 };

#[derive(Debug, PartialEq)]
pub enum EngineStatus {
    NotStarted,
    Running { version: String },
    Failed(String),
}

impl EngineStatus {
    pub fn running(&self) -> bool {
        matches!(self, EngineStatus::Running { .. })
    }
    pub fn text(&self) -> String {
        match self {
            EngineStatus::NotStarted => "Motor libobs: no iniciado (indica la carpeta con --obs-dir o OBS_BIN)".into(),
            EngineStatus::Running { version } => format!("Motor libobs {version} activo"),
            EngineStatus::Failed(e) => format!("Motor libobs con error: {e}"),
        }
    }
}

/// Un tipo de input que se puede ofrecer en "Agregar input".
#[derive(Clone, Debug)]
pub struct TypeOption {
    pub key: String,
    pub label: String,
    /// Si libobs lo tiene en este equipo.
    pub available: bool,
    /// Si esta migrado a Slint+Rust. Si no, `reason` dice que falta.
    pub supported: bool,
    pub reason: Option<String>,
}

struct ExtraType {
    key: String,
    label: String,
    kind: String,
    video: bool,
}

/// Lo que libobs tiene de un input: su fuente y (si es video) su propia escena de un elemento, o su canal de audio.
struct InputHandle {
    source: Source,
    scene: Option<(Scene, SceneItem)>,
    channel: Option<u32>,
    transform: Transform,
    extra: Map<String, Value>, // campos guardados que aun no se migran (filtros, volumen...)
}

struct SceneHandle {
    scene: Scene,
    items: HashMap<u32, SceneItem>,
}

pub struct Engine {
    status: EngineStatus,
    model: Model,
    canvas: (u32, u32),
    available_inputs: Vec<String>,
    available_transitions: Vec<String>,
    extra_types: Vec<ExtraType>,
    inputs: HashMap<u32, InputHandle>,
    scenes: HashMap<u32, SceneHandle>,
    selected: Option<(u32, u32)>, // (escena, eid) que se edita en la Vista previa
    transitions: HashMap<String, Transition>,
    active_transition: Option<String>,
    preview_display: Option<Rc<Display>>,
    failed_modules: Vec<(String, String)>,
    obs: Option<Obs>, // siempre el ultimo campo
}

impl Engine {
    pub fn not_started() -> Engine {
        Engine::with(None, EngineStatus::NotStarted)
    }

    fn with(obs: Option<Obs>, status: EngineStatus) -> Engine {
        Engine {
            status,
            model: Model::default(),
            canvas: (VIDEO.width, VIDEO.height),
            available_inputs: vec![],
            available_transitions: vec![],
            extra_types: vec![],
            inputs: HashMap::new(),
            scenes: HashMap::new(),
            selected: None,
            transitions: HashMap::new(),
            active_transition: None,
            preview_display: None,
            failed_modules: vec![],
            obs,
        }
    }

    /// Inicia libobs, carga los plugins y deja listo el canal de salida con una transicion (fundido, o corte).
    pub fn start(obs_dir: &Path) -> Engine {
        let obs = match Obs::start(obs_dir, &VIDEO) {
            Ok(o) => o,
            Err(e) => return Engine::with(None, EngineStatus::Failed(e)),
        };
        let mut e = Engine::with(Some(obs.clone()), EngineStatus::Running { version: obs.version().to_string() });
        e.failed_modules = obs.load_modules(obs_dir);
        e.available_inputs = obs.input_types();
        e.available_transitions = obs.transition_types();
        e.register_extra_types();
        let first = if e.transition_ok("fade") { "fade" } else { "cut" };
        if let Err(err) = e.use_transition(first) {
            e.status = EngineStatus::Failed(err);
        }
        e
    }

    pub fn status(&self) -> &EngineStatus {
        &self.status
    }
    pub fn model(&self) -> &Model {
        &self.model
    }
    pub fn canvas(&self) -> (u32, u32) {
        self.canvas
    }
    pub fn failed_modules(&self) -> &[(String, String)] {
        &self.failed_modules
    }
    pub fn stats(&self) -> Option<Stats> {
        self.obs.as_ref().map(|o| o.stats())
    }
    pub fn selected(&self) -> Option<(u32, u32)> {
        self.selected
    }

    fn obs(&self) -> Result<&Obs, String> {
        self.obs.as_ref().ok_or_else(|| "el motor no esta activo".into())
    }

    /// Todo lo que libobs ofrece y no esta en la tabla: se agrega como `raw:<id>` (igual que la version Python).
    fn register_extra_types(&mut self) {
        let Some(obs) = self.obs.as_ref() else { return };
        let known: Vec<&str> = INPUT_TYPES.iter().flat_map(|t| t.kinds.iter().copied()).collect();
        let mut extra = vec![];
        for id in &self.available_inputs {
            if known.contains(&id.as_str()) || id == "scene" || id == "group" {
                continue;
            }
            let flags = obs.source_flags(id);
            if flags & 3 == 0 || flags & (0x100 | 0x400) != 0 {
                continue;
            }
            let label = obs.display_name(id).unwrap_or_else(|| id.clone());
            extra.push(ExtraType { key: format!("raw:{id}"), label, kind: id.clone(), video: flags & 1 != 0 });
        }
        extra.sort_by_key(|t| t.label.to_lowercase());
        extra.dedup_by(|a, b| a.kind.trim_end_matches(char::is_numeric) == b.kind.trim_end_matches(char::is_numeric) && a.label == b.label);
        self.extra_types = extra;
    }

    pub fn type_options(&self) -> Vec<TypeOption> {
        let mut v: Vec<TypeOption> = INPUT_TYPES
            .iter()
            .map(|t| {
                let available = resolve_kind(t, &self.available_inputs).is_some();
                let pending = t.key == "camera"; // falta: elegir el dispositivo (propiedades de libobs)
                TypeOption {
                    key: t.key.into(),
                    label: t.label.into(),
                    available,
                    supported: available && !pending,
                    reason: if !available { Some("No disponible en este equipo".into()) } else if pending { Some("Falta migrar la selección de dispositivo".into()) } else { None },
                }
            })
            .collect();
        v.extend(self.extra_types.iter().map(|t| TypeOption { key: t.key.clone(), label: t.label.clone(), available: true, supported: true, reason: None }));
        v
    }

    fn kind_and_video(&self, type_key: &str) -> Result<(String, bool, String), String> {
        if let Some(t) = input_type(type_key) {
            let kind = resolve_kind(t, &self.available_inputs).ok_or_else(|| format!("Este tipo de input no está disponible en este equipo ({}).", t.label))?;
            return Ok((kind.into(), t.video, t.base.into()));
        }
        let x = self.extra_types.iter().find(|t| t.key == type_key).ok_or_else(|| format!("tipo de input desconocido: {type_key}"))?;
        Ok((x.kind.clone(), x.video, x.label.clone()))
    }

    // ---- transiciones ------------------------------------------------------------
    fn transition_ok(&self, key: &str) -> bool {
        TRANSITIONS.iter().find(|t| t.0 == key).map_or(false, |t| self.available_transitions.iter().any(|a| a == t.2))
    }

    pub fn transition_list(&self) -> Vec<(String, String)> {
        TRANSITIONS.iter().filter(|t| self.available_transitions.iter().any(|a| a == t.2)).map(|t| (t.0.to_string(), t.1.to_string())).collect()
    }

    /// Hace que la transicion `key` alimente la salida en vivo (canal 0).
    fn use_transition(&mut self, key: &str) -> Result<(), String> {
        if self.active_transition.as_deref() == Some(key) {
            return Ok(());
        }
        if !self.transitions.contains_key(key) {
            let id = TRANSITIONS.iter().find(|t| t.0 == key).map(|t| t.2).ok_or("transicion desconocida")?;
            let t = Transition::create(self.obs()?, id, &format!("transicion {key}"))?;
            self.transitions.insert(key.into(), t);
        }
        let t = &self.transitions[key];
        match self.model.program.and_then(|p| self.scenes.get(&p)) {
            Some(h) => t.set(&h.scene),
            None => t.clear(),
        }
        t.set_size(self.canvas.0, self.canvas.1);
        self.obs()?.set_output_source(0, Some(t));
        self.active_transition = Some(key.into());
        Ok(())
    }

    // ---- inputs ------------------------------------------------------------------
    pub fn add_input(&mut self, type_key: &str, name: Option<&str>, settings: Option<&Value>) -> Result<u32, String> {
        let (kind, video, base) = self.kind_and_video(type_key)?;
        if input_type(type_key).map_or(false, |t| t.key == "camera") {
            return Err("La cámara aún no está migrada: falta la selección del dispositivo.".into());
        }
        let obs = self.obs()?.clone();
        let uid = self.model.add_input(type_key, name, &base, video)?;
        let result = (|| -> Result<InputHandle, String> {
            let inp = self.model.input(uid).unwrap();
            let mut st = settings.cloned().unwrap_or(Value::Null);
            if !st.is_object() {
                st = Value::Object(Map::new());
            }
            if type_key == "video" {
                st.as_object_mut().unwrap().entry("clear_on_media_end").or_insert(Value::Bool(false)); // al terminar se queda el ultimo cuadro
            }
            let s = Settings::from_json(&obs, &st.to_string())?;
            let source = Source::create(&obs, &kind, &format!("{} [{uid}]", inp.name), Some(&s))?;
            let mut h = InputHandle { source, scene: None, channel: None, transform: Transform::default(), extra: Map::new() };
            if video {
                let mut sc = Scene::create_private(&obs, &format!("escena {uid}"))?;
                let item = sc.add(&h.source)?;
                place(&item, &h.transform, self.canvas);
                sc.set_showing(true); // mantiene la fuente activa para que las miniaturas se muevan
                h.scene = Some((sc, item));
            } else {
                let used: Vec<u32> = self.inputs.values().filter_map(|i| i.channel).collect();
                let ch = (1..=crate::types::MAX_AUDIO_INPUTS as u32).find(|c| !used.contains(c)).ok_or("no quedan canales de audio")?;
                obs.set_output_source(ch, Some(&h.source));
                h.channel = Some(ch);
            }
            Ok(h)
        })();
        match result {
            Ok(h) => {
                self.inputs.insert(uid, h);
                Ok(uid)
            }
            Err(e) => {
                let _ = self.model.remove_input(uid); // no queda a medias en el modelo
                Err(e)
            }
        }
    }

    /// Agrega un input a partir del dato simple de la interfaz (ruta, direccion o texto).
    pub fn add_input_value(&mut self, type_key: &str, value: &str) -> Result<u32, String> {
        let st = crate::types::settings_from_value(type_key, value)?;
        self.add_input(type_key, None, Some(&st))
    }

    pub fn rename_input(&mut self, uid: u32, name: &str) {
        self.model.rename_input(uid, name);
    }

    pub fn remove_input(&mut self, uid: u32) -> Result<(), String> {
        for (sc, eid) in self.model.remove_input(uid)? {
            self.drop_item(sc, eid);
        }
        if let Some(h) = self.inputs.remove(&uid) {
            if let (Some(ch), Some(o)) = (h.channel, self.obs.as_ref()) {
                o.set_output_source(ch, None);
            }
            if let Some((_, item)) = h.scene {
                item.remove();
            }
        }
        if self.selected.map_or(false, |(s, e)| self.model.scene(s).map_or(true, |s| s.entries.iter().all(|x| x.eid != e))) {
            self.selected = None;
        }
        Ok(())
    }

    fn drop_item(&mut self, scene: u32, eid: u32) {
        if let Some(it) = self.scenes.get_mut(&scene).and_then(|h| h.items.remove(&eid)) {
            it.remove();
        }
    }

    pub fn input_size(&self, uid: u32) -> (u32, u32) {
        self.inputs.get(&uid).map_or((0, 0), |h| (h.source.width(), h.source.height()))
    }

    // ---- escenas -------------------------------------------------------------------
    pub fn new_scene(&mut self, name: Option<&str>) -> Result<u32, String> {
        let obs = self.obs()?.clone();
        let uid = self.model.new_scene(name);
        match Scene::create_private(&obs, &format!("composicion {uid}")) {
            Ok(mut scene) => {
                scene.set_showing(true);
                self.scenes.insert(uid, SceneHandle { scene, items: HashMap::new() });
                Ok(uid)
            }
            Err(e) => {
                let _ = self.model.remove_scene(uid);
                Err(e)
            }
        }
    }

    pub fn rename_scene(&mut self, uid: u32, name: &str) {
        self.model.rename_scene(uid, name);
    }

    pub fn duplicate_scene(&mut self, uid: u32) -> Result<u32, String> {
        let src = self.model.scene(uid).ok_or("esa escena ya no existe")?.clone();
        let new = self.new_scene(Some(&format!("{} copia", src.name)))?;
        for e in &src.entries {
            self.scene_add_with(new, e.input, Some(e.transform.clone()), e.visible, e.locked)?;
        }
        self.selected = None;
        Ok(new)
    }

    pub fn remove_scene(&mut self, uid: u32) -> Result<(), String> {
        let was_preview = self.model.preview == Some(uid);
        self.model.remove_scene(uid)?;
        if was_preview {
            self.show_preview(); // la Vista previa nunca queda en una escena borrada
        }
        self.selected = None;
        self.scenes.remove(&uid); // suelta sus elementos y la escena
        Ok(())
    }

    pub fn scene_add(&mut self, scene: u32, input: u32) -> Result<u32, String> {
        self.scene_add_with(scene, input, None, true, false)
    }

    fn scene_add_with(&mut self, scene: u32, input: u32, tr: Option<Transform>, visible: bool, locked: bool) -> Result<u32, String> {
        let src = self.input_size(input);
        let canvas = self.canvas;
        let eid = self.model.scene_add(scene, input, tr, visible, locked, canvas, src)?;
        let transform = self.model.scene(scene).and_then(|s| s.entries.iter().find(|e| e.eid == eid)).map(|e| e.transform.clone()).unwrap();
        let made = (|| -> Result<SceneItem, String> {
            let h = self.scenes.get(&scene).ok_or("esa escena ya no existe")?;
            let item = h.scene.add(&self.inputs.get(&input).ok_or("ese input ya no existe")?.source)?;
            place(&item, &transform, canvas);
            item.set_visible(visible);
            item.set_locked(locked);
            Ok(item)
        })();
        match made {
            Ok(item) => {
                self.scenes.get_mut(&scene).unwrap().items.insert(eid, item);
                self.selected = Some((scene, eid));
                Ok(eid)
            }
            Err(e) => {
                let _ = self.model.scene_remove(scene, eid);
                Err(e)
            }
        }
    }

    pub fn scene_remove(&mut self, scene: u32, eid: u32) -> Result<(), String> {
        self.model.scene_remove(scene, eid)?;
        self.drop_item(scene, eid);
        if self.selected == Some((scene, eid)) {
            self.selected = None;
        }
        Ok(())
    }

    pub fn scene_move(&mut self, scene: u32, eid: u32, delta: i32) -> Result<(), String> {
        if let Some(order) = self.model.scene_move(scene, eid, delta)? {
            if let Some(h) = self.scenes.get(&scene) {
                for (k, e) in order.iter().enumerate() {
                    if let Some(it) = h.items.get(e) {
                        it.set_order_position(k as i32); // 0 = abajo del todo
                    }
                }
            }
        }
        Ok(())
    }

    pub fn scene_set_visible(&mut self, scene: u32, eid: u32, on: bool) -> Result<(), String> {
        self.model.entry_mut(scene, eid)?.visible = on;
        if let Some(it) = self.scenes.get(&scene).and_then(|h| h.items.get(&eid)) {
            it.set_visible(on);
        }
        Ok(())
    }

    pub fn scene_set_locked(&mut self, scene: u32, eid: u32, on: bool) -> Result<(), String> {
        self.model.entry_mut(scene, eid)?.locked = on;
        if let Some(it) = self.scenes.get(&scene).and_then(|h| h.items.get(&eid)) {
            it.set_locked(on);
        }
        Ok(())
    }

    pub fn set_entry_transform(&mut self, scene: u32, eid: u32, tr: Transform) -> Result<(), String> {
        self.model.entry_mut(scene, eid)?.transform = tr.clone();
        if let Some(it) = self.scenes.get(&scene).and_then(|h| h.items.get(&eid)) {
            place(it, &tr, self.canvas);
        }
        Ok(())
    }

    // ---- Vista previa y En vivo ----------------------------------------------------------
    /// La pantalla de Vista previa dibuja la escena de `preview` (o nada).
    fn show_preview(&self) {
        if let Some(d) = &self.preview_display {
            match self.model.preview.and_then(|p| self.scenes.get(&p)) {
                Some(h) => d.set_source(Some(&h.scene)),
                None => d.set_source(None),
            }
        }
    }

    pub fn set_preview(&mut self, scene: Option<u32>) -> Result<(), String> {
        if let Some(s) = scene {
            if !self.scenes.contains_key(&s) {
                return Err("esa escena ya no existe".into());
            }
        }
        self.model.set_preview(scene);
        self.show_preview();
        Ok(())
    }

    /// Pone una escena en vivo sin transicion (para el arranque).
    pub fn set_program_direct(&mut self, scene: u32) -> Result<(), String> {
        let h = self.scenes.get(&scene).ok_or("esa escena ya no existe")?;
        if let Some(t) = self.active_transition.as_ref().and_then(|k| self.transitions.get(k)) {
            t.set(&h.scene);
        }
        self.model.program = Some(scene);
        Ok(())
    }

    /// Pasa lo que hay en Vista previa a En vivo con la transicion elegida. false si no habia nada que pasar
    /// o ya habia una transicion en curso.
    pub fn take(&mut self, key: &str, duration_ms: u32) -> Result<bool, String> {
        let (Some(pv), Some(pg)) = (self.model.preview, self.model.program) else { return Ok(false) };
        if pv == pg {
            return Ok(false);
        }
        let key = if self.transition_ok(key) { key } else { "cut" };
        self.use_transition(key)?;
        let dur = if key == "cut" { 0 } else { duration_ms };
        let t = &self.transitions[key];
        t.set_size(self.canvas.0, self.canvas.1);
        let target = &self.scenes.get(&pv).ok_or("esa escena ya no existe")?.scene;
        if !t.start(target, dur) {
            return Ok(false);
        }
        self.model.take();
        self.show_preview();
        Ok(true)
    }

    /// Si no hay escenas, cada input de video pasa a ser su propia escena (como antes). Deja En vivo y Vista previa listas.
    pub fn ensure_default_scene(&mut self) -> Result<(), String> {
        if self.model.scenes.is_empty() {
            let videos: Vec<(u32, String)> = self.model.inputs.iter().filter(|i| i.video && !is_tool(&i.type_key, &i.name)).map(|i| (i.uid, i.name.clone())).collect();
            for (uid, name) in &videos {
                let s = self.new_scene(Some(name))?;
                self.scene_add(s, *uid)?;
            }
            if videos.is_empty() {
                self.new_scene(None)?;
            }
            self.selected = None;
        }
        if self.model.program.is_none() {
            self.set_program_direct(self.model.scenes[0].uid)?;
        }
        let pv = self.model.scenes.get(1).unwrap_or(&self.model.scenes[0]).uid;
        self.set_preview(Some(pv))
    }

    /// Crea la pantalla de video. En modo `Source` es la Vista previa: el motor la mantiene al dia.
    pub fn create_display(&mut self, handle: usize, w: u32, h: u32, mode: DisplayMode) -> Result<Rc<Display>, String> {
        let d = Rc::new(Display::create(self.obs()?, handle, w, h, self.canvas, mode)?);
        if mode == DisplayMode::Source {
            self.preview_display = Some(d.clone());
            self.show_preview();
        }
        Ok(d)
    }

    // ---- guardar y abrir (formato de la version Python) -----------------------------------
    pub fn export_project(&self) -> Project {
        let idx: HashMap<u32, usize> = self.model.inputs.iter().enumerate().map(|(n, i)| (i.uid, n)).collect();
        let inputs = self
            .model
            .inputs
            .iter()
            .filter_map(|i| {
                let h = self.inputs.get(&i.uid)?;
                let settings = serde_json::from_str(&h.source.settings_json()).unwrap_or(Value::Object(Map::new()));
                Some(InputJson { type_key: i.type_key.clone(), name: Some(i.name.clone()), settings, transform: Some(h.transform.clone()), extra: h.extra.clone() })
            })
            .collect();
        let scenes = self
            .model
            .scenes
            .iter()
            .map(|s| SceneJson {
                name: Some(s.name.clone()),
                items: s.entries.iter().filter_map(|e| Some(ItemJson { input: *idx.get(&e.input)?, transform: Some(e.transform.clone()), visible: e.visible, locked: e.locked })).collect(),
            })
            .collect();
        Project { inputs, scenes }
    }

    /// Recrea inputs y escenas guardados. Devuelve los avisos de lo que no se pudo restaurar.
    pub fn import_project(&mut self, p: &Project) -> Vec<String> {
        let mut problems = vec![];
        let mut map: HashMap<usize, u32> = HashMap::new();
        for (n, it) in p.inputs.iter().enumerate() {
            match self.add_input(&it.type_key, it.name.as_deref(), Some(&it.settings)) {
                Ok(uid) => {
                    map.insert(n, uid);
                    if let Some(h) = self.inputs.get_mut(&uid) {
                        h.extra = it.extra.clone();
                        if let Some(tr) = &it.transform {
                            h.transform = tr.clone();
                            if let Some((_, item)) = &h.scene {
                                place(item, tr, self.canvas);
                            }
                        }
                    }
                }
                Err(e) => problems.push(format!("{}: {e}", it.name.as_deref().unwrap_or("?"))),
            }
        }
        for sd in &p.scenes {
            let r = (|| -> Result<(), String> {
                let sc = self.new_scene(sd.name.as_deref())?;
                for item in &sd.items {
                    if let Some(&uid) = map.get(&item.input) {
                        let tr = item.transform.clone().unwrap_or_default();
                        self.scene_add_with(sc, uid, Some(tr), item.visible, item.locked)?;
                    }
                }
                Ok(())
            })();
            if let Err(e) = r {
                problems.push(format!("escena {}: {e}", sd.name.as_deref().unwrap_or("?")));
            }
        }
        self.selected = None;
        problems
    }
}

fn place(item: &SceneItem, tr: &Transform, canvas: (u32, u32)) {
    item.set_alignment(0);
    match tr.placement(canvas) {
        Placement::Free { pos, scale } => {
            item.set_bounds(0, 0, 0.0, 0.0);
            item.set_scale(scale.0, scale.1);
            item.set_pos(pos.0, pos.1);
        }
        Placement::Fit { bounds, pos } => {
            item.set_bounds(2, 0, bounds.0, bounds.1);
            item.set_pos(pos.0, pos.1);
        }
    }
}

impl Drop for Engine {
    /// Orden de cierre: pantallas y salidas dejan de usar las escenas, luego se sueltan escenas y fuentes;
    /// `obs` (ultimo campo) cierra libobs cuando ya nadie lo usa.
    fn drop(&mut self) {
        if let Some(d) = &self.preview_display {
            d.set_source(None);
        }
        if let Some(o) = &self.obs {
            o.set_output_source(0, None);
            for h in self.inputs.values() {
                if let Some(ch) = h.channel {
                    o.set_output_source(ch, None);
                }
            }
        }
        self.transitions.clear();
        self.scenes.clear();
        for (_, h) in self.inputs.drain() {
            if let Some((_, item)) = h.scene {
                item.remove();
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sin_iniciar_no_finge_estar_activo() {
        let mut e = Engine::not_started();
        assert!(!e.status().running());
        assert!(e.create_display(1, 10, 10, DisplayMode::Main).is_err());
        assert!(e.add_input("image", None, None).is_err());
        assert!(e.new_scene(None).is_err());
        assert!(e.model().scenes.is_empty()); // una operacion fallida no deja basura en el modelo
    }

    #[test]
    fn carpeta_mala_queda_en_error() {
        assert!(matches!(Engine::start(Path::new("no-existe")).status(), EngineStatus::Failed(_)));
    }
}
