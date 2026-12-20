#![cfg_attr(not(windows), allow(dead_code))] // el codigo de pantallas es solo Windows
//! Envoltorio minimo de libobs, cargado en tiempo de ejecucion (obs.dll no se enlaza al compilar).
//! Solo expone lo que ya esta probado; cada etapa agrega lo que necesite.
//! Cierre: al soltarse la ultima copia de `Obs` se llama `obs_shutdown` y despues se descarga la libreria.
//! Cada `Display` guarda una copia de `Obs`, asi que siempre se destruyen antes del cierre.

use libloading::Library;
use std::ffi::{c_char, c_void, CStr, CString};
use std::path::Path;
use std::ptr::{null, null_mut};
use std::sync::atomic::{AtomicPtr, AtomicU32, Ordering};
use std::sync::Arc;

pub type Result<T> = std::result::Result<T, String>;

#[derive(Clone, Copy, Debug)]
pub struct VideoSettings {
    pub fps: u32,
    pub width: u32,
    pub height: u32,
}

#[repr(C)]
struct AudioInfo {
    samples_per_sec: u32,
    speakers: i32,
}

#[repr(C)]
#[derive(Clone, Copy)]
pub(crate) struct Vec2 {
    pub x: f32,
    pub y: f32,
}

mod audio;
mod outputs;
pub use outputs::*;
mod objects;
pub use audio::*;
pub use objects::*;

#[repr(C)]
struct VideoInfo {
    graphics_module: *const c_char,
    fps_num: u32,
    fps_den: u32,
    base_w: u32,
    base_h: u32,
    out_w: u32,
    out_h: u32,
    output_format: i32,
    adapter: u32,
    gpu_conversion: bool,
    colorspace: i32,
    range: i32,
    scale_type: i32,
}

#[cfg(windows)]
#[repr(C)]
struct InitData {
    hwnd: *mut c_void,
    cx: u32,
    cy: u32,
    num_backbuffers: u32,
    format: i32,
    zsformat: i32,
    adapter: u32,
}

type DrawFn = unsafe extern "C" fn(*mut c_void, u32, u32);

