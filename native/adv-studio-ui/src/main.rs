// Slint solo dibuja y reenvia posiciones y clics. Estado y reglas: adv-core. Video: libobs via obs-ffi.
#![cfg_attr(not(windows), allow(unused))] // diagnostico de clics y DPI es solo Windows
slint::include_modules!();

#[cfg(windows)]
mod diag;
#[cfg(windows)]
mod native_view;
mod video;

use adv_core::Engine;
use slint::{ModelRc, VecModel};
use raw_window_handle::{HasWindowHandle, RawWindowHandle};
use slint::{ComponentHandle, Timer, TimerMode};
use std::{cell::{Cell, RefCell}, path::PathBuf, rc::Rc, time::{Duration, Instant}};
use video::{Rects, VideoViews};

type Eng = Rc<RefCell<Engine>>;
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
fn create_when_ready(ui: slint::Weak<MainWindow>, engine: Eng, views: Views, hwnd: Rc<Cell<isize>>, exit_on_error: bool) {
    let Some(w) = ui.upgrade() else { return };
    let r = rects(&w);
    let handle = match w.window().window_handle().window_handle().map(|h| h.as_raw()) {
        Ok(RawWindowHandle::Win32(h)) if r[0][2] > 0 => h.hwnd.get(),
        _ => return Timer::single_shot(Duration::from_millis(40), move || create_when_ready(ui, engine, views, hwnd, exit_on_error)),
    };
    match VideoViews::new(handle, &mut engine.borrow_mut(), &r) {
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
    let mut eng = match value("--obs-dir").or_else(|| std::env::var("OBS_BIN").ok()) {
        Some(d) => Engine::start(&PathBuf::from(d)),
        None => Engine::not_started(),
    };
    let mut startup_msg = String::new();
    if eng.status().running() {
        if let Err(e) = eng.ensure_default_scene() {
            startup_msg = format!("No se pudo crear la escena inicial: {e}");
        }
    }
    let engine: Eng = Rc::new(RefCell::new(eng));
    let type_keys: Rc<Vec<String>> = Rc::new(engine.borrow().type_options().into_iter().filter(|t| t.supported).map(|t| t.key).collect());

    let ui = MainWindow::new()?;
    let running = engine.borrow().status().running();
    ui.set_engine_text(engine.borrow().status().text().into());
    ui.set_engine_ok(running);
    {
        let opts = engine.borrow().type_options();
        let labels: Vec<slint::SharedString> = opts.iter().filter(|t| t.supported).map(|t| t.label.clone().into()).collect();
        ui.set_type_labels(ModelRc::new(VecModel::from(labels)));
    }
    ui.set_message(startup_msg.into());
    refresh(&ui, &engine.borrow());
    wire(&ui, &engine, &type_keys);
    ui.set_app_version(adv_core::VERSION.into());
    ui.set_video_active(running);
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
    if running {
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
            if let Some(s) = engine.borrow().stats() {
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
    let engine = Rc::try_unwrap(engine).ok().expect("el motor sigue en uso al cerrar").into_inner();
    drop(engine);
    println!("UI_SHUTDOWN_OK");
    Ok(())
}

fn rows(v: Vec<Row>) -> ModelRc<Row> {
    ModelRc::new(VecModel::from(v))
}

/// Copia el estado del motor a la interfaz. La interfaz nunca guarda estado propio.
fn refresh(ui: &MainWindow, e: &Engine) {
    let m = e.model();
    ui.set_scenes(rows(
        m.scenes
            .iter()
            .map(|s| {
                let tag = if m.program == Some(s.uid) { "  [EN VIVO]" } else if m.preview == Some(s.uid) { "  [PREVIA]" } else { "" };
                Row { id: s.uid as i32, text: format!("{}{tag}", s.name).into(), on: m.preview == Some(s.uid) }
            })
            .collect(),
    ));
    ui.set_inputs(rows(m.inputs.iter().filter(|i| !adv_core::types::is_tool(&i.type_key, &i.name)).map(|i| Row { id: i.uid as i32, text: i.name.clone().into(), on: i.video }).collect()));
    let name_of = |uid: u32| m.input(uid).map_or("?".to_string(), |i| i.name.clone());
    let entries = m.preview.and_then(|p| m.scene(p)).map(|s| {
        s.entries.iter().rev().map(|x| {
            let flags = format!("{}{}", if x.visible { "" } else { "  (oculto)" }, if x.locked { "  (bloqueado)" } else { "" });
            Row { id: x.eid as i32, text: format!("{}{flags}", name_of(x.input)).into(), on: e.selected().map_or(false, |(_, id)| id == x.eid) }
        }).collect()
    });
    ui.set_entries(rows(entries.unwrap_or_default()));
    let live = m.program.and_then(|p| m.scene(p)).map_or("Sin escena".to_string(), |s| s.name.clone());
    ui.set_scene_name(live.into());
}

/// Cada boton llama a una operacion real del motor; si falla, se muestra el motivo.
fn wire(ui: &MainWindow, engine: &Eng, type_keys: &Rc<Vec<String>>) {
    macro_rules! act {
        ($register:ident, |$e:ident $(, $a:ident)*| $body:expr) => {{
            let (weak, engine) = (ui.as_weak(), engine.clone());
            ui.$register(move |$($a),*| {
                let Some(ui) = weak.upgrade() else { return };
                let r: Result<(), String> = (|| { let $e = &mut *engine.borrow_mut(); $body })();
                ui.set_message(r.err().unwrap_or_default().into());
                refresh(&ui, &engine.borrow());
            });
        }};
    }
    let cur = |e: &Engine| e.model().preview;
    act!(on_scene_clicked, |e, id| e.set_preview(Some(id as u32)));
    act!(on_new_scene, |e| e.new_scene(None).map(|_| ()));
    act!(on_dup_scene, |e| cur(e).ok_or("No hay escena en Vista previa".to_string()).and_then(|s| e.duplicate_scene(s)).map(|_| ()));
    act!(on_remove_scene, |e| cur(e).ok_or("No hay escena en Vista previa".to_string()).and_then(|s| e.remove_scene(s)));
    act!(on_take, |e, key| e.take(key.as_str(), 500).map(|_| ()));
    act!(on_input_remove, |e, id| e.remove_input(id as u32));
    act!(on_input_use, |e, id| cur(e).ok_or("No hay escena en Vista previa".to_string()).and_then(|s| e.scene_add(s, id as u32)).map(|_| ()));
    act!(on_entry_remove, |e, id| cur(e).ok_or("-".to_string()).and_then(|s| e.scene_remove(s, id as u32)));
    act!(on_entry_up, |e, id| cur(e).ok_or("-".to_string()).and_then(|s| e.scene_move(s, id as u32, 1)));
    act!(on_entry_down, |e, id| cur(e).ok_or("-".to_string()).and_then(|s| e.scene_move(s, id as u32, -1)));
    act!(on_entry_visible, |e, id| {
        let s = cur(e).ok_or("-".to_string())?;
        let v = e.model().scene(s).and_then(|s| s.entries.iter().find(|x| x.eid == id as u32)).map_or(true, |x| x.visible);
        e.scene_set_visible(s, id as u32, !v)
    });
    act!(on_entry_locked, |e, id| {
        let s = cur(e).ok_or("-".to_string())?;
        let v = e.model().scene(s).and_then(|s| s.entries.iter().find(|x| x.eid == id as u32)).map_or(false, |x| x.locked);
        e.scene_set_locked(s, id as u32, !v)
    });
    let keys = type_keys.clone();
    act!(on_add_input, |e, idx, value| {
        let key = keys.get(idx as usize).ok_or("Elige un tipo de input".to_string())?;
        e.add_input_value(key, value.as_str()).map(|_| ())
    });
}
