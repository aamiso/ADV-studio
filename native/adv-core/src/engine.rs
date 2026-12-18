//! El motor: el modelo de escenas/inputs (model.rs) unido a los objetos reales de libobs (obs-ffi).
//! Cada operacion valida con el modelo primero y despues toca libobs; si algo falla, el modelo no cambia.
use crate::mixer::{self, clamp_mask, db_of, decay, gain_of, monitor_wants, post_fader, FLOOR_DB, ROUTE_DEFAULT};
use crate::config::Config;
use crate::model::Model;
use crate::outputs::{record_file_name, record_output_id, stream_plan, valid_bus};
use crate::project::{InputJson, ItemJson, Project, SceneJson};
use crate::transform::{Placement, Transform};
use crate::types::{input_type, is_tool, resolve_kind, INPUT_TYPES, TRANSITIONS};
use obs_ffi::{AudioEncoder, Output, Service, VideoEncoder, Filter, LevelTap, MixTap, Display, DisplayMode, Obs, Scene, SceneItem, Settings, Source, Stats, Transition, VideoSettings};
use serde_json::{Map, Value};
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::time::Instant;
use std::rc::Rc;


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
            EngineStatus::NotStarted => "Motor libobs no encontrado. Copia la carpeta \"libobs\" junto a ADV-Studio-Slint.exe (o ponlo dentro de la carpeta de la version Python).".into(),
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
/// Estado de audio de un input con sonido (volumen, silencio, solo, mono, buses, medidor).
struct AudioState {
    tap: Option<LevelTap>, // primero: se suelta antes que la fuente
    vol: f64,
    enabled: bool,
    buses: u32,
    saved_buses: Option<u32>,
    mono: bool,
    solo: bool,
    gain: f32,
    level_db: f32,
}

struct FilterHandle {
    filter: Filter,
    name: String,
}

pub struct FilterInfo {
    pub name: String,
    pub kind: String,
    pub enabled: bool,
}

pub struct Strip {
    pub uid: u32,
    pub name: String,
    pub volume: f64,
    pub muted: bool,
    pub solo: bool,
    pub mono: bool,
    pub buses: u32,
}

/// Niveles en dB (ya despues del volumen) listos para dibujar.
pub struct Levels {
    pub inputs: Vec<(u32, f32)>,
    pub master: f32,
    pub buses: [f32; 2],
}

/// Cuanto baja el medidor por lectura.
const METER_FALL_DB: f32 = 3.0;

struct InputHandle {
    audio: Option<AudioState>,
    filters: Vec<FilterHandle>,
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

struct Recording {
    output: Output,
    path: PathBuf,
    started: Instant,
}

struct Streaming {
    output: Output,
    _service: Service,
    started: Instant,
}

/// Datos de la transmision para mostrar (como stream_stats de Python).
pub struct StreamStats {
    pub dropped: i32,
    pub congestion: f64,
    pub reconnecting: bool,
}

pub struct Engine {
    // las salidas van primero: se sueltan antes que los encoders y todo lo demas
    rec: Option<Recording>,
    stream: Option<Streaming>,
    aencs: HashMap<u32, AudioEncoder>,
    venc: Option<VideoEncoder>,
    config: Config,
    available_outputs: Vec<String>,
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
    master_volume: f64,
    master_listen: bool,
    monitoring_ok: bool,
    master_tap: Option<MixTap>,
    bus_taps: Vec<(usize, MixTap)>, // mezclas A (1) y B (2)
    master_db: f32,
    bus_db: [f32; 2],
    obs: Option<Obs>, // siempre el ultimo campo
}

impl Engine {
    pub fn not_started() -> Engine {
        Engine::with(None, EngineStatus::NotStarted)
    }

    fn with(obs: Option<Obs>, status: EngineStatus) -> Engine {
        Engine {
            rec: None,
            stream: None,
            aencs: HashMap::new(),
            venc: None,
            config: Config::default(),
            available_outputs: vec![],
            status,
            model: Model::default(),
            canvas: (1280, 720),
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
            master_volume: 1.0,
            master_listen: false,
            monitoring_ok: false,
            master_tap: None,
            bus_taps: vec![],
            master_db: FLOOR_DB,
            bus_db: [FLOOR_DB; 2],
            obs,
        }
    }