/// Funciones de obs.dll resueltas una sola vez. Validas mientras `Inner._lib` viva.
#[derive(Clone, Copy)]
struct Api {
    startup: unsafe extern "C" fn(*const c_char, *const c_char, *mut c_void) -> bool,
    add_data_path: unsafe extern "C" fn(*const c_char),
    reset_video: unsafe extern "C" fn(*mut VideoInfo) -> i32,
    version_string: unsafe extern "C" fn() -> *const c_char,
    display_create: unsafe extern "C" fn(*const c_void, u32) -> *mut c_void,
    display_destroy: unsafe extern "C" fn(*mut c_void),
    display_resize: unsafe extern "C" fn(*mut c_void, u32, u32),
    display_add_draw: unsafe extern "C" fn(*mut c_void, DrawFn, *mut c_void),
    render_main_texture: unsafe extern "C" fn(),
    display_size: unsafe extern "C" fn(*mut c_void, *mut u32, *mut u32),
    shutdown: unsafe extern "C" fn(),
    reset_audio: unsafe extern "C" fn(*const AudioInfo) -> bool,
    open_module: unsafe extern "C" fn(*mut *mut c_void, *const c_char, *const c_char) -> i32,
    init_module: unsafe extern "C" fn(*mut c_void) -> bool,
    post_load_modules: unsafe extern "C" fn(),
    enter_graphics: unsafe extern "C" fn(),
    leave_graphics: unsafe extern "C" fn(),
    gs_projection_push: unsafe extern "C" fn(),
    gs_projection_pop: unsafe extern "C" fn(),
    gs_set_viewport: unsafe extern "C" fn(i32, i32, i32, i32),
    gs_ortho: unsafe extern "C" fn(f32, f32, f32, f32, f32, f32),
    source_video_render: unsafe extern "C" fn(*mut c_void),
    set_output_source: unsafe extern "C" fn(u32, *mut c_void),
    enum_input_types2: unsafe extern "C" fn(usize, *mut *const c_char, *mut *const c_char) -> bool,
    enum_transition_types: unsafe extern "C" fn(usize, *mut *const c_char) -> bool,
    source_output_flags: unsafe extern "C" fn(*const c_char) -> u32,
    source_display_name: unsafe extern "C" fn(*const c_char) -> *const c_char,
    // objetos (ver objects.rs)
    data_create: unsafe extern "C" fn() -> *mut c_void,
    data_release: unsafe extern "C" fn(*mut c_void),
    data_set_int: unsafe extern "C" fn(*mut c_void, *const c_char, i64),
    data_set_string: unsafe extern "C" fn(*mut c_void, *const c_char, *const c_char),
    data_set_bool: unsafe extern "C" fn(*mut c_void, *const c_char, bool),
    data_set_double: unsafe extern "C" fn(*mut c_void, *const c_char, f64),
    data_get_json: unsafe extern "C" fn(*mut c_void) -> *const c_char,
    data_create_from_json: unsafe extern "C" fn(*const c_char) -> *mut c_void,
    source_create: unsafe extern "C" fn(*const c_char, *const c_char, *mut c_void, *mut c_void) -> *mut c_void,
    source_release: unsafe extern "C" fn(*mut c_void),
    source_get_width: unsafe extern "C" fn(*mut c_void) -> u32,
    source_get_height: unsafe extern "C" fn(*mut c_void) -> u32,
    source_get_settings: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    source_inc_showing: unsafe extern "C" fn(*mut c_void),
    source_dec_showing: unsafe extern "C" fn(*mut c_void),
    scene_create_private: unsafe extern "C" fn(*const c_char) -> *mut c_void,
    scene_release: unsafe extern "C" fn(*mut c_void),
    scene_get_source: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    scene_add: unsafe extern "C" fn(*mut c_void, *mut c_void) -> *mut c_void,
    item_remove: unsafe extern "C" fn(*mut c_void),
    item_set_visible: unsafe extern "C" fn(*mut c_void, bool),
    item_set_locked: unsafe extern "C" fn(*mut c_void, bool),
    item_set_order_position: unsafe extern "C" fn(*mut c_void, i32),
    item_set_pos: unsafe extern "C" fn(*mut c_void, *const Vec2),
    item_set_scale: unsafe extern "C" fn(*mut c_void, *const Vec2),
    item_set_alignment: unsafe extern "C" fn(*mut c_void, u32),
    item_set_bounds_type: unsafe extern "C" fn(*mut c_void, i32),
    item_set_bounds_alignment: unsafe extern "C" fn(*mut c_void, u32),
    item_set_bounds: unsafe extern "C" fn(*mut c_void, *const Vec2),
    transition_set: unsafe extern "C" fn(*mut c_void, *mut c_void),
    transition_start: unsafe extern "C" fn(*mut c_void, i32, u32, *mut c_void) -> bool,
    transition_set_size: unsafe extern "C" fn(*mut c_void, u32, u32),
    transition_clear: unsafe extern "C" fn(*mut c_void),
    // audio (ver audio.rs y objects.rs)
    source_set_volume: unsafe extern "C" fn(*mut c_void, f32),
    source_get_volume: unsafe extern "C" fn(*mut c_void) -> f32,
    source_set_muted: unsafe extern "C" fn(*mut c_void, bool),
    source_muted: unsafe extern "C" fn(*mut c_void) -> bool,
    source_get_flags: unsafe extern "C" fn(*mut c_void) -> u32,
    source_set_flags: unsafe extern "C" fn(*mut c_void, u32),
    source_get_mixers: unsafe extern "C" fn(*mut c_void) -> u32,
    source_set_mixers: unsafe extern "C" fn(*mut c_void, u32),
    source_set_monitoring: unsafe extern "C" fn(*mut c_void, bool),
    source_get_monitoring: unsafe extern "C" fn(*mut c_void) -> bool,
    source_speaker_layout: unsafe extern "C" fn(*mut c_void) -> i32,
    source_add_audio_cb: unsafe extern "C" fn(*mut c_void, AudioCaptureFn, *mut c_void),
    source_remove_audio_cb: unsafe extern "C" fn(*mut c_void, AudioCaptureFn, *mut c_void),
    add_raw_audio_cb: unsafe extern "C" fn(usize, *const c_void, RawAudioFn, *mut c_void),
    remove_raw_audio_cb: unsafe extern "C" fn(usize, RawAudioFn, *mut c_void),
    source_enum_filters: unsafe extern "C" fn(*mut c_void, unsafe extern "C" fn(*mut c_void, *mut c_void, *mut c_void), *mut c_void),
    source_get_name: unsafe extern "C" fn(*mut c_void) -> *const c_char,
    source_update: unsafe extern "C" fn(*mut c_void, *mut c_void),
    source_properties: unsafe extern "C" fn(*mut c_void) -> *mut c_void,
    properties_destroy: unsafe extern "C" fn(*mut c_void),
    properties_get: unsafe extern "C" fn(*mut c_void, *const c_char) -> *mut c_void,
    list_count: unsafe extern "C" fn(*mut c_void) -> usize,
    list_name: unsafe extern "C" fn(*mut c_void, usize) -> *const c_char,
    list_string: unsafe extern "C" fn(*mut c_void, usize) -> *const c_char,
    list_disabled: unsafe extern "C" fn(*mut c_void, usize) -> bool,
    filter_add: unsafe extern "C" fn(*mut c_void, *mut c_void),
    filter_remove: unsafe extern "C" fn(*mut c_void, *mut c_void),
    filter_set_order: unsafe extern "C" fn(*mut c_void, *mut c_void, i32),
    source_set_enabled: unsafe extern "C" fn(*mut c_void, bool),
    source_enabled: unsafe extern "C" fn(*mut c_void) -> bool,
    enum_filter_types: unsafe extern "C" fn(usize, *mut *const c_char) -> bool,
    set_monitoring_device: unsafe extern "C" fn(*const c_char, *const c_char) -> bool,
    // salidas (ver outputs.rs)
    get_video: unsafe extern "C" fn() -> *mut c_void,
    get_audio: unsafe extern "C" fn() -> *mut c_void,
    video_encoder_create: unsafe extern "C" fn(*const c_char, *const c_char, *mut c_void, *mut c_void) -> *mut c_void,
    audio_encoder_create: unsafe extern "C" fn(*const c_char, *const c_char, *mut c_void, usize, *mut c_void) -> *mut c_void,
    encoder_release: unsafe extern "C" fn(*mut c_void),
    encoder_set_video: unsafe extern "C" fn(*mut c_void, *mut c_void),
    encoder_set_audio: unsafe extern "C" fn(*mut c_void, *mut c_void),
    service_create: unsafe extern "C" fn(*const c_char, *const c_char, *mut c_void, *mut c_void) -> *mut c_void,
    service_release: unsafe extern "C" fn(*mut c_void),
    output_create: unsafe extern "C" fn(*const c_char, *const c_char, *mut c_void, *mut c_void) -> *mut c_void,
    output_release: unsafe extern "C" fn(*mut c_void),
    output_start: unsafe extern "C" fn(*mut c_void) -> bool,
    output_stop: unsafe extern "C" fn(*mut c_void),
    output_force_stop: unsafe extern "C" fn(*mut c_void),
    output_active: unsafe extern "C" fn(*mut c_void) -> bool,
    output_set_video_encoder: unsafe extern "C" fn(*mut c_void, *mut c_void),
    output_set_audio_encoder: unsafe extern "C" fn(*mut c_void, *mut c_void, usize),
    output_set_service: unsafe extern "C" fn(*mut c_void, *mut c_void),
    output_last_error: unsafe extern "C" fn(*mut c_void) -> *const c_char,
    output_frames_dropped: unsafe extern "C" fn(*mut c_void) -> i32,
    output_total_bytes: unsafe extern "C" fn(*mut c_void) -> u64,
    output_congestion: unsafe extern "C" fn(*mut c_void) -> f64,
    output_set_reconnect: unsafe extern "C" fn(*mut c_void, i32, i32),
    output_reconnecting: unsafe extern "C" fn(*mut c_void) -> bool,
    enum_output_types: unsafe extern "C" fn(usize, *mut *const c_char) -> bool,
    enum_encoder_types: unsafe extern "C" fn(usize, *mut *const c_char) -> bool,
    active_fps: unsafe extern "C" fn() -> f64,
    average_frame_time_ns: unsafe extern "C" fn() -> u64,
    total_frames: unsafe extern "C" fn() -> u32,
    lagged_frames: unsafe extern "C" fn() -> u32,
}

