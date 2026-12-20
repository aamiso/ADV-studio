//! Objetos de libobs con dueno: ajustes, fuentes, escenas, elementos de escena y transiciones.
//! Todos guardan una copia de `Obs`, asi que nunca sobreviven al cierre de libobs.
use crate::{Obs, Result, Vec2};
use std::ffi::{c_void, CStr, CString};
use std::ptr::null_mut;

fn cstr(s: &str) -> Result<CString> {
    CString::new(s).map_err(|_| format!("texto con byte nulo: {s:?}"))
}

/// Cualquier cosa que sea (o contenga) un `obs_source_t*`: fuentes, escenas y transiciones.
pub trait AsSourcePtr {
    fn source_ptr(&self) -> *mut c_void;
}

/// obs_data_t: ajustes de una fuente.
pub struct Settings {
    obs: Obs,
    ptr: *mut c_void,
}

impl Settings {
    pub(crate) fn raw(&self) -> *mut c_void {
        self.ptr
    }
    pub fn new(obs: &Obs) -> Settings {
        Settings { obs: obs.clone(), ptr: unsafe { (obs.api().data_create)() } }
    }
    /// Desde JSON (el formato que guarda config.json en "settings").
    pub fn from_json(obs: &Obs, json: &str) -> Result<Settings> {
        let p = unsafe { (obs.api().data_create_from_json)(cstr(json)?.as_ptr()) };
        if p.is_null() {
            return Err("JSON de ajustes invalido".into());
        }
        Ok(Settings { obs: obs.clone(), ptr: p })
    }
    pub fn set_int(&self, k: &str, v: i64) -> Result<()> {
        unsafe { (self.obs.api().data_set_int)(self.ptr, cstr(k)?.as_ptr(), v) };
        Ok(())
    }
    pub fn set_str(&self, k: &str, v: &str) -> Result<()> {
        unsafe { (self.obs.api().data_set_string)(self.ptr, cstr(k)?.as_ptr(), cstr(v)?.as_ptr()) };
        Ok(())
    }
    pub fn set_bool(&self, k: &str, v: bool) -> Result<()> {
        unsafe { (self.obs.api().data_set_bool)(self.ptr, cstr(k)?.as_ptr(), v) };
        Ok(())
    }
    pub fn set_f64(&self, k: &str, v: f64) -> Result<()> {
        unsafe { (self.obs.api().data_set_double)(self.ptr, cstr(k)?.as_ptr(), v) };
        Ok(())
    }
    pub fn to_json(&self) -> String {
        let p = unsafe { (self.obs.api().data_get_json)(self.ptr) };
        if p.is_null() { "{}".into() } else { unsafe { CStr::from_ptr(p) }.to_string_lossy().into_owned() }
    }
}

impl Drop for Settings {
    fn drop(&mut self) {
        unsafe { (self.obs.api().data_release)(self.ptr) }
    }
}

/// obs_source_t con una referencia propia.
pub struct Source {
    obs: Obs,
    ptr: *mut c_void,
}

