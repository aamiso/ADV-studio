//! Capa minima sobre obs.dll (cargada en tiempo de ejecucion). Solo lo que la prueba necesita.
use libloading::Library;
use std::ffi::{c_char, c_void, CString};
use std::ptr::null_mut;
use std::sync::atomic::{AtomicU32, Ordering};
use windows_sys::Win32::Foundation::HWND;
use windows_sys::Win32::System::LibraryLoader::SetDllDirectoryW;
use windows_sys::Win32::UI::WindowsAndMessaging::*;

#[repr(C)]
struct VideoInfo {
    graphics_module: *const c_char,
    fps_num: u32, fps_den: u32,
    base_w: u32, base_h: u32, out_w: u32, out_h: u32,
    output_format: i32, adapter: u32, gpu_conversion: bool,
    colorspace: i32, range: i32, scale_type: i32,
}
#[repr(C)]
struct InitData { hwnd: *mut c_void, cx: u32, cy: u32, num_backbuffers: u32, format: i32, zsformat: i32, adapter: u32 }

static DRAWS: [AtomicU32; 2] = [AtomicU32::new(0), AtomicU32::new(0)];
type Draw = unsafe extern "C" fn(*mut c_void, u32, u32);
unsafe extern "C" fn draw(p: *mut c_void, _cx: u32, _cy: u32) {
    DRAWS[p as usize].fetch_add(1, Ordering::Relaxed);
    // shortcut: estira la textura principal al Display; el letterbox llega en la etapa real
    let lib = LIB.as_ref().unwrap();
    (lib.get::<unsafe extern "C" fn()>(b"obs_render_main_texture\0").unwrap())();
}
static mut LIB: Option<Library> = None;

pub struct Obs { children: [HWND; 2], displays: [*mut c_void; 2], pub version: String, pub resized: bool }

fn wide(s: &str) -> Vec<u16> { s.encode_utf16().chain([0]).collect() }