struct Inner {
    api: Api,
    version: String,
    _lib: Library, // debe soltarse al final: las funciones de `api` viven en ella
}

impl Drop for Inner {
    fn drop(&mut self) {
        unsafe { (self.api.shutdown)() } // despues se suelta `_lib`
    }
}

/// Contadores del motor de video de libobs.
#[derive(Clone, Copy, Debug)]
pub struct Stats {
    pub fps: f64,
    pub render_ms: f64,
    pub total_frames: u32,
    pub lagged_frames: u32,
}

/// libobs iniciado. Clonar es barato; la libreria se descarga cuando se sueltan todas las copias.
#[derive(Clone)]
pub struct Obs(Arc<Inner>);

impl Obs {
    /// Carga obs.dll de `dir` (carpeta con obs.dll, libobs-d3d11.dll y data/), inicia libobs y el video.
    pub fn start(dir: &Path, video: &VideoSettings) -> Result<Obs> {
        #[cfg(windows)]
        let (lib_name, gfx) = ("obs.dll", "libobs-d3d11");
        #[cfg(not(windows))]
        let (lib_name, gfx) = ("libobs.so.0", "libobs-opengl");

        #[cfg(windows)]
        unsafe {
            use std::os::windows::ffi::OsStrExt;
            let w: Vec<u16> = dir.as_os_str().encode_wide().chain([0]).collect();
            // libobs carga libobs-d3d11.dll y los plugins por nombre: la carpeta debe estar en la busqueda
            windows_sys::Win32::System::LibraryLoader::SetDllDirectoryW(w.as_ptr());
        }
        let lib = unsafe { Library::new(dir.join(lib_name)) }.map_err(|e| format!("no se pudo cargar {lib_name}: {e}"))?;
        macro_rules! sym {
            ($n:literal) => {
                *unsafe { lib.get(concat!($n, "\0").as_bytes()) }.map_err(|e| format!("falta {} en libobs: {e}", $n))?
            };
        }
        let api = Api {
            startup: sym!("obs_startup"),
            add_data_path: sym!("obs_add_data_path"),
            reset_video: sym!("obs_reset_video"),
            version_string: sym!("obs_get_version_string"),
            display_create: sym!("obs_display_create"),
            display_destroy: sym!("obs_display_destroy"),
            display_resize: sym!("obs_display_resize"),
            display_add_draw: sym!("obs_display_add_draw_callback"),
            render_main_texture: sym!("obs_render_main_texture"),
            display_size: sym!("obs_display_size"),
            shutdown: sym!("obs_shutdown"),
            reset_audio: sym!("obs_reset_audio"),
            open_module: sym!("obs_open_module"),
            init_module: sym!("obs_init_module"),
            post_load_modules: sym!("obs_post_load_modules"),
            enter_graphics: sym!("obs_enter_graphics"),
            leave_graphics: sym!("obs_leave_graphics"),
            gs_projection_push: sym!("gs_projection_push"),
            gs_projection_pop: sym!("gs_projection_pop"),
            gs_set_viewport: sym!("gs_set_viewport"),
            gs_ortho: sym!("gs_ortho"),
            source_video_render: sym!("obs_source_video_render"),
            set_output_source: sym!("obs_set_output_source"),
            enum_input_types2: sym!("obs_enum_input_types2"),
            enum_transition_types: sym!("obs_enum_transition_types"),
            source_output_flags: sym!("obs_get_source_output_flags"),
            source_display_name: sym!("obs_source_get_display_name"),
            data_create: sym!("obs_data_create"),
            data_release: sym!("obs_data_release"),
            data_set_int: sym!("obs_data_set_int"),
            data_set_string: sym!("obs_data_set_string"),
            data_set_bool: sym!("obs_data_set_bool"),
            data_set_double: sym!("obs_data_set_double"),
            data_get_json: sym!("obs_data_get_json"),
            data_create_from_json: sym!("obs_data_create_from_json"),
            source_create: sym!("obs_source_create"),
            source_release: sym!("obs_source_release"),
            source_get_width: sym!("obs_source_get_width"),
            source_get_height: sym!("obs_source_get_height"),
            source_get_settings: sym!("obs_source_get_settings"),
            source_inc_showing: sym!("obs_source_inc_showing"),
            source_dec_showing: sym!("obs_source_dec_showing"),
            scene_create_private: sym!("obs_scene_create_private"),
            scene_release: sym!("obs_scene_release"),
            scene_get_source: sym!("obs_scene_get_source"),
            scene_add: sym!("obs_scene_add"),
            item_remove: sym!("obs_sceneitem_remove"),
            item_set_visible: sym!("obs_sceneitem_set_visible"),
            item_set_locked: sym!("obs_sceneitem_set_locked"),
            item_set_order_position: sym!("obs_sceneitem_set_order_position"),
            item_set_pos: sym!("obs_sceneitem_set_pos"),
            item_set_scale: sym!("obs_sceneitem_set_scale"),
            item_set_alignment: sym!("obs_sceneitem_set_alignment"),
            item_set_bounds_type: sym!("obs_sceneitem_set_bounds_type"),
            item_set_bounds_alignment: sym!("obs_sceneitem_set_bounds_alignment"),
            item_set_bounds: sym!("obs_sceneitem_set_bounds"),
            transition_set: sym!("obs_transition_set"),
            transition_start: sym!("obs_transition_start"),
            transition_set_size: sym!("obs_transition_set_size"),
            transition_clear: sym!("obs_transition_clear"),
            source_set_volume: sym!("obs_source_set_volume"),
            source_get_volume: sym!("obs_source_get_volume"),
            source_set_muted: sym!("obs_source_set_muted"),
            source_muted: sym!("obs_source_muted"),
            source_get_flags: sym!("obs_source_get_flags"),
            source_set_flags: sym!("obs_source_set_flags"),
            source_get_mixers: sym!("obs_source_get_audio_mixers"),
            source_set_mixers: sym!("obs_source_set_audio_mixers"),
            source_set_monitoring: sym!("obs_source_set_monitoring_enabled"),
            source_get_monitoring: sym!("obs_source_get_monitoring_enabled"),
            source_speaker_layout: sym!("obs_source_get_speaker_layout"),
            source_add_audio_cb: sym!("obs_source_add_audio_capture_callback"),
            source_remove_audio_cb: sym!("obs_source_remove_audio_capture_callback"),
            add_raw_audio_cb: sym!("obs_add_raw_audio_callback"),
            remove_raw_audio_cb: sym!("obs_remove_raw_audio_callback"),
            source_enum_filters: sym!("obs_source_enum_filters"),
            source_get_name: sym!("obs_source_get_name"),
            source_update: sym!("obs_source_update"),
            source_properties: sym!("obs_source_properties"),
            properties_destroy: sym!("obs_properties_destroy"),
            properties_get: sym!("obs_properties_get"),
            list_count: sym!("obs_property_list_item_count"),
            list_name: sym!("obs_property_list_item_name"),
            list_string: sym!("obs_property_list_item_string"),
            list_disabled: sym!("obs_property_list_item_disabled"),
            filter_add: sym!("obs_source_filter_add"),
            filter_remove: sym!("obs_source_filter_remove"),
            filter_set_order: sym!("obs_source_filter_set_order"),
            source_set_enabled: sym!("obs_source_set_enabled"),
            source_enabled: sym!("obs_source_enabled"),
            enum_filter_types: sym!("obs_enum_filter_types"),
            set_monitoring_device: sym!("obs_set_audio_monitoring_device"),
            get_video: sym!("obs_get_video"),
            get_audio: sym!("obs_get_audio"),
            video_encoder_create: sym!("obs_video_encoder_create"),
            audio_encoder_create: sym!("obs_audio_encoder_create"),
            encoder_release: sym!("obs_encoder_release"),
            encoder_set_video: sym!("obs_encoder_set_video"),
            encoder_set_audio: sym!("obs_encoder_set_audio"),
            service_create: sym!("obs_service_create"),
            service_release: sym!("obs_service_release"),
            output_create: sym!("obs_output_create"),
            output_release: sym!("obs_output_release"),
            output_start: sym!("obs_output_start"),
            output_stop: sym!("obs_output_stop"),
            output_force_stop: sym!("obs_output_force_stop"),
            output_active: sym!("obs_output_active"),
            output_set_video_encoder: sym!("obs_output_set_video_encoder"),
            output_set_audio_encoder: sym!("obs_output_set_audio_encoder"),
            output_set_service: sym!("obs_output_set_service"),
            output_last_error: sym!("obs_output_get_last_error"),
            output_frames_dropped: sym!("obs_output_get_frames_dropped"),
            output_total_bytes: sym!("obs_output_get_total_bytes"),
            output_congestion: sym!("obs_output_get_congestion"),
            output_set_reconnect: sym!("obs_output_set_reconnect_settings"),
            output_reconnecting: sym!("obs_output_reconnecting"),
            enum_output_types: sym!("obs_enum_output_types"),
            enum_encoder_types: sym!("obs_enum_encoder_types"),
            active_fps: sym!("obs_get_active_fps"),
            average_frame_time_ns: sym!("obs_get_average_frame_time_ns"),
            total_frames: sym!("obs_get_total_frames"),
            lagged_frames: sym!("obs_get_lagged_frames"),
        };
        let cstr = |s: &str| CString::new(s).map_err(|e| e.to_string());
        unsafe {
            if !(api.startup)(cstr("en-US")?.as_ptr(), null(), null_mut()) {
                return Err("obs_startup devolvio false".into());
            }
            let base = dir.join("data").to_string_lossy().replace('\\', "/");
            for sub in ["", "libobs/"] {
                (api.add_data_path)(cstr(&format!("{base}/{sub}"))?.as_ptr());
            }
            let gfx = cstr(gfx)?;
            let mut vi = VideoInfo {
                graphics_module: gfx.as_ptr(),
                fps_num: video.fps,
                fps_den: 1,
                base_w: video.width,
                base_h: video.height,
                out_w: video.width,
                out_h: video.height,
                output_format: 2, // NV12
                adapter: 0,
                gpu_conversion: true,
                colorspace: 2, // Rec. 709
                range: 1,      // parcial
                scale_type: 2, // bicubico
            };
            let r = (api.reset_video)(&mut vi);
            if r != 0 {
                return Err(format!("obs_reset_video fallo ({r})"));
            }
        }
        let ai = AudioInfo { samples_per_sec: 44100, speakers: 2 /* estereo, como la version Python */ };
        if !unsafe { (api.reset_audio)(&ai) } {
            return Err("obs_reset_audio fallo".into());
        }
        let version = unsafe { CStr::from_ptr((api.version_string)()) }.to_string_lossy().into_owned();
        Ok(Obs(Arc::new(Inner { api, version, _lib: lib })))
    }