    /// Inicia libobs, carga los plugins y deja listo el canal de salida con una transicion (fundido, o corte).
    pub fn start(obs_dir: &Path) -> Engine {
        Engine::start_with(obs_dir, Config::default())
    }

    /// Inicia con la resolucion y los cuadros por segundo de la configuracion.
    pub fn start_with(obs_dir: &Path, config: Config) -> Engine {
        let (w, h) = config.size();
        copy_helpers(obs_dir);
        let video = VideoSettings { fps: config.fps.clamp(1, 120), width: w, height: h };
        let obs = match Obs::start(obs_dir, &video) {
            Ok(o) => o,
            Err(e) => return Engine::with(None, EngineStatus::Failed(e)),
        };
        let mut e = Engine::with(Some(obs.clone()), EngineStatus::Running { version: obs.version().to_string() });
        e.canvas = (w, h);
        e.master_volume = 1.0;
        e.config = config;
        e.available_outputs = obs.output_types();
        e.failed_modules = obs.load_modules(obs_dir);
        e.available_inputs = obs.input_types();
        e.available_transitions = obs.transition_types();
        e.monitoring_ok = obs.set_monitoring_device("Default", "default");
        e.master_tap = Some(MixTap::attach(&obs, 0));
        e.bus_taps = [1usize, 2].iter().map(|&b| (b, MixTap::attach(&obs, b))).collect();
        e.register_extra_types();
        let want = e.config.transition.clone();
        let first = if e.transition_ok(&want) { want.as_str() } else if e.transition_ok("fade") { "fade" } else { "cut" };
        let first = first.to_string();
        if let Err(err) = e.use_transition(&first) {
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
    /// Elige la capa que se edita en la Vista previa (como las teclas 1 a 9).
    pub fn select_entry(&mut self, scene: u32, eid: u32) {
        if self.model.scene(scene).map_or(false, |s| s.entries.iter().any(|e| e.eid == eid)) {
            self.selected = Some((scene, eid));
        }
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
                let pending = false;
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
        self.add_input_hint(type_key, name, settings, None)
    }

    fn add_input_hint(&mut self, type_key: &str, name: Option<&str>, settings: Option<&Value>, camera_hint: Option<&str>) -> Result<u32, String> {
        let (kind, video, base) = self.kind_and_video(type_key)?;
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
            if type_key == "camera" && st.get("video_device_id").is_none() {
                // sin elegir dispositivo la camara sale negra: se usa el primero (o el que coincida con `value`)
                pick_camera(&source, camera_hint.unwrap_or(""))?;
            }
            let mut h = InputHandle { audio: None, filters: vec![], source, scene: None, channel: None, transform: Transform::default(), extra: Map::new() };
            if !video || kind == "dshow_input" || obs.source_flags(&kind) & 2 != 0 {
                h.source.set_audio_mixers(ROUTE_DEFAULT); // cada fuente nueva va solo al Master
                let tap = LevelTap::attach(&obs, &h.source).map_err(|e| eprintln!("no se pudo medir {}: {e}", inp.name)).ok();
                h.audio = Some(AudioState { tap, vol: 1.0, enabled: true, buses: ROUTE_DEFAULT, saved_buses: None, mono: false, solo: false, gain: gain_of(1.0, self.master_volume, false), level_db: FLOOR_DB });
                h.source.set_volume(gain_of(1.0, self.master_volume, false));
            }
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
                self.sync_monitoring();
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
        self.add_input_hint(type_key, None, Some(&st), (type_key == "camera").then_some(value.trim()))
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
                self.sync_monitoring();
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
        self.sync_monitoring();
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
        self.sync_monitoring();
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
        self.sync_monitoring();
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
        self.sync_monitoring();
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
                let mut extra = h.extra.clone();
                if let Some(a) = &h.audio {
                    extra.insert("volume".into(), a.vol.into());
                    extra.insert("muted".into(), h.source.muted().into());
                    extra.insert("buses".into(), (if a.enabled { a.buses } else { a.saved_buses.unwrap_or(ROUTE_DEFAULT) }).into());
                    extra.insert("mono".into(), a.mono.into());
                    extra.insert("audio_enabled".into(), a.enabled.into());
                } else {
                    extra.insert("buses".into(), Value::Null);
                }
                let filters: Vec<Value> = h.filters.iter().map(|f| serde_json::json!({"kind": f.filter.kind, "name": f.name, "enabled": f.filter.enabled(), "settings": serde_json::from_str::<Value>(&f.filter.settings_json()).unwrap_or(Value::Null)})).collect();
                extra.insert("filters".into(), filters.into());
                Some(InputJson { type_key: i.type_key.clone(), name: Some(i.name.clone()), settings, transform: Some(h.transform.clone()), extra })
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
        Project { inputs, scenes, schema: Some(2), master_volume: Some(self.master_volume) }
    }

    /// Recrea inputs y escenas guardados. Devuelve los avisos de lo que no se pudo restaurar.
    pub fn import_project(&mut self, p: &Project) -> Vec<String> {
        let mut problems = vec![];
        let mut map: HashMap<usize, u32> = HashMap::new();
        if let Some(m) = p.master_volume {
            self.set_master_volume(m);
        }
        for (n, it) in p.inputs.iter().enumerate() {
            match self.add_input(&it.type_key, it.name.as_deref(), Some(&it.settings)) {
                Ok(uid) => {
                    map.insert(n, uid);
                    self.restore_audio(uid, it, p.schema.unwrap_or(1) >= 2, &mut problems);
                    if let Some(h) = self.inputs.get_mut(&uid) {
                        h.extra = it.extra.iter().filter(|(k, _)| !["volume", "muted", "buses", "mono", "audio_enabled", "filters"].contains(&k.as_str())).map(|(k, v)| (k.clone(), v.clone())).collect();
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

// ---- audio: volumen, silencio, solo, mono, buses, medidores, filtros -----------------------------
impl Engine {
    fn audio(&self, uid: u32) -> Result<&AudioState, String> {
        self.inputs.get(&uid).and_then(|h| h.audio.as_ref()).ok_or_else(|| "Ese input no tiene audio.".to_string())
    }

    fn audio_mut(&mut self, uid: u32) -> Result<&mut AudioState, String> {
        self.inputs.get_mut(&uid).and_then(|h| h.audio.as_mut()).ok_or_else(|| "Ese input no tiene audio.".to_string())
    }

    fn apply_volume(&mut self, uid: u32) {
        let master = self.master_volume;
        if let Some(h) = self.inputs.get_mut(&uid) {
            let muted = h.source.muted();
            if let Some(a) = h.audio.as_mut() {
                a.gain = gain_of(a.vol, master, muted);
                h.source.set_volume(a.gain);
            }
        }
    }

    pub fn master_volume(&self) -> f64 {
        self.master_volume
    }
    pub fn master_listen(&self) -> bool {
        self.master_listen
    }
    pub fn monitoring_available(&self) -> bool {
        self.monitoring_ok
    }
    pub fn input_volume(&self, uid: u32) -> Option<f64> {
        self.audio(uid).ok().map(|a| a.vol)
    }
    pub fn input_gain(&self, uid: u32) -> Option<f32> {
        self.audio(uid).ok().map(|a| a.gain)
    }
    pub fn input_buses(&self, uid: u32) -> Option<u32> {
        self.audio(uid).ok().map(|a| a.buses)
    }
    pub fn input_muted(&self, uid: u32) -> bool {
        self.inputs.get(&uid).map_or(false, |h| h.source.muted())
    }
    pub fn input_monitoring(&self, uid: u32) -> bool {
        self.inputs.get(&uid).map_or(false, |h| h.source.monitoring())
    }
    /// Lo que libobs tiene guardado de verdad (para comprobar que los controles llegaron al motor).
    pub fn engine_audio_state(&self, uid: u32) -> Option<(f32, bool, bool, u32)> {
        self.inputs.get(&uid).map(|h| (h.source.volume(), h.source.muted(), h.source.force_mono(), h.source.audio_mixers()))
    }

    pub fn set_input_volume(&mut self, uid: u32, v: f64) -> Result<(), String> {
        self.audio_mut(uid)?.vol = v.clamp(0.0, 1.0);
        self.apply_volume(uid);
        Ok(())
    }

    pub fn set_master_volume(&mut self, v: f64) {
        self.master_volume = v.clamp(0.0, 1.0);
        let ids: Vec<u32> = self.inputs.iter().filter(|(_, h)| h.audio.as_ref().map_or(false, |a| a.enabled)).map(|(k, _)| *k).collect();
        for u in ids {
            self.apply_volume(u);
        }
    }

    pub fn set_muted(&mut self, uid: u32, on: bool) -> Result<(), String> {
        self.audio(uid)?;
        self.inputs[&uid].source.set_muted(on);
        self.apply_volume(uid); // silenciar tambien baja el volumen a 0: no se cuela por la transicion
        self.sync_monitoring();
        Ok(())
    }

    /// Mezcla izquierdo y derecho en uno solo: suena igual en los dos oidos.
    pub fn set_mono(&mut self, uid: u32, on: bool) -> Result<(), String> {
        self.audio_mut(uid)?.mono = on;
        self.inputs[&uid].source.set_force_mono(on);
        Ok(())
    }

    /// Solo: oir solo este canal por los audifonos. No cambia lo que se graba ni se transmite.
    pub fn set_solo(&mut self, uid: u32, on: bool) -> Result<(), String> {
        self.audio_mut(uid)?.solo = on;
        self.sync_monitoring();
        Ok(())
    }

    pub fn set_listen(&mut self, on: bool) {
        self.master_listen = on;
        self.sync_monitoring();
    }

    /// Manda (o quita) este canal a un bus: 0 = Master, 1 = A, 2 = B.
    pub fn set_route(&mut self, uid: u32, bus: u32, on: bool) -> Result<(), String> {
        let cur = self.audio(uid)?.buses;
        self.set_buses(uid, mixer::set_route(cur, bus, on))
    }

    /// mascara: bit 0 = pista 1 ... bit 5 = pista 6. La grabacion y la transmision usan la pista 1.
    pub fn set_buses(&mut self, uid: u32, mask: u32) -> Result<(), String> {
        let m = clamp_mask(mask);
        self.audio_mut(uid)?.buses = m;
        self.inputs[&uid].source.set_audio_mixers(m);
        Ok(())
    }

    /// Activa o quita el canal de audio de un input de video sin eliminar su video.
    pub fn set_input_audio_enabled(&mut self, uid: u32, enabled: bool) -> Result<(), String> {
        let video = self.model.input(uid).map_or(false, |i| i.video);
        let cur = self.audio(uid).map_err(|_| "Solo se puede cambiar el audio de un input de video que tenga audio.".to_string())?.enabled;
        if !video {
            return Err("Solo se puede cambiar el audio de un input de video que tenga audio.".into());
        }
        if cur == enabled {
            return Ok(());
        }
        let obs = self.obs()?.clone();
        if !enabled {
            let a = self.audio_mut(uid)?;
            a.saved_buses = Some(a.buses);
            a.enabled = false;
            a.solo = false;
            a.gain = 0.0;
            a.tap = None; // suelta el medidor
            a.level_db = FLOOR_DB;
            self.set_buses(uid, 0)?;
            let h = &self.inputs[&uid];
            h.source.set_volume(0.0);
            h.source.set_monitoring(false);
        } else {
            let tap = LevelTap::attach(&obs, &self.inputs[&uid].source).ok();
            let a = self.audio_mut(uid)?;
            a.enabled = true;
            a.tap = tap;
            let buses = a.saved_buses.take().unwrap_or(ROUTE_DEFAULT);
            self.set_buses(uid, buses)?;
            self.apply_volume(uid);
        }
        self.sync_monitoring();
        Ok(())
    }

    /// Lo que escuchas es lo que sale: solo canales con sonido que van en la mezcla y no estan silenciados.
    pub fn sync_monitoring(&mut self) {
        let live = self.model.program_inputs();
        let any_solo = self.inputs.values().any(|h| h.audio.as_ref().map_or(false, |a| a.enabled && a.solo));
        for (uid, h) in &self.inputs {
            let Some(a) = h.audio.as_ref().filter(|a| a.enabled) else { continue };
            let video = self.model.input(*uid).map_or(false, |i| i.video);
            let want = monitor_wants(any_solo, a.solo, self.master_listen, !video || live.contains(uid), h.source.muted());
            if h.source.monitoring() != want {
                h.source.set_monitoring(want);
            }
        }
    }

    /// Canales con sonido en el mezclador, en el orden de los inputs.
    pub fn strips(&self) -> Vec<Strip> {
        self.model
            .inputs
            .iter()
            .filter_map(|i| {
                let h = self.inputs.get(&i.uid)?;
                let a = h.audio.as_ref().filter(|a| a.enabled)?;
                Some(Strip { uid: i.uid, name: i.name.clone(), volume: a.vol, muted: h.source.muted(), solo: a.solo, mono: a.mono, buses: a.buses })
            })
            .collect()
    }

    /// Inputs de video que tienen audio: (uid, audio en el mezclador?).
    pub fn video_audio_switches(&self) -> Vec<(u32, bool)> {
        self.model.inputs.iter().filter(|i| i.video).filter_map(|i| Some((i.uid, self.inputs.get(&i.uid)?.audio.as_ref()?.enabled))).collect()
    }

    /// Una lectura de todos los medidores. Solo lee numeros atomicos: no espera al hilo de audio.
    pub fn poll_levels(&mut self) -> Levels {
        let mut inputs = vec![];
        for (uid, h) in self.inputs.iter_mut() {
            if let Some(a) = h.audio.as_mut() {
                if let Some(t) = &a.tap {
                    a.level_db = decay(a.level_db, post_fader(db_of(t.read()), a.gain), METER_FALL_DB);
                    inputs.push((*uid, a.level_db));
                }
            }
        }
        if let Some(t) = &self.master_tap {
            self.master_db = decay(self.master_db, db_of(t.read()), METER_FALL_DB);
        }
        for (b, t) in &self.bus_taps {
            self.bus_db[b - 1] = decay(self.bus_db[b - 1], db_of(t.read()), METER_FALL_DB);
        }
        Levels { inputs, master: self.master_db, buses: self.bus_db }
    }

    /// Cuantas veces libobs entrego audio a cada medidor (diagnostico): (master, por input).
    pub fn tap_calls(&self) -> (u64, Vec<(u32, u64)>) {
        let m = self.master_tap.as_ref().map_or(0, |t| t.calls());
        (m, self.inputs.iter().filter_map(|(u, h)| Some((*u, h.audio.as_ref()?.tap.as_ref()?.calls()))).collect())
    }

    // ---- filtros ----
    /// Filtros que se pueden agregar a este input: (id, nombre). Audio para fuentes de audio, video para las de video.
    pub fn filter_types(&self, uid: u32) -> Result<Vec<(String, String)>, String> {
        let obs = self.obs()?;
        let video = self.model.input(uid).ok_or("ese input ya no existe")?.video;
        let want = if video { 1 } else { 2 };
        let mut by_name: std::collections::BTreeMap<String, String> = Default::default();
        let mut ids = obs.filter_types();
        ids.sort();
        for id in ids {
            let f = obs.source_flags(&id);
            if f & want != 0 && f & 256 == 0 {
                // mismo nombre: gana la version mas nueva (_v2)
                by_name.insert(obs.display_name(&id).unwrap_or_else(|| id.clone()), id);
            }
        }
        Ok(by_name.into_iter().map(|(n, id)| (id, n)).collect())
    }

    fn handle(&self, uid: u32) -> Result<&InputHandle, String> {
        self.inputs.get(&uid).ok_or_else(|| "ese input ya no existe".to_string())
    }

    pub fn list_filters(&self, uid: u32) -> Vec<FilterInfo> {
        self.inputs.get(&uid).map_or(vec![], |h| h.filters.iter().map(|f| FilterInfo { name: f.name.clone(), kind: f.filter.kind.clone(), enabled: f.filter.enabled() }).collect())
    }

    pub fn add_filter(&mut self, uid: u32, kind: &str, name: Option<&str>) -> Result<(), String> {
        let obs = self.obs()?.clone();
        let label = name.map(String::from).or_else(|| obs.display_name(kind)).unwrap_or_else(|| kind.to_string());
        let h = self.handle(uid)?;
        let mut unique = label.clone();
        let mut n = 2;
        while h.filters.iter().any(|f| f.name == unique) {
            unique = format!("{label} {n}");
            n += 1;
        }
        let filter = Filter::create(&obs, kind, &unique, None)?;
        h.source.add_filter(&filter);
        self.inputs.get_mut(&uid).unwrap().filters.push(FilterHandle { filter, name: unique });
        Ok(())
    }

    pub fn remove_filter(&mut self, uid: u32, idx: usize) -> Result<(), String> {
        let h = self.inputs.get_mut(&uid).ok_or("ese input ya no existe")?;
        if idx >= h.filters.len() {
            return Err("ese filtro ya no existe".into());
        }
        let f = h.filters.remove(idx);
        h.source.remove_filter(&f.filter);
        Ok(())
    }

    /// delta -1 = subir, +1 = bajar. El orden final se lee de libobs, no se supone.
    pub fn move_filter(&mut self, uid: u32, idx: usize, delta: i32) -> Result<(), String> {
        let h = self.inputs.get_mut(&uid).ok_or("ese input ya no existe")?;
        let f = h.filters.get(idx).ok_or("ese filtro ya no existe")?;
        h.source.move_filter(&f.filter, if delta < 0 { 0 } else { 1 });
        let names = h.source.filter_names();
        h.filters.sort_by_key(|f| names.iter().position(|n| *n == f.name).unwrap_or(usize::MAX));
        Ok(())
    }

    pub fn set_filter_enabled(&mut self, uid: u32, idx: usize, on: bool) -> Result<(), String> {
        self.handle(uid)?.filters.get(idx).ok_or("ese filtro ya no existe")?.filter.set_enabled(on);
        Ok(())
    }

    pub fn filter_settings(&self, uid: u32, idx: usize) -> Result<String, String> {
        Ok(self.handle(uid)?.filters.get(idx).ok_or("ese filtro ya no existe")?.filter.settings_json())
    }

    /// Cambia ajustes del filtro (JSON con solo las claves a cambiar).
    pub fn update_filter(&mut self, uid: u32, idx: usize, json: &str) -> Result<(), String> {
        serde_json::from_str::<Value>(json).ok().filter(|v| v.is_object()).ok_or("Los ajustes deben ser un JSON como {\"db\": 6.0}.")?;
        self.handle(uid)?.filters.get(idx).ok_or("ese filtro ya no existe")?.filter.update_json(json)
    }
}

impl Engine {
    /// Vuelve a poner volumen, silencio, mono, buses, audio y filtros guardados (como import_inputs de Python).
    fn restore_audio(&mut self, uid: u32, it: &InputJson, volume_ok: bool, problems: &mut Vec<String>) {
        let name = it.name.clone().unwrap_or_default();
        let get = |k: &str| it.extra.get(k);
        let mut note = |what: &str, r: Result<(), String>| {
            if let Err(e) = r {
                problems.push(format!("{name}: {what}: {e}"));
            }
        };
        if self.audio(uid).is_ok() {
            if let (true, Some(v)) = (volume_ok, get("volume").and_then(Value::as_f64)) {
                note("volumen", self.set_input_volume(uid, v));
            }
            if get("muted").and_then(Value::as_bool) == Some(true) {
                note("silencio", self.set_muted(uid, true));
            }
            if get("mono").and_then(Value::as_bool) == Some(true) {
                note("mono", self.set_mono(uid, true));
            }
            if let Some(b) = get("buses").and_then(Value::as_u64) {
                note("buses", self.set_buses(uid, b as u32));
            }
            if get("audio_enabled").and_then(Value::as_bool) == Some(false) {
                note("audio", self.set_input_audio_enabled(uid, false));
            }
        }
        for f in get("filters").and_then(Value::as_array).into_iter().flatten() {
            let Some(kind) = f.get("kind").and_then(Value::as_str) else { continue };
            let r = self.add_filter(uid, kind, f.get("name").and_then(Value::as_str)).and_then(|_| {
                let idx = self.inputs[&uid].filters.len() - 1;
                if let Some(st) = f.get("settings").filter(|v| v.is_object()) {
                    self.update_filter(uid, idx, &st.to_string())?;
                }
                self.set_filter_enabled(uid, idx, f.get("enabled").and_then(Value::as_bool).unwrap_or(true))
            });
            note("filtro", r);
        }
    }
}

// ---- grabar y transmitir -----------------------------------------------------------------------
impl Engine {
    pub fn config(&self) -> &Config {
        &self.config
    }

    /// Cambia la configuracion. La resolucion y los cuadros por segundo se aplican al iniciar de nuevo.
    pub fn set_config(&mut self, c: Config) {
        self.config = c;
    }

    pub fn recording(&self) -> bool {
        self.rec.is_some()
    }
    pub fn streaming(&self) -> bool {
        self.stream.is_some()
    }
    pub fn rec_elapsed(&self) -> Option<u64> {
        self.rec.as_ref().map(|r| r.started.elapsed().as_secs())
    }
    pub fn stream_elapsed(&self) -> Option<u64> {
        self.stream.as_ref().map(|r| r.started.elapsed().as_secs())
    }
    pub fn rec_path(&self) -> Option<&Path> {
        self.rec.as_ref().map(|r| r.path.as_path())
    }
    /// Bytes escritos por la grabacion (para ver que de verdad avanza).
    pub fn rec_bytes(&self) -> u64 {
        self.rec.as_ref().map_or(0, |r| r.output.total_bytes())
    }

    pub fn stream_stats(&self) -> Option<StreamStats> {
        self.stream.as_ref().map(|s| StreamStats { dropped: s.output.frames_dropped(), congestion: s.output.congestion(), reconnecting: s.output.reconnecting() })
    }

    /// Un solo encoder de video para grabar y transmitir (menos CPU).
    fn ensure_encoders(&mut self) -> Result<(), String> {
        if self.venc.is_some() {
            return Ok(());
        }
        let obs = self.obs()?.clone();
        if !obs.encoder_types().iter().any(|t| t == "obs_x264") {
            return Err("No se encontró el encoder de video (x264) en el motor.".into());
        }
        let st = Settings::new(&obs);
        st.set_str("rate_control", "CBR")?;
        st.set_int("bitrate", self.config.video_bitrate as i64)?;
        st.set_int("keyint_sec", 2)?;
        st.set_str("preset", "veryfast")?;
        st.set_str("profile", "high")?;
        self.venc = Some(VideoEncoder::create(&obs, "obs_x264", "adv_video", &st)?);
        Ok(())
    }

    /// Encoder de audio de una mezcla: si grabacion y transmision usan la misma mezcla, comparten encoder.
    fn ensure_audio_encoder(&mut self, bus: u32) -> Result<(), String> {
        if self.aencs.contains_key(&bus) {
            return Ok(());
        }
        let obs = self.obs()?.clone();
        let st = Settings::new(&obs);
        st.set_int("bitrate", self.config.audio_bitrate as i64)?;
        self.aencs.insert(bus, AudioEncoder::create(&obs, "ffmpeg_aac", &format!("adv_audio_{bus}"), &st, bus as usize)?);
        Ok(())
    }

    fn release_encoders_if_idle(&mut self) {
        if self.rec.is_none() && self.stream.is_none() {
            self.aencs.clear();
            self.venc = None;
        }
    }

    pub fn start_recording(&mut self) -> Result<PathBuf, String> {
        if self.rec.is_some() {
            return Err("Ya se está grabando.".into());
        }
        let obs = self.obs()?.clone();
        let folder = if self.config.record_dir.trim().is_empty() { home_dir().join("Videos") } else { PathBuf::from(self.config.record_dir.trim()) };
        std::fs::create_dir_all(&folder).map_err(|e| format!("No se pudo crear la carpeta de grabación {}: {e}", folder.display()))?;
        let path = folder.join(record_file_name(&chrono::Local::now().format("%Y-%m-%d_%H-%M-%S").to_string()));
        let bus = valid_bus(self.config.rec_bus);
        self.ensure_encoders()?;
        let r = (|| -> Result<Output, String> {
            self.ensure_audio_encoder(bus)?;
            let st = Settings::new(&obs);
            st.set_str("path", &path.to_string_lossy())?;
            let out = Output::create(&obs, record_output_id(&self.available_outputs), "adv_rec", Some(&st))?;
            out.set_video_encoder(self.venc.as_ref().unwrap());
            out.set_audio_encoder(&self.aencs[&bus]);
            out.start().map_err(|e| if e.is_empty() { "No se pudo iniciar la grabación.".to_string() } else { e })?;
            Ok(out)
        })();
        match r {
            Ok(output) => {
                self.rec = Some(Recording { output, path: path.clone(), started: Instant::now() });
                Ok(path)
            }
            Err(e) => {
                self.release_encoders_if_idle();
                Err(e)
            }
        }
    }

    pub fn stop_recording(&mut self) {
        if let Some(r) = self.rec.take() {
            r.output.stop(10_000);
        }
        self.release_encoders_if_idle();
    }

    pub fn start_stream(&mut self) -> Result<(), String> {
        if self.stream.is_some() {
            return Err("Ya se está transmitiendo.".into());
        }
        let (url, key) = (self.config.stream_url.trim().to_string(), self.config.stream_key.trim().to_string());
        let plan = stream_plan(&url, &key, &self.available_outputs)?;
        let obs = self.obs()?.clone();
        let bus = valid_bus(self.config.stream_bus);
        self.ensure_encoders()?;
        let r = (|| -> Result<(Output, Service), String> {
            self.ensure_audio_encoder(bus)?;
            let ss = Settings::new(&obs);
            ss.set_str("server", &url)?;
            ss.set_str("key", &key)?;
            let service = Service::create(&obs, "rtmp_custom", "adv_service", &ss)?;
            let out = Output::create(&obs, plan.output_id, "adv_stream", None)?;
            out.set_video_encoder(self.venc.as_ref().unwrap());
            out.set_audio_encoder(&self.aencs[&bus]);
            out.set_service(&service);
            out.set_reconnect(20, 10);
            out.start().map_err(|e| if e.is_empty() { "No se pudo iniciar la transmisión.".to_string() } else { e })?;
            Ok((out, service))
        })();
        match r {
            Ok((output, service)) => {
                self.stream = Some(Streaming { output, _service: service, started: Instant::now() });
                Ok(())
            }
            Err(e) => {
                self.release_encoders_if_idle();
                Err(e)
            }
        }
    }

    pub fn stop_stream(&mut self) {
        if let Some(s) = self.stream.take() {
            s.output.stop(10_000);
        }
        self.release_encoders_if_idle();
    }
}

/// libobs lanza `obs-ffmpeg-mux.exe` (grabacion) buscandolo junto al programa que la usa, no junto a obs.dll.
/// Si falta ahi, se copia desde la carpeta de libobs. Si no se puede copiar, la grabacion avisara el motivo.
fn copy_helpers(obs_dir: &Path) {
    let Some(host) = std::env::current_exe().ok().and_then(|e| e.parent().map(Path::to_path_buf)) else { return };
    for name in ["obs-ffmpeg-mux.exe", "obs-amf-test.exe", "obs-nvenc-test.exe", "obs-qsv-test.exe"] {
        let (from, to) = (obs_dir.join(name), host.join(name));
        if from.exists() && !to.exists() {
            if let Err(e) = std::fs::copy(&from, &to) {
                eprintln!("no se pudo copiar {name} junto al programa: {e}");
            }
        }
    }
}

/// Pone la camara que coincide con `hint` (parte del nombre); sin pista, la primera de la lista.
fn pick_camera(source: &Source, hint: &str) -> Result<(), String> {
    let list = source.list_options("video_device_id");
    if list.is_empty() {
        return Err("No se encontró ninguna cámara conectada.".into());
    }
    let h = hint.to_lowercase();
    let (name, value) = list.iter().find(|(n, _)| h.is_empty() || n.to_lowercase().contains(&h)).ok_or_else(|| format!("Ninguna cámara coincide con '{hint}'. Disponibles: {}.", list.iter().map(|x| x.0.as_str()).collect::<Vec<_>>().join(", ")))?;
    eprintln!("Dispositivo elegido: {name}");
    source.update_json(&serde_json::json!({"video_device_id": value}).to_string())
}

fn home_dir() -> PathBuf {
    std::env::var_os("USERPROFILE").or_else(|| std::env::var_os("HOME")).map(PathBuf::from).unwrap_or_else(|| PathBuf::from("."))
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
        self.rec = None; // detiene y suelta las salidas antes que los encoders y todo lo demas
        self.stream = None;
        self.aencs.clear();
        self.venc = None;
        self.master_tap = None; // los medidores dejan de recibir audio antes de soltar nada
        self.bus_taps.clear();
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
