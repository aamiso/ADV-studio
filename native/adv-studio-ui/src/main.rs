// Slint solo dibuja y reenvia posiciones. Estado y reglas: adv-core. Video: libobs via obs-ffi.
slint::include_modules!();

#[cfg(windows)]
mod native_view;
mod video;

use adv_core::Engine;
use raw_window_handle::{HasWindowHandle, RawWindowHandle};
use std::{cell::RefCell, path::PathBuf, rc::Rc, time::{Duration, Instant}};

fn main() -> Result<(), slint::PlatformError> {
    let args: Vec<String> = std::env::args().collect();
    let auto = args.iter().any(|a| a == "--auto-exit"); // diagnostico de CI: redimensiona, informa y sale
    let obs_dir = args.iter().position(|a| a == "--obs-dir").and_then(|i| args.get(i + 1).cloned()).or_else(|| std::env::var("OBS_BIN").ok());
    let engine = match obs_dir {
        Some(d) => Engine::start(&PathBuf::from(d)),
        None => Engine::not_started(),
    };

    let ui = MainWindow::new()?;
    ui.set_engine_text(engine.status().text().into());
    ui.set_engine_ok(engine.status().running());
    ui.set_app_version(adv_core::VERSION.into());
    ui.set_video_active(engine.status().running());

    // La ventana nativa de Slint solo existe cuando ya se creo: se reintenta cada 40 ms.
    // shortcut: sondeo por temporizador, retrasa un poco al redimensionar; pasar a evento de geometria.
    let views: Rc<RefCell<Option<video::VideoViews>>> = Rc::new(RefCell::new(None));
    let timer = slint::Timer::default();
    if engine.status().running() {
        let (weak, views, started) = (ui.as_weak(), views.clone(), Instant::now());
        let mut resized = false;
        timer.start(slint::TimerMode::Repeated, Duration::from_millis(40), move || {
            let ui = weak.upgrade().unwrap();
            let sf = ui.window().scale_factor();
            let rects = [
                [ui.get_pv_x(), ui.get_pv_y(), ui.get_pv_w(), ui.get_pv_h()],
                [ui.get_pg_x(), ui.get_pg_y(), ui.get_pg_w(), ui.get_pg_h()],
            ]
            .map(|r| r.map(|v| (v * sf).round() as i32));
            let mut v = views.borrow_mut();
            let Some(views) = v.as_mut() else {
                let Ok(RawWindowHandle::Win32(h)) = ui.window().window_handle().window_handle().map(|h| h.as_raw()) else { return };
                if rects[0][2] <= 0 {
                    return;
                }
                match video::VideoViews::new(h.hwnd.get(), &engine, &rects) {
                    Ok(nv) => *v = Some(nv),
                    Err(e) => {
                        println!("UI_ERROR {e}");
                        ui.set_engine_text(format!("Error de video: {e}").into());
                        ui.set_video_active(false);
                        if auto {
                            std::process::exit(2);
                        }
                    }
                }
                return;
            };
            views.sync(&rects);
            let t = started.elapsed().as_secs_f32();
            if auto && t > 2.5 && !resized {
                resized = true;
                ui.window().set_size(slint::LogicalSize::new(1400.0, 760.0));
            }
            if auto && t > 5.0 {
                println!("UI_REPORT draws={:?} rects={:?}", views.draws(), rects);
                std::process::exit(0); // shortcut: sin obs_shutdown hasta la etapa de cierre seguro
            }
        });
    }
    ui.run()
}