    pub(crate) fn api(&self) -> &Api {
        &self.0.api
    }

    /// Carga los plugins de `dir/core/<nombre>/<nombre>.dll` (disposicion de la rueda pylibobs), uno por uno
    /// como hace la version Python. Devuelve (nombre, motivo) de los que no cargaron.
    pub fn load_modules(&self, dir: &Path) -> Vec<(String, String)> {
        let a = &self.0.api;
        let mut failed = vec![];
        let mut names: Vec<String> = std::fs::read_dir(dir.join("core")).map(|d| d.flatten().filter(|e| e.path().is_dir()).map(|e| e.file_name().to_string_lossy().into_owned()).collect()).unwrap_or_default();
        names.sort();
        for n in names {
            let base = dir.join("core").join(&n);
            #[cfg(windows)]
            let bin = base.join(format!("{n}.dll"));
            #[cfg(not(windows))]
            let bin = base.join(format!("{n}.so"));
            if !bin.exists() {
                continue;
            }
            let (Ok(b), Ok(d)) = (CString::new(bin.to_string_lossy().replace('\\', "/")), CString::new(base.join("data").to_string_lossy().replace('\\', "/"))) else { continue };
            let mut module: *mut c_void = null_mut();
            let rc = unsafe { (a.open_module)(&mut module, b.as_ptr(), d.as_ptr()) };
            if rc != 0 {
                failed.push((n, format!("error {rc}")));
            } else if !unsafe { (a.init_module)(module) } {
                failed.push((n, "obs_module_load devolvio false".into()));
            }
        }
        unsafe { (a.post_load_modules)() };
        failed
    }