impl Obs {
    pub fn start(dir: &str, parent: isize, rects: &[[i32; 4]; 2]) -> Result<Obs, String> {
        unsafe {
            SetDllDirectoryW(wide(dir).as_ptr());
            LIB = Some(Library::new(format!("{dir}\\obs.dll")).map_err(|e| format!("no cargo obs.dll: {e}"))?);
            let l = LIB.as_ref().unwrap();
            macro_rules! f { ($n:literal, $t:ty) => { *l.get::<$t>(concat!($n, "\0").as_bytes()).map_err(|e| format!("{}: {e}", $n))? } }
            let startup = f!("obs_startup", unsafe extern "C" fn(*const c_char, *const c_char, *mut c_void) -> bool);
            let add_data = f!("obs_add_data_path", unsafe extern "C" fn(*const c_char));
            let reset = f!("obs_reset_video", unsafe extern "C" fn(*mut VideoInfo) -> i32);
            let ver = f!("obs_get_version_string", unsafe extern "C" fn() -> *const c_char);
            let d_create = f!("obs_data_create", unsafe extern "C" fn() -> *mut c_void);
            let d_int = f!("obs_data_set_int", unsafe extern "C" fn(*mut c_void, *const c_char, i64));
            let s_create = f!("obs_source_create", unsafe extern "C" fn(*const c_char, *const c_char, *mut c_void, *mut c_void) -> *mut c_void);
            let sc_create = f!("obs_scene_create", unsafe extern "C" fn(*const c_char) -> *mut c_void);
            let sc_src = f!("obs_scene_get_source", unsafe extern "C" fn(*mut c_void) -> *mut c_void);
            let sc_add = f!("obs_scene_add", unsafe extern "C" fn(*mut c_void, *mut c_void) -> *mut c_void);
            let set_out = f!("obs_set_output_source", unsafe extern "C" fn(u32, *mut c_void));
            let m_open = f!("obs_open_module", unsafe extern "C" fn(*mut *mut c_void, *const c_char, *const c_char) -> i32);
            let m_init = f!("obs_init_module", unsafe extern "C" fn(*mut c_void) -> bool);
            let d_new = f!("obs_display_create", unsafe extern "C" fn(*const InitData, u32) -> *mut c_void);
            let d_cb = f!("obs_display_add_draw_callback", unsafe extern "C" fn(*mut c_void, Draw, *mut c_void));

            let c = |s: &str| CString::new(s).unwrap();
            if !startup(c("en-US").as_ptr(), std::ptr::null(), null_mut()) { return Err("obs_startup devolvio false".into()); }
            for sub in ["", "libobs\\"] { add_data(c(&format!("{dir}/data/{sub}").replace('\\', "/")).as_ptr()); }
            let gfx = c("libobs-d3d11");
            let mut vi = VideoInfo { graphics_module: gfx.as_ptr(), fps_num: 30, fps_den: 1, base_w: 1280, base_h: 720, out_w: 1280, out_h: 720,
                output_format: 2 /*NV12*/, adapter: 0, gpu_conversion: true, colorspace: 2 /*709*/, range: 1 /*parcial*/, scale_type: 2 /*bicubic*/ };
            let r = reset(&mut vi);
            if r != 0 { return Err(format!("obs_reset_video fallo: {r}")); }

            // color_source vive en el plugin image-source (no en el nucleo de libobs)
            let mut m: *mut c_void = null_mut();
            let mdir = format!("{dir}/core/image-source");
            let rc = m_open(&mut m, c(&format!("{mdir}/image-source.dll")).as_ptr(), c(&format!("{mdir}/data")).as_ptr());
            if rc != 0 || !m_init(m) { return Err(format!("no cargo image-source (rc={rc})")); }
            // Escena real de libobs con una fuente de color (no es un dibujo falso)
            let st = d_create();
            d_int(st, c("color").as_ptr(), 0xFF2040E0u32 as i64);
            d_int(st, c("width").as_ptr(), 1280);
            d_int(st, c("height").as_ptr(), 720);
            let col = s_create(c("color_source_v3").as_ptr(), c("fondo").as_ptr(), st, null_mut());
            if col.is_null() { return Err("no se creo color_source_v3".into()); }
            let scene = sc_create(c("escena").as_ptr());
            sc_add(scene, col);
            set_out(0, sc_src(scene));

            let mut children = [0 as HWND; 2];
            let mut displays = [null_mut(); 2];
            for i in 0..2 {
                let [x, y, w, h] = rects[i];
                let hw = CreateWindowExW(0, wide("STATIC").as_ptr(), std::ptr::null(), WS_CHILD | WS_VISIBLE | WS_CLIPSIBLINGS,
                    x, y, w, h, parent as HWND, 0 as _, 0 as _, std::ptr::null());
                if hw.is_null() { return Err(format!("CreateWindowExW fallo: {}", windows_sys::Win32::Foundation::GetLastError())); }
                let init = InitData { hwnd: hw as _, cx: w as u32, cy: h as u32, num_backbuffers: 0, format: 5 /*BGRA*/, zsformat: 0, adapter: 0 };
                let d = d_new(&init, 0xFF111113);
                if d.is_null() { return Err("obs_display_create devolvio NULL".into()); }
                d_cb(d, draw, i as *mut c_void);
                children[i] = hw; displays[i] = d;
            }
            let version = std::ffi::CStr::from_ptr(ver()).to_string_lossy().into_owned();
            Ok(Obs { children, displays, version, resized: false })
        }
    }

    /// Mueve las ventanas hijas y avisa a libobs del nuevo tamano (solo si cambio).
    pub fn place(&mut self, rects: &[[i32; 4]; 2]) {
        unsafe {
            let l = LIB.as_ref().unwrap();
            let resize = l.get::<unsafe extern "C" fn(*mut c_void, u32, u32)>(b"obs_display_resize\0").unwrap();
            for i in 0..2 {
                let [x, y, w, h] = rects[i];
                let mut r = std::mem::zeroed();
                GetWindowRect(self.children[i], &mut r);
                if (r.right - r.left, r.bottom - r.top) != (w, h) { resize(self.displays[i], w as u32, h as u32); }
                SetWindowPos(self.children[i], 0 as _, x, y, w, h, SWP_NOZORDER | SWP_NOACTIVATE);
            }
        }
    }

    pub fn report(&self, rects: &[[i32; 4]; 2]) -> String {
        format!("draws=[{},{}] rects={:?}", DRAWS[0].load(Ordering::Relaxed), DRAWS[1].load(Ordering::Relaxed), rects)
    }

    pub fn stop(&mut self) {
        unsafe {
            let l = LIB.as_ref().unwrap();
            let destroy = l.get::<unsafe extern "C" fn(*mut c_void)>(b"obs_display_destroy\0").unwrap();
            for d in self.displays { destroy(d); }
            println!("SPIKE_STEP displays destruidos");
            // shortcut: no se llama obs_shutdown aqui; la prueba termina el proceso (ver informe)
        }
    }
}