impl Source {
    pub fn create(obs: &Obs, id: &str, name: &str, settings: Option<&Settings>) -> Result<Source> {
        let p = unsafe { (obs.api().source_create)(cstr(id)?.as_ptr(), cstr(name)?.as_ptr(), settings.map_or(null_mut(), |s| s.ptr), null_mut()) };
        if p.is_null() {
            return Err(format!("libobs no pudo crear la fuente '{id}'"));
        }
        Ok(Source { obs: obs.clone(), ptr: p })
    }
    pub fn width(&self) -> u32 {
        unsafe { (self.obs.api().source_get_width)(self.ptr) }
    }
    pub fn height(&self) -> u32 {
        unsafe { (self.obs.api().source_get_height)(self.ptr) }
    }
    /// Cambia ajustes (JSON). Solo se tocan las claves que vengan; las demas se quedan.
    pub fn update_json(&self, json: &str) -> Result<()> {
        let st = Settings::from_json(&self.obs, json)?;
        unsafe { (self.obs.api().source_update)(self.ptr, st.ptr) };
        Ok(())
    }
    /// Opciones de una propiedad de lista de la fuente (por ejemplo `video_device_id`): (nombre, valor).
    /// Las desactivadas y las sin valor no se devuelven.
    pub fn list_options(&self, prop: &str) -> Vec<(String, String)> {
        let a = self.obs.api();
        let Ok(name) = CString::new(prop) else { return vec![] };
        let props = unsafe { (a.source_properties)(self.ptr) };
        if props.is_null() {
            return vec![];
        }
        let mut out = vec![];
        let p = unsafe { (a.properties_get)(props, name.as_ptr()) };
        if !p.is_null() {
            for i in 0..unsafe { (a.list_count)(p) } {
                let (n, v) = unsafe { ((a.list_name)(p, i), (a.list_string)(p, i)) };
                if n.is_null() || v.is_null() || unsafe { (a.list_disabled)(p, i) } {
                    continue;
                }
                let v = unsafe { CStr::from_ptr(v) }.to_string_lossy().into_owned();
                if !v.is_empty() {
                    out.push((unsafe { CStr::from_ptr(n) }.to_string_lossy().into_owned(), v));
                }
            }
        }
        unsafe { (a.properties_destroy)(props) }; // las opciones ya se copiaron
        out
    }
    pub fn set_volume(&self, v: f32) {
        unsafe { (self.obs.api().source_set_volume)(self.ptr, v) }
    }
    pub fn volume(&self) -> f32 {
        unsafe { (self.obs.api().source_get_volume)(self.ptr) }
    }
    pub fn set_muted(&self, on: bool) {
        unsafe { (self.obs.api().source_set_muted)(self.ptr, on) }
    }
    pub fn muted(&self) -> bool {
        unsafe { (self.obs.api().source_muted)(self.ptr) }
    }
    /// Audio mono: mezcla izquierdo y derecho (OBS_SOURCE_FLAG_FORCE_MONO = 2).
    pub fn set_force_mono(&self, on: bool) {
        let f = unsafe { (self.obs.api().source_get_flags)(self.ptr) };
        unsafe { (self.obs.api().source_set_flags)(self.ptr, if on { f | 2 } else { f & !2 }) }
    }
    pub fn force_mono(&self) -> bool {
        let f = unsafe { (self.obs.api().source_get_flags)(self.ptr) };
        f & 2 != 0
    }
    /// Mascara de pistas (bit 0 = pista 1 ... bit 5 = pista 6).
    pub fn audio_mixers(&self) -> u32 {
        unsafe { (self.obs.api().source_get_mixers)(self.ptr) }
    }
    pub fn set_audio_mixers(&self, mask: u32) {
        unsafe { (self.obs.api().source_set_mixers)(self.ptr, mask) }
    }
    pub fn set_monitoring(&self, on: bool) {
        unsafe { (self.obs.api().source_set_monitoring)(self.ptr, on) }
    }
    pub fn monitoring(&self) -> bool {
        unsafe { (self.obs.api().source_get_monitoring)(self.ptr) }
    }
    pub fn add_filter(&self, f: &Filter) {
        unsafe { (self.obs.api().filter_add)(self.ptr, f.src.ptr) }
    }
    pub fn remove_filter(&self, f: &Filter) {
        unsafe { (self.obs.api().filter_remove)(self.ptr, f.src.ptr) }
    }
    /// Nombres de los filtros en el orden en que libobs los aplica.
    pub fn filter_names(&self) -> Vec<String> {
        unsafe extern "C" fn each(_parent: *mut c_void, child: *mut c_void, param: *mut c_void) {
            // el puntero del nombre solo vale durante esta llamada: se copia
            let out = unsafe { &mut *(param as *mut (Vec<String>, *const crate::Obs)) };
            let name = unsafe { ((*out.1).api().source_get_name)(child) };
            if !name.is_null() {
                out.0.push(unsafe { CStr::from_ptr(name) }.to_string_lossy().into_owned());
            }
        }
        let mut out = (Vec::new(), &self.obs as *const Obs);
        unsafe { (self.obs.api().source_enum_filters)(self.ptr, each, &mut out as *mut _ as *mut c_void) };
        out.0
    }
    /// movement: 0 subir, 1 bajar, 2 al principio, 3 al final.
    pub fn move_filter(&self, f: &Filter, movement: i32) {
        unsafe { (self.obs.api().filter_set_order)(self.ptr, f.src.ptr, movement) }
    }
    /// Ajustes actuales como JSON (para guardar el proyecto).
    pub fn settings_json(&self) -> String {
        let d = unsafe { (self.obs.api().source_get_settings)(self.ptr) };
        if d.is_null() {
            return "{}".into();
        }
        let s = Settings { obs: self.obs.clone(), ptr: d }; // get_settings entrega una referencia: Drop la suelta
        s.to_json()
    }
}

impl AsSourcePtr for Source {
    fn source_ptr(&self) -> *mut c_void {
        self.ptr
    }
}

impl Drop for Source {
    fn drop(&mut self) {
        unsafe { (self.obs.api().source_release)(self.ptr) }
    }
}

/// Escena privada de libobs (no aparece en listas de OBS; la usa solo ADV Studio).
pub struct Scene {
    obs: Obs,
    ptr: *mut c_void,
    src: *mut c_void,
    showing: bool,
}

impl Scene {
    pub fn create_private(obs: &Obs, name: &str) -> Result<Scene> {
        let p = unsafe { (obs.api().scene_create_private)(cstr(name)?.as_ptr()) };
        if p.is_null() {
            return Err("libobs no pudo crear la escena".into());
        }
        let src = unsafe { (obs.api().scene_get_source)(p) };
        Ok(Scene { obs: obs.clone(), ptr: p, src, showing: false })
    }