    /// Tipos de fuente (id) y de transicion que libobs tiene registrados.
    pub fn input_types(&self) -> Vec<String> {
        let a = &self.0.api;
        let (mut out, mut i) = (vec![], 0);
        loop {
            let (mut id, mut un): (*const c_char, *const c_char) = (null(), null());
            if !unsafe { (a.enum_input_types2)(i, &mut id, &mut un) } {
                return out;
            }
            for p in [id, un] {
                if !p.is_null() {
                    let s = unsafe { CStr::from_ptr(p) }.to_string_lossy().into_owned();
                    if !out.contains(&s) {
                        out.push(s);
                    }
                }
            }
            i += 1;
        }
    }

    /// Dispositivo de monitoreo (lo que se escucha por los audifonos). false si libobs no lo acepta.
    pub fn set_monitoring_device(&self, name: &str, id: &str) -> bool {
        let (Ok(n), Ok(i)) = (CString::new(name), CString::new(id)) else { return false };
        unsafe { (self.0.api.set_monitoring_device)(n.as_ptr(), i.as_ptr()) }
    }

    /// Ids de los filtros que libobs tiene registrados.
    pub fn filter_types(&self) -> Vec<String> {
        let (mut out, mut i) = (vec![], 0);
        loop {
            let mut id: *const c_char = null();
            if !unsafe { (self.0.api.enum_filter_types)(i, &mut id) } {
                return out;
            }
            if !id.is_null() {
                out.push(unsafe { CStr::from_ptr(id) }.to_string_lossy().into_owned());
            }
            i += 1;
        }
    }

