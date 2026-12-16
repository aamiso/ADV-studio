//! Solo para `--auto-exit` (diagnostico de CI): mueve el cursor real y hace clics reales con SendInput.
use windows_sys::Win32::Foundation::{HWND, POINT};
use windows_sys::Win32::Graphics::Gdi::ClientToScreen;
use windows_sys::Win32::UI::HiDpi::GetDpiForWindow;
use windows_sys::Win32::UI::Input::KeyboardAndMouse::*;
use windows_sys::Win32::UI::WindowsAndMessaging::SetCursorPos;

pub fn dpi(hwnd: isize) -> u32 {
    unsafe { GetDpiForWindow(hwnd as HWND) }
}

/// Clic real en (x, y) del area cliente de `hwnd` (px fisicos). `right`: boton derecho.
pub fn click(hwnd: isize, x: i32, y: i32, right: bool) {
    unsafe {
        let mut p = POINT { x, y };
        ClientToScreen(hwnd as HWND, &mut p);
        SetCursorPos(p.x, p.y);
        std::thread::sleep(std::time::Duration::from_millis(150)); // un raton real mueve antes de pulsar; sin esto Slint usa la posicion vieja
        let (down, up) = if right { (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP) } else { (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP) };
        for flags in [down, up] {
            let mut i: INPUT = std::mem::zeroed();
            i.r#type = INPUT_MOUSE;
            i.Anonymous.mi = MOUSEINPUT { dx: 0, dy: 0, mouseData: 0, dwFlags: flags, time: 0, dwExtraInfo: 0 };
            SendInput(1, &i, std::mem::size_of::<INPUT>() as i32);
        }
    }
}