    pub fn add(&self, source: &Source) -> Result<SceneItem> {
        let it = unsafe { (self.obs.api().scene_add)(self.ptr, source.ptr) };
        if it.is_null() {
            return Err("libobs no pudo agregar la fuente a la escena".into());
        }
        Ok(SceneItem { obs: self.obs.clone(), ptr: it })
    }

    /// "Activa" la escena para que sus fuentes se muevan aunque no este en vivo (miniaturas).
    pub fn set_showing(&mut self, on: bool) {
        if on != self.showing {
            self.showing = on;
            let a = self.obs.api();
            unsafe { if on { (a.source_inc_showing)(self.src) } else { (a.source_dec_showing)(self.src) } }
        }
    }
}

impl AsSourcePtr for Scene {
    fn source_ptr(&self) -> *mut c_void {
        self.src
    }
}

impl Drop for Scene {
    fn drop(&mut self) {
        self.set_showing(false);
        unsafe { (self.obs.api().scene_release)(self.ptr) }
    }
}

/// Un elemento dentro de una escena. libobs lo libera con la escena o con `remove`.
pub struct SceneItem {
    obs: Obs,
    ptr: *mut c_void,
}

impl SceneItem {
    pub fn remove(self) {
        unsafe { (self.obs.api().item_remove)(self.ptr) }
    }
    pub fn set_visible(&self, on: bool) {
        unsafe { (self.obs.api().item_set_visible)(self.ptr, on) }
    }
    pub fn set_locked(&self, on: bool) {
        unsafe { (self.obs.api().item_set_locked)(self.ptr, on) }
    }
    /// 0 = abajo del todo.
    pub fn set_order_position(&self, pos: i32) {
        unsafe { (self.obs.api().item_set_order_position)(self.ptr, pos) }
    }
    pub fn set_pos(&self, x: f32, y: f32) {
        unsafe { (self.obs.api().item_set_pos)(self.ptr, &Vec2 { x, y }) }
    }
    pub fn set_scale(&self, x: f32, y: f32) {
        unsafe { (self.obs.api().item_set_scale)(self.ptr, &Vec2 { x, y }) }
    }
    pub fn set_alignment(&self, a: u32) {
        unsafe { (self.obs.api().item_set_alignment)(self.ptr, a) }
    }
    /// `kind`: 0 = ninguno, 2 = escalar al interior (SCALE_INNER).
    pub fn set_bounds(&self, kind: i32, align: u32, w: f32, h: f32) {
        let a = self.obs.api();
        unsafe {
            (a.item_set_bounds_type)(self.ptr, kind);
            (a.item_set_bounds_alignment)(self.ptr, align);
            (a.item_set_bounds)(self.ptr, &Vec2 { x: w, y: h });
        }
    }
}

/// Transicion de libobs (cut, fade...): es una fuente que alimenta el canal 0.
pub struct Transition(Source);

impl Transition {
    pub fn create(obs: &Obs, id: &str, name: &str) -> Result<Transition> {
        Source::create(obs, id, name, None).map(Transition)
    }
    pub fn set_size(&self, w: u32, h: u32) {
        unsafe { (self.0.obs.api().transition_set_size)(self.0.ptr, w, h) }
    }
    /// Cambia al instante.
    pub fn set(&self, to: &dyn AsSourcePtr) {
        unsafe { (self.0.obs.api().transition_set)(self.0.ptr, to.source_ptr()) }
    }
    pub fn clear(&self) {
        unsafe { (self.0.obs.api().transition_clear)(self.0.ptr) }
    }
    /// Pasa a `to` en `ms` milisegundos. false si ya habia una transicion en curso.
    pub fn start(&self, to: &dyn AsSourcePtr, ms: u32) -> bool {
        unsafe { (self.0.obs.api().transition_start)(self.0.ptr, 0 /* automatico */, ms, to.source_ptr()) }
    }
}

impl AsSourcePtr for Transition {
    fn source_ptr(&self) -> *mut c_void {
        self.0.ptr
    }
}

/// Filtro de libobs (es una fuente con un tipo de filtro). Se agrega a una `Source` con `add_filter`.
pub struct Filter {
    src: Source,
    pub kind: String,
}

impl Filter {
    pub fn create(obs: &Obs, kind: &str, name: &str, settings: Option<&Settings>) -> Result<Filter> {
        Ok(Filter { src: Source::create(obs, kind, name, settings)?, kind: kind.into() })
    }
    pub fn set_enabled(&self, on: bool) {
        unsafe { (self.src.obs.api().source_set_enabled)(self.src.ptr, on) }
    }
    pub fn enabled(&self) -> bool {
        unsafe { (self.src.obs.api().source_enabled)(self.src.ptr) }
    }
    pub fn settings_json(&self) -> String {
        self.src.settings_json()
    }
    pub fn update_json(&self, json: &str) -> Result<()> {
        self.src.update_json(json)
    }
}