    /// Ids de salidas (grabacion, transmision...) y de encoders que libobs tiene registrados.
    pub fn output_types(&self) -> Vec<String> {
        self.enum_ids(self.0.api.enum_output_types)
    }
    pub fn encoder_types(&self) -> Vec<String> {
        self.enum_ids(self.0.api.enum_encoder_types)
    }
    fn enum_ids(&self, f: unsafe extern "C" fn(usize, *mut *const c_char) -> bool) -> Vec<String> {
        let (mut out, mut i) = (vec![], 0);
        loop {
            let mut id: *const c_char = null();
            if !unsafe { f(i, &mut id) } {
                return out;
            }
            if !id.is_null() {
                out.push(unsafe { CStr::from_ptr(id) }.to_string_lossy().into_owned());
            }
            i += 1;
        }
    }

    pub fn transition_types(&self) -> Vec<String> {
        let a = &self.0.api;
        let (mut out, mut i) = (vec![], 0);
        loop {
            let mut id: *const c_char = null();
            if !unsafe { (a.enum_transition_types)(i, &mut id) } {
                return out;
            }
            out.push(unsafe { CStr::from_ptr(id) }.to_string_lossy().into_owned());
            i += 1;
        }
    }

    /// Banderas de salida de un tipo de fuente (1 = video, 2 = audio).
    pub fn source_flags(&self, id: &str) -> u32 {
        CString::new(id).map(|c| unsafe { (self.0.api.source_output_flags)(c.as_ptr()) }).unwrap_or(0)
    }

