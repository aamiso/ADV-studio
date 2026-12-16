#![cfg_attr(not(windows), allow(dead_code))] // el codigo de pantallas es solo Windows
//! Envoltorio minimo de libobs, cargado en tiempo de ejecucion (obs.dll no se enlaza al compilar).
//! Solo expone lo que ya esta probado; cada etapa agrega lo que necesite.
//! Cierre: al soltarse la ultima copia de `Obs` se llama `obs_shutdown` y despues se descarga la libreria.
//! Cada `Display` guarda una copia de `Obs`, asi que siempre se destruyen antes del cierre.

use libloading::Library;
use std::ffi::{c_char, c_void, CStr, CString};
use std::path::Path;
use std::ptr::{null, null_mut};
use std::sync::atomic::{AtomicU32, Ordering};
use std::sync::Arc;

pub type Result<T> = std::result::Result<T, String>;

#[derive(Clone, Copy, Debug)]
pub struct VideoSettings {
    pub fps: u32,
    pub width: u32,
    pub height: u32,
}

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
        let version = unsafe { CStr::from_ptr((api.version_string)()) }.to_string_lossy().into_owned();
        Ok(Obs(Arc::new(Inner { api, version, _lib: lib })))
    }

    pub fn version(&self) -> &str {
        &self.0.version
    }

    pub fn stats(&self) -> Stats {
        let a = &self.0.api;
        unsafe { Stats { fps: (a.active_fps)(), render_ms: (a.average_frame_time_ns)() as f64 / 1e6, total_frames: (a.total_frames)(), lagged_frames: (a.lagged_frames)() } }
    }
}

struct DrawCtx {
    render: unsafe extern "C" fn(),
    draws: AtomicU32,
}

unsafe extern "C" fn draw(p: *mut c_void, _cx: u32, _cy: u32) {
    let ctx = &*(p as *const DrawCtx);
    ctx.draws.fetch_add(1, Ordering::Relaxed);
    // shortcut: estira la textura principal al Display; el letterbox llega con Program/Preview reales
    (ctx.render)();
}

/// Pantalla de libobs dibujando sobre una ventana nativa que el llamador posee.
/// Debe soltarse ANTES que la ventana.
pub struct Display {
    obs: Obs,
    ptr: *mut c_void,
    ctx: Box<DrawCtx>,
}

impl Display {
    /// `handle`: HWND (Windows). En otras plataformas aun no esta implementado.
    pub fn create(obs: &Obs, handle: usize, width: u32, height: u32) -> Result<Display> {
        #[cfg(not(windows))]
        {
            let _ = (obs, handle, width, height);
            Err("las pantallas nativas solo estan implementadas en Windows".into())
        }
        #[cfg(windows)]
        {
            if handle == 0 {
                return Err("ventana nula".into());
            }
            let api = obs.0.api;
            let init = InitData { hwnd: handle as *mut c_void, cx: width, cy: height, num_backbuffers: 0, format: 5 /* BGRA */, zsformat: 0, adapter: 0 };
            let ptr = unsafe { (api.display_create)(&init as *const _ as *const c_void, 0xFF301A10) };
            if ptr.is_null() {
                return Err("obs_display_create devolvio NULL".into());
            }
            let ctx = Box::new(DrawCtx { render: api.render_main_texture, draws: AtomicU32::new(0) });
            unsafe { (api.display_add_draw)(ptr, draw, &*ctx as *const DrawCtx as *mut c_void) };
            Ok(Display { obs: obs.clone(), ptr, ctx })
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
    fn carpeta_inexistente_da_error_claro() {
        let e = Obs::start(Path::new("no-existe"), &VideoSettings { fps: 30, width: 1280, height: 720 }).err().unwrap();
        assert!(e.starts_with("no se pudo cargar"), "{e}");
    }
}
