// PRUEBA DESECHABLE (no es la app). Demuestra o refuta: ventanas hijas nativas con
// obs_display_create de libobs, colocadas sobre huecos de una interfaz Slint y que siguen su tamano.
slint::include_modules!();

#[cfg(not(windows))]
fn main() {
    println!("Esta prueba solo corre en Windows (libobs + HWND).");
}

#[cfg(windows)]
mod obs;

#[cfg(windows)]
fn main() {
    use raw_window_handle::{HasWindowHandle, RawWindowHandle};
    use std::{cell::RefCell, rc::Rc, time::Duration};

    let ui = Spike::new().unwrap();
    let auto = std::env::args().any(|a| a == "--auto");
    let dir = std::env::var("OBS_BIN").expect("falta OBS_BIN (carpeta con obs.dll)");
    let state: Rc<RefCell<Option<obs::Obs>>> = Rc::new(RefCell::new(None));
    let started = std::time::Instant::now();
    let timer = slint::Timer::default();
    let weak = ui.as_weak();
    let st = state.clone();
    timer.start(slint::TimerMode::Repeated, Duration::from_millis(40), move || {
        let ui = weak.upgrade().unwrap();
        let sf = ui.window().scale_factor();
        let rects = [
            (ui.get_pv_x(), ui.get_pv_y(), ui.get_pv_w(), ui.get_pv_h()),
            (ui.get_pg_x(), ui.get_pg_y(), ui.get_pg_w(), ui.get_pg_h()),
        ]
        .map(|(x, y, w, h)| [x, y, w, h].map(|v| (v * sf).round() as i32));
        let mut s = st.borrow_mut();
        if s.is_none() {
            // El HWND de Slint solo existe cuando la ventana ya se creo: se reintenta.
            let hwnd = match ui.window().window_handle().window_handle().map(|h| h.as_raw()) {
                Ok(RawWindowHandle::Win32(h)) => h.hwnd.get(),
                _ => return,
            };
            if rects[0][2] <= 0 { return; }
            match obs::Obs::start(&dir, hwnd, &rects) {
                Ok(o) => { ui.set_info(format!("libobs {} activo, 2 Display nativos", o.version).into()); *s = Some(o) }
                Err(e) => { println!("SPIKE_ERROR {e}"); ui.set_info(format!("ERROR: {e}").into()); if auto { std::process::exit(2) } }
            }
            return;
        }
        let o = s.as_mut().unwrap();
        o.place(&rects);
        let t = started.elapsed().as_secs_f32();
        if auto && t > 2.5 && !o.resized { o.resized = true; ui.window().set_size(slint::LogicalSize::new(1200.0, 600.0)); }
        if auto && t > 5.0 {
            println!("SPIKE_REPORT {}", o.report(&rects));
            o.stop();
            std::process::exit(0);
        }
    });
    ui.run().unwrap();
}