    /// Nombre legible de un tipo de fuente (el que muestra libobs), si lo tiene.
    pub fn display_name(&self, id: &str) -> Option<String> {
        let c = CString::new(id).ok()?;
        let p = unsafe { (self.0.api.source_display_name)(c.as_ptr()) };
        (!p.is_null()).then(|| unsafe { CStr::from_ptr(p) }.to_string_lossy().into_owned())
    }

    /// Canal de salida de libobs (0 = programa, 1..=64 audio, 40..47 capas). `None` lo vacia.
    pub fn set_output_source(&self, channel: u32, source: Option<&dyn AsSourcePtr>) {
        unsafe { (self.0.api.set_output_source)(channel, source.map_or(null_mut(), |s| s.source_ptr())) }
    }

    pub fn version(&self) -> &str {
        &self.0.version
    }

    pub fn stats(&self) -> Stats {
        let a = &self.0.api;
        unsafe { Stats { fps: (a.active_fps)(), render_ms: (a.average_frame_time_ns)() as f64 / 1e6, total_frames: (a.total_frames)(), lagged_frames: (a.lagged_frames)() } }
    }
}

/// Que dibuja una pantalla: el lienzo principal (En vivo) o una fuente concreta (Vista previa).
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum DisplayMode {
    Main,
    Source,
}

/// (x, y, ancho, alto) que encaja el lienzo en la ventana sin deformarlo; None si algo mide 0.
/// Igual que `_letterbox_viewport` de pylibobs.
pub fn letterbox(canvas: (u32, u32), widget: (u32, u32)) -> Option<(i32, i32, i32, i32)> {
    let ((cw, ch), (ww, wh)) = (canvas, widget);
    if cw == 0 || ch == 0 || ww == 0 || wh == 0 {
        return None;
    }
    if ww as u64 * ch as u64 > cw as u64 * wh as u64 {
        let w = (cw as f64 * wh as f64 / ch as f64) as i32; // ventana mas ancha: barras a los lados
        Some(((ww as i32 - w) / 2, 0, w, wh as i32))
    } else {
        let h = (ch as f64 * ww as f64 / cw as f64) as i32;
        Some((0, (wh as i32 - h) / 2, ww as i32, h))
    }
}

struct DrawCtx {
    api: Api,
    mode: DisplayMode,
    canvas: (u32, u32),
    source: AtomicPtr<c_void>, // solo modo Source; null = no dibuja nada
    draws: AtomicU32,
}

