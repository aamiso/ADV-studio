//! Ventana hija nativa (Windows) donde libobs dibuja. Slint no sabe que existe: la colocamos sobre un hueco suyo.
//! Es transparente al raton (WM_NCHITTEST = HTTRANSPARENT): los eventos pasan a la ventana de Slint.
use std::sync::Once;
use windows_sys::Win32::Foundation::{HWND, LPARAM, LRESULT, POINT, RECT, WPARAM};
use windows_sys::Win32::Graphics::Gdi::MapWindowPoints;
use windows_sys::Win32::System::LibraryLoader::GetModuleHandleW;
use windows_sys::Win32::UI::WindowsAndMessaging::*;

pub struct ChildWindow {
    hwnd: HWND,
    parent: HWND,
    size: (i32, i32),
}

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain([0]).collect()
}

unsafe extern "system" fn wnd_proc(h: HWND, m: u32, w: WPARAM, l: LPARAM) -> LRESULT {
    match m {
        WM_NCHITTEST => HTTRANSPARENT as LRESULT,
        WM_ERASEBKGND => 1, // libobs pinta; evita parpadeo
        _ => DefWindowProcW(h, m, w, l),
    }
}

const CLASS: &str = "AdvStudioVideo";

fn register_class() {
    static ONCE: Once = Once::new();
    ONCE.call_once(|| unsafe {
        let mut wc: WNDCLASSW = std::mem::zeroed();
        wc.lpfnWndProc = Some(wnd_proc);
        wc.hInstance = GetModuleHandleW(std::ptr::null());
        wc.lpszClassName = wide(CLASS).leak().as_ptr();
        RegisterClassW(&wc);
    });
}

impl ChildWindow {
    /// `rect` = [x, y, ancho, alto] en pixeles fisicos, relativo al area cliente del padre.
    pub fn new(parent: isize, rect: [i32; 4]) -> Result<Self, String> {
        register_class();
        let [x, y, w, h] = rect;
        let parent = parent as HWND;
        let hwnd = unsafe {
            CreateWindowExW(0, wide(CLASS).as_ptr(), std::ptr::null(), WS_CHILD | WS_VISIBLE | WS_CLIPSIBLINGS, x, y, w, h, parent, std::ptr::null_mut(), GetModuleHandleW(std::ptr::null()), std::ptr::null())
        };
        if hwnd.is_null() {
            return Err("CreateWindowExW fallo".into());
        }
        Ok(ChildWindow { hwnd, parent, size: (w, h) })
    }

    pub fn handle(&self) -> usize {
        self.hwnd as usize
    }

    /// Mueve la ventana. Devuelve true si cambio de tamano (hay que avisar a libobs).
    pub fn set_rect(&mut self, rect: [i32; 4]) -> bool {
        let [x, y, w, h] = rect;
        unsafe { SetWindowPos(self.hwnd, std::ptr::null_mut(), x, y, w, h, SWP_NOZORDER | SWP_NOACTIVATE) };
        let changed = self.size != (w, h);
        self.size = (w, h);
        changed
    }

    /// Lo que Windows realmente tiene ahora ([x, y, ancho, alto] respecto al padre), para verificar.
    pub fn actual_rect(&self) -> [i32; 4] {
        unsafe {
            let mut r: RECT = std::mem::zeroed();
            GetWindowRect(self.hwnd, &mut r);
            let mut p = [POINT { x: r.left, y: r.top }, POINT { x: r.right, y: r.bottom }];
            MapWindowPoints(std::ptr::null_mut(), self.parent, p.as_mut_ptr(), 2);
            [p[0].x, p[0].y, p[1].x - p[0].x, p[1].y - p[0].y]
        }
    }
}

impl Drop for ChildWindow {
    fn drop(&mut self) {
        unsafe { DestroyWindow(self.hwnd) };
    }
}
