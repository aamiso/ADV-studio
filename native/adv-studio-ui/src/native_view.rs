//! Ventana hija nativa (Windows) donde libobs dibuja. Slint no sabe que existe: la colocamos sobre un hueco suyo.
use windows_sys::Win32::Foundation::HWND;
use windows_sys::Win32::UI::WindowsAndMessaging::*;

pub struct ChildWindow {
    hwnd: HWND,
    size: (i32, i32),
}

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain([0]).collect()
}

impl ChildWindow {
    /// `rect` = [x, y, ancho, alto] en pixeles fisicos, relativo al area cliente del padre.
    pub fn new(parent: isize, rect: [i32; 4]) -> Result<Self, String> {
        let [x, y, w, h] = rect;
        let hwnd = unsafe {
            CreateWindowExW(0, wide("STATIC").as_ptr(), std::ptr::null(), WS_CHILD | WS_VISIBLE | WS_CLIPSIBLINGS, x, y, w, h, parent as HWND, std::ptr::null_mut(), std::ptr::null_mut(), std::ptr::null())
        };
        if hwnd.is_null() {
            return Err("CreateWindowExW fallo".into());
        }
        Ok(ChildWindow { hwnd, size: (w, h) })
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
}

impl Drop for ChildWindow {
    fn drop(&mut self) {
        unsafe { DestroyWindow(self.hwnd) };
    }
}