unsafe extern "C" fn draw(p: *mut c_void, cx: u32, cy: u32) {
    let ctx = &*(p as *const DrawCtx);
    ctx.draws.fetch_add(1, Ordering::Relaxed);
    let src = ctx.source.load(Ordering::Acquire);
    if ctx.mode == DisplayMode::Source && src.is_null() {
        return;
    }
    let Some((x, y, w, h)) = letterbox(ctx.canvas, (cx, cy)) else { return };
    let a = &ctx.api;
    (a.gs_projection_push)();
    (a.gs_set_viewport)(x, y, w, h);
    (a.gs_ortho)(0.0, ctx.canvas.0 as f32, 0.0, ctx.canvas.1 as f32, -100.0, 100.0);
    if ctx.mode == DisplayMode::Main {
        (a.render_main_texture)();
    } else {
        (a.source_video_render)(src);
    }
    (a.gs_projection_pop)();
}

/// Pantalla de libobs dibujando sobre una ventana nativa que el llamador posee.
/// Debe soltarse ANTES que la ventana.
pub struct Display {
    obs: Obs,
    ptr: *mut c_void,
    ctx: Box<DrawCtx>,
}

impl Display {
    /// `handle`: HWND (Windows). `canvas`: tamano del video de libobs (para el letterbox).
    pub fn create(obs: &Obs, handle: usize, width: u32, height: u32, canvas: (u32, u32), mode: DisplayMode) -> Result<Display> {
        #[cfg(not(windows))]
        {
            let _ = (obs, handle, width, height, canvas, mode);
            Err("las pantallas nativas solo estan implementadas en Windows".into())
        }
        #[cfg(windows)]
        {
            if handle == 0 {
                return Err("ventana nula".into());
            }
            let api = obs.0.api;
            let init = InitData { hwnd: handle as *mut c_void, cx: width, cy: height, num_backbuffers: 1, format: 5 /* BGRA */, zsformat: 0, adapter: 0 };
            let ptr = unsafe { (api.display_create)(&init as *const _ as *const c_void, 0xFF301A10) };
            if ptr.is_null() {
                return Err("obs_display_create devolvio NULL".into());
            }
            let ctx = Box::new(DrawCtx { api, mode, canvas, source: AtomicPtr::new(null_mut()), draws: AtomicU32::new(0) });
            unsafe { (api.display_add_draw)(ptr, draw, &*ctx as *const DrawCtx as *mut c_void) };
            Ok(Display { obs: obs.clone(), ptr, ctx })
        }
    }

    /// Fuente que dibuja una pantalla en modo `Source` (None = nada). Al volver, ningun dibujo en curso la usa:
    /// asi se puede soltar la fuente sin riesgo.
    pub fn set_source(&self, source: Option<&dyn AsSourcePtr>) {
        let a = &self.obs.0.api;
        unsafe {
            (a.enter_graphics)();
            self.ctx.source.store(source.map_or(null_mut(), |s| s.source_ptr()), Ordering::Release);
            (a.leave_graphics)();
        }
    }

    pub fn resize(&self, width: u32, height: u32) {
        unsafe { (self.obs.0.api.display_resize)(self.ptr, width, height) }
    }

    /// Tamano real (px) que libobs tiene para esta pantalla.
    pub fn size(&self) -> (u32, u32) {
        let (mut w, mut h) = (0u32, 0u32);
        unsafe { (self.obs.0.api.display_size)(self.ptr, &mut w, &mut h) };
        (w, h)
    }

    /// Cuantas veces libobs dibujo esta pantalla (para comprobar que esta viva).
    pub fn draws(&self) -> u32 {
        self.ctx.draws.load(Ordering::Relaxed)
    }
}

impl Drop for Display {
    fn drop(&mut self) {
        unsafe { (self.obs.0.api.display_destroy)(self.ptr) } // `ctx` se libera despues, ya sin callbacks
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn letterbox_igual_que_pylibobs() {
        assert_eq!(letterbox((1280, 720), (1280, 720)), Some((0, 0, 1280, 720)));
        assert_eq!(letterbox((1280, 720), (1000, 1000)), Some((0, 219, 1000, 562))); // ventana alta: barras arriba y abajo
        assert_eq!(letterbox((1280, 720), (2000, 720)), Some((360, 0, 1280, 720))); // ventana ancha: barras a los lados
        assert_eq!(letterbox((1280, 720), (0, 50)), None);
    }

    #[test]
    fn carpeta_inexistente_da_error_claro() {
        let e = Obs::start(Path::new("no-existe"), &VideoSettings { fps: 30, width: 1280, height: 720 }).err().unwrap();
        assert!(e.starts_with("no se pudo cargar"), "{e}");
    }
}
