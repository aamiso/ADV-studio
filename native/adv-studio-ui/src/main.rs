// Slint solo dibuja y reenvia posiciones y clics. Estado y reglas: adv-core. Video: libobs via obs-ffi.
#![cfg_attr(not(windows), allow(unused))] // diagnostico de clics y DPI es solo Windows
slint::include_modules!();

#[cfg(windows)]
mod diag;
#[cfg(windows)]
mod native_view;
mod video;

use adv_core::Engine;
use raw_window_handle::{HasWindowHandle, RawWindowHandle};
use slint::{ComponentHandle, Timer, TimerMode};
use std::{cell::{Cell, RefCell}, path::PathBuf, rc::Rc, time::{Duration, Instant}};
use video::{Rects, VideoViews};

type Views = Rc<RefCell<Option<VideoViews>>>;

fn rects(ui: &MainWindow) -> Rects {
    let sf = ui.window().scale_factor();
    [
        [ui.get_pv_x(), ui.get_pv_y(), ui.get_pv_w(), ui.get_pv_h()],
        [ui.get_pg_x(), ui.get_pg_y(), ui.get_pg_w(), ui.get_pg_h()],
    ]
    .map(|r| r.map(|v| (v * sf).round() as i32))
}

/// La ventana nativa de Slint solo existe cuando ya se creo: se reintenta cada 40 ms hasta lograrlo.
fn create_when_ready(ui: slint::Weak<MainWindow>, engine: Rc<Engine>, views: Views, hwnd: Rc<Cell<isize>>, exit_on_error: bool) {
    let Some(w) = ui.upgrade() else { return };
    let r = rects(&w);
    let handle = match w.window().window_handle().window_handle().map(|h| h.as_raw()) {
        Ok(RawWindowHandle::Win32(h)) if r[0][2] > 0 => h.hwnd.get(),
        _ => return Timer::single_shot(Duration::from_millis(40), move || create_when_ready(ui, engine, views, hwnd, exit_on_error)),
    };
    match VideoViews::new(handle, &engine, &r) {
        Ok(v) => {
            hwnd.set(handle);
            *views.borrow_mut() = Some(v);
        }
        Err(e) => {
            println!("UI_ERROR {e}");
            w.set_engine_text(format!("Error de video: {e}").into());
            w.set_video_active(false);
            if exit_on_error {
                std::process::exit(2);
            }
        }
    }
}

fn main() -> Result<(), slint::PlatformError> {
    let args: Vec<String> = std::env::args().collect();
    let flag = |n: &str| args.iter().any(|a| a == n);
    let value = |n: &str| args.iter().position(|a| a == n).and_then(|i| args.get(i + 1).cloned());
    let auto = flag("--auto-exit"); // diagnostico de CI: clics reales, redimensiona, verifica y sale
    let bench: Option<u64> = value("--bench").and_then(|v| v.parse().ok()); // N segundos de medicion
    let engine = Rc::new(match value("--obs-dir").or_else(|| std::env::var("OBS_BIN").ok()) {
        Some(d) => Engine::start(&PathBuf::from(d)),
        None => Engine::not_started(),
    });

    let ui = MainWindow::new()?;
    ui.set_engine_text(engine.status().text().into());
    ui.set_engine_ok(engine.status().running());
    ui.set_app_version(adv_core::VERSION.into());
    ui.set_video_active(engine.status().running());
    if bench.is_some() {
        ui.window().set_size(slint::LogicalSize::new(1280.0, 660.0)); // igual que la medicion de la version Python
    }

    let views: Views = Rc::default();
    let hwnd = Rc::new(Cell::new(0isize));
    let presses: Rc<RefCell<Vec<String>>> = Rc::default();
    ui.on_video_pressed({
        let presses = presses.clone();
        move |pane, b| presses.borrow_mut().push(format!("{pane}:{b}"))
    });
    ui.on_geometry_changed({
        let (weak, views) = (ui.as_weak(), views.clone());
        move || {
            if let (Some(ui), Some(v)) = (weak.upgrade(), views.borrow_mut().as_mut()) {
                v.sync(&rects(&ui));
            }
        }
    });
    if engine.status().running() {
        create_when_ready(ui.as_weak(), engine.clone(), views.clone(), hwnd.clone(), auto);
    }

    let driver = Timer::default();
    let started = Instant::now();
    if auto {
        let (weak, views, hwnd, presses) = (ui.as_weak(), views.clone(), hwnd.clone(), presses.clone());
        let (mut clicked, mut resized) = (false, false);
        driver.start(TimerMode::Repeated, Duration::from_millis(100), move || {
            let (Some(ui), t) = (weak.upgrade(), started.elapsed().as_secs_f32()) else { return };
            if views.borrow().is_none() {
                return;
            }
            #[cfg(windows)]
            if t > 1.5 && !clicked {
                clicked = true;
                let r = rects(&ui);
                let mid = |i: usize| (r[i][0] + r[i][2] / 2, r[i][1] + r[i][3] / 2);
                for (i, right) in [(0, false), (0, true), (1, false)] {
                    let (x, y) = mid(i);
                    diag::click(hwnd.get(), x, y, right);
                    std::thread::sleep(Duration::from_millis(150)); // el cursor real necesita llegar antes de pulsar
                }
            }
            if t > 3.0 && !resized {
                resized = true;
                ui.window().set_size(slint::LogicalSize::new(1400.0, 760.0));
            }
            if t > 4.5 {
                let v = views.borrow();
                let v = v.as_ref().unwrap();
                #[cfg(windows)]
                let dpi = diag::dpi(hwnd.get());
                #[cfg(not(windows))]
                let dpi = 0;
                println!("UI_REPORT draws={:?} geometry_ok={} rects={:?} dpi={dpi} scale={} clicks={:?}", v.draws(), v.matches(&rects(&ui)), rects(&ui), ui.window().scale_factor(), presses.borrow());
                let _ = slint::quit_event_loop();
            }
        });
    }
    let sampler = Timer::default();
    if let Some(secs) = bench {
        let engine = engine.clone();
        let mut n = 0;
        sampler.start(TimerMode::Repeated, Duration::from_secs(1), move || {
            n += 1;
            if let Some(s) = engine.stats() {
                println!("UI_BENCH t={n} fps={:.2} render_ms={:.3} total={} lagged={}", s.fps, s.render_ms, s.total_frames, s.lagged_frames);
            }
            if n >= secs {
                println!("UI_BENCH_END");
                let _ = slint::quit_event_loop();
            }
        });
    }

    ui.run()?;

    // Cierre ordenado: pantallas -> ventanas -> interfaz -> motor (obs_shutdown al soltar la ultima copia)
    views.borrow_mut().take();
    drop((driver, sampler));
    drop(ui);
    println!("UI_CLOSING engine_refs={}", Rc::strong_count(&engine));
    drop(engine);
    println!("UI_SHUTDOWN_OK");
    Ok(())
}
