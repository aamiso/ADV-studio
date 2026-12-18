// Slint solo dibuja y reenvia posiciones y clics. Estado y reglas: adv-core. Video: libobs via obs-ffi.
#![cfg_attr(not(windows), allow(unused))] // diagnostico de clics y DPI es solo Windows
slint::include_modules!();

#[cfg(windows)]
mod diag;
#[cfg(windows)]
mod native_view;
mod video;

use adv_core::{config, shortcuts, Engine};
use adv_core::mixer::{meter_fraction, FLOOR_DB};
use slint::{Model, ModelRc, VecModel};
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
    // CI (--auto-exit) no toca la configuracion del usuario: arranca limpio y no guarda
    let (cfg, project, note) = if flag("--auto-exit") { Default::default() } else { config::load(&config::config_path(), &config::python_config_path()) };
    // carpeta de libobs: --obs-dir, la variable OBS_BIN o la carpeta "libobs" junto al programa
    let obs_dir = value("--obs-dir").or_else(|| std::env::var("OBS_BIN").ok()).map(PathBuf::from).or_else(|| {
        let d = std::env::current_exe().ok()?.parent()?.join("libobs");
        d.join("obs.dll").exists().then_some(d)
    });
    let mut eng = match obs_dir {
        Some(d) => Engine::start_with(&d, cfg),
        None => Engine::not_started(),
    };
    let mut startup_msg = note.unwrap_or_default();
    if eng.status().running() {
        let problems = eng.import_project(&project);
        if !problems.is_empty() {
            startup_msg = format!("No se pudo restaurar: {}", problems.join("; "));
        }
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
        let (engine, type_keys) = (engine.clone(), type_keys.clone());
        let (mut clicked, mut resized, mut selftest_done) = (false, false, false);
        driver.start(TimerMode::Repeated, Duration::from_millis(100), move || {
            let (Some(ui), t) = (weak.upgrade(), started.elapsed().as_secs_f32()) else { return };
            if views.borrow().is_none() {
                return;
            }
            if t > 1.0 && !selftest_done {
                selftest_done = true;
                match selftest(&ui, &engine, &type_keys) {
                    Ok(()) => println!("UI_SELFTEST ok=true"),
                    Err(e) => println!("UI_SELFTEST ok=false {e}"),
                }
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
    // Niveles: solo lee numeros que libobs deja listos, sin esperar a su hilo de audio
    let meters = Timer::default();
    if running {
        let (weak, engine) = (ui.as_weak(), engine.clone());
        meters.start(TimerMode::Repeated, Duration::from_millis(40), move || {
            let Some(ui) = weak.upgrade() else { return };
            let mut e = engine.borrow_mut();
            let l = e.poll_levels();
            let order: Vec<f32> = e.strips().iter().map(|s| meter_fraction(l.inputs.iter().find(|x| x.0 == s.uid).map_or(FLOOR_DB, |x| x.1))).collect();
            ui.set_levels(ModelRc::new(VecModel::from(order)));
            ui.set_master_level(meter_fraction(l.master));
            ui.set_bus_a_level(meter_fraction(l.buses[0]));
            ui.set_bus_b_level(meter_fraction(l.buses[1]));
            ui.set_recording(e.recording());
            ui.set_streaming(e.streaming());
            ui.set_rec_text(clock(e.rec_elapsed()).into());
            ui.set_stream_text(clock(e.stream_elapsed()).into());
        });
    }
    // guarda cada 15 s lo que cambio (la version Python guarda en cada cambio); en CI no se guarda
    let autosave = Timer::default();
    if running && !auto {
        let engine = engine.clone();
        autosave.start(TimerMode::Repeated, Duration::from_secs(15), move || {
            if let Err(m) = save_now(&engine.borrow()) {
                eprintln!("{m}");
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
    drop((driver, sampler, meters, autosave));
    if running && !auto {
        if let Err(m) = save_now(&engine.borrow()) {
            eprintln!("{m}");
        }
    }
    drop(ui);
    println!("UI_CLOSING engine_refs={}", Rc::strong_count(&engine));
    match Rc::try_unwrap(engine) {
        Ok(cell) => drop(cell),
        Err(_) => println!("UI_ENGINE_STILL_REFERENCED"),
    }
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
    let strips = e.strips();
    ui.set_strips(ModelRc::new(VecModel::from(
        strips.iter().map(|x| StripRow { id: x.uid as i32, name: x.name.clone().into(), volume: x.volume as f32, muted: x.muted, solo: x.solo, mono: x.mono, buses: x.buses as i32 }).collect::<Vec<_>>(),
    )));
    let name_of2 = |uid: u32| m.input(uid).map_or("?".to_string(), |i| i.name.clone());
    ui.set_audio_switches(rows(e.video_audio_switches().into_iter().filter(|(u, _)| m.input(*u).map_or(false, |i| !adv_core::types::is_tool(&i.type_key, &i.name))).map(|(u, on)| Row { id: u as i32, text: name_of2(u).into(), on }).collect()));
    ui.set_master_volume(e.master_volume() as f32);
    ui.set_listen(e.master_listen());
    ui.set_monitoring_ok(e.monitoring_available());
    let fu = ui.get_filter_input();
    if fu >= 0 && m.input(fu as u32).is_some() {
        let list = e.list_filters(fu as u32);
        if ui.get_selected_filter() >= list.len() as i32 {
            ui.set_selected_filter(-1);
        }
        ui.set_filters(rows(list.iter().enumerate().map(|(i, f)| Row { id: i as i32, text: format!("{}{}", f.name, if f.enabled { "" } else { "  (apagado)" }).into(), on: f.enabled }).collect()));
        let sel = ui.get_selected_filter();
        ui.set_filter_settings(if sel >= 0 { e.filter_settings(fu as u32, sel as usize).unwrap_or_default().into() } else { "".into() });
    } else if fu >= 0 {
        ui.set_filter_input(-1);
    }
    let live = m.program.and_then(|p| m.scene(p)).map_or("Sin escena".to_string(), |s| s.name.clone());
    ui.set_scene_name(live.into());
}

/// Cada boton llama a una operacion real del motor; si falla, se muestra el motivo.
fn wire(ui: &MainWindow, engine: &Eng, type_keys: &Rc<Vec<String>>) {
    macro_rules! act {
        ($register:ident, |$e:ident $(, $a:ident)*| $body:expr) => {{
            let (weak, engine) = (ui.as_weak(), Rc::downgrade(engine));
            ui.$register(move |$($a),*| {
                let (Some(ui), Some(engine)) = (weak.upgrade(), engine.upgrade()) else { return };
                let r: Result<(), String> = (|| { let $e = &mut *engine.borrow_mut(); $body })();
                ui.set_message(r.err().unwrap_or_default().into());
                refresh(&ui, &engine.borrow());
                ui.invoke_focus_keys();
            });
        }};
    }
    let cur = |e: &Engine| e.model().preview;
    act!(on_scene_clicked, |e, id| e.set_preview(Some(id as u32)));
    act!(on_new_scene, |e| e.new_scene(None).map(|_| ()));
    act!(on_dup_scene, |e| cur(e).ok_or("No hay escena en Vista previa".to_string()).and_then(|s| e.duplicate_scene(s)).map(|_| ()));
    act!(on_remove_scene, |e| cur(e).ok_or("No hay escena en Vista previa".to_string()).and_then(|s| e.remove_scene(s)));
    act!(on_take, |e, key| { let ms = e.config().transition_ms; e.take(key.as_str(), ms).map(|_| ()) });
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
    // ---- atajos de teclado (mismas teclas que la version Python) ----
    ui.on_key({
        let (weak, engine) = (ui.as_weak(), Rc::downgrade(engine));
        move |text, ctrl, alt, shift| {
            let (Some(ui), Some(engine)) = (weak.upgrade(), engine.upgrade()) else { return };
            let Some(chord) = shortcuts::chord_of_event(&text, ctrl, alt, shift) else { return };
            if let Some(n) = shortcuts::number_key(&chord) {
                // 1 a 9: elige la capa n de la escena en Vista previa
                let mut e = engine.borrow_mut();
                let pick = e.model().preview.and_then(|p| e.model().scene(p).map(|s| (p, s.entries.iter().rev().nth(n - 1).map(|x| x.eid))));
                if let Some((sc, Some(eid))) = pick {
                    e.select_entry(sc, eid);
                    refresh(&ui, &e);
                }
                return;
            }
            let map = shortcuts::merged(engine.borrow().config().extra.get("shortcuts"));
            let Some(action) = shortcuts::action_for(&map, &chord) else { return };
            match action {
                "cut" => ui.invoke_take("cut".into()),
                "effect" => {
                    let k = engine.borrow().config().transition.clone();
                    ui.invoke_take(k.into())
                }
                "record" => ui.invoke_toggle_record(),
                "stream" => ui.invoke_toggle_stream(),
                other => ui.set_message(format!("«{}» aún no está migrada a esta versión.", shortcuts::label(other)).into()),
            }
        }
    });
    // ---- grabar, transmitir y configuracion ----
    act!(on_toggle_record, |e| if e.recording() { e.stop_recording(); Ok(()) } else { e.start_recording().map(|_| ()) });
    act!(on_toggle_stream, |e| if e.streaming() { e.stop_stream(); Ok(()) } else { e.start_stream() });
    ui.on_open_config({
        let (weak, engine) = (ui.as_weak(), Rc::downgrade(engine));
        move || {
            let (Some(ui), Some(engine)) = (weak.upgrade(), engine.upgrade()) else { return };
            let e = engine.borrow();
            let c = e.config();
            ui.set_cfg_dir(c.record_dir.clone().into());
            ui.set_cfg_url(c.stream_url.clone().into());
            ui.set_cfg_key(c.stream_key.clone().into());
            ui.set_cfg_vbitrate(c.video_bitrate.to_string().into());
            ui.set_cfg_abitrate(c.audio_bitrate.to_string().into());
            ui.set_cfg_res(c.resolution.clone().into());
            ui.set_cfg_rec_bus(c.rec_bus.min(2) as i32);
            ui.set_cfg_stream_bus(c.stream_bus.min(2) as i32);
            ui.set_message("".into());
            ui.set_config_open(true);
        }
    });
    ui.on_close_config({
        let weak = ui.as_weak();
        move || {
            if let Some(ui) = weak.upgrade() {
                ui.set_config_open(false);
            }
        }
    });
    ui.on_save_config({
        let (weak, engine) = (ui.as_weak(), Rc::downgrade(engine));
        move || {
            let (Some(ui), Some(engine)) = (weak.upgrade(), engine.upgrade()) else { return };
            let r = (|| -> Result<(), String> {
                let num = |s: slint::SharedString, what: &str| s.trim().parse::<u32>().ok().filter(|n| *n > 0).ok_or(format!("{what} debe ser un numero mayor que 0."));
                let mut e = engine.borrow_mut();
                let mut c = e.config().clone();
                c.record_dir = ui.get_cfg_dir().trim().into();
                c.stream_url = ui.get_cfg_url().trim().into();
                c.stream_key = ui.get_cfg_key().trim().into();
                c.video_bitrate = num(ui.get_cfg_vbitrate(), "El bitrate de video")?;
                c.audio_bitrate = num(ui.get_cfg_abitrate(), "El bitrate de audio")?;
                c.resolution = ui.get_cfg_res().trim().into();
                c.rec_bus = ui.get_cfg_rec_bus() as u32;
                c.stream_bus = ui.get_cfg_stream_bus() as u32;
                e.set_config(c);
                save_now(&e)
            })();
            ui.set_message(r.err().unwrap_or_default().into());
        }
    });
    // ---- mezclador ----
    act!(on_mute_toggled, |e, id| { let m = !e.input_muted(id as u32); e.set_muted(id as u32, m) });
    act!(on_solo_toggled, |e, id| { let on = e.strips().iter().find(|s| s.uid == id as u32).map_or(false, |s| s.solo); e.set_solo(id as u32, !on) });
    act!(on_mono_toggled, |e, id| { let on = e.strips().iter().find(|s| s.uid == id as u32).map_or(false, |s| s.mono); e.set_mono(id as u32, !on) });
    act!(on_route_toggled, |e, id, bus| {
        let cur = e.input_buses(id as u32).ok_or("Ese input no tiene audio.".to_string())?;
        e.set_route(id as u32, bus as u32, cur & (1 << bus) == 0)
    });
    act!(on_listen_toggled, |e| { let on = !e.master_listen(); e.set_listen(on); Ok(()) });
    act!(on_audio_switch, |e, id| { let on = e.video_audio_switches().iter().find(|x| x.0 == id as u32).map_or(true, |x| x.1); e.set_input_audio_enabled(id as u32, !on) });
    // el volumen no reconstruye la lista: si no, el control se soltaria a mitad del arrastre
    ui.on_volume_changed({
        let (weak, engine) = (ui.as_weak(), Rc::downgrade(engine));
        move |id, v| {
            let (Some(ui), Some(engine)) = (weak.upgrade(), engine.upgrade()) else { return };
            let r = engine.borrow_mut().set_input_volume(id as u32, v as f64);
            ui.set_message(r.err().unwrap_or_default().into());
        }
    });
    ui.on_master_volume_changed({
        let engine = Rc::downgrade(engine);
        move |v| {
            if let Some(e) = engine.upgrade() {
                e.borrow_mut().set_master_volume(v as f64);
            }
        }
    });
    // ---- filtros del input elegido ----
    let ftypes: Rc<RefCell<Vec<String>>> = Rc::default();
    let sel = |ui: &MainWindow| -> Option<(u32, usize)> { (ui.get_filter_input() >= 0 && ui.get_selected_filter() >= 0).then(|| (ui.get_filter_input() as u32, ui.get_selected_filter() as usize)) };
    ui.on_open_filters({
        let (weak, engine, ftypes) = (ui.as_weak(), Rc::downgrade(engine), ftypes.clone());
        move |id| {
            let (Some(ui), Some(engine)) = (weak.upgrade(), engine.upgrade()) else { return };
            let e = engine.borrow();
            match e.filter_types(id as u32) {
                Ok(t) => {
                    *ftypes.borrow_mut() = t.iter().map(|x| x.0.clone()).collect();
                    ui.set_filter_types(ModelRc::new(VecModel::from(t.iter().map(|x| slint::SharedString::from(x.1.as_str())).collect::<Vec<_>>())));
                    ui.set_filter_input_name(e.model().input(id as u32).map_or("".into(), |i| i.name.clone().into()));
                    ui.set_selected_filter(-1);
                    ui.set_filter_input(id);
                    ui.set_message("".into());
                }
                Err(m) => ui.set_message(m.into()),
            }
            refresh(&ui, &e);
        }
    });
    ui.on_close_filters({
        let weak = ui.as_weak();
        move || {
            if let Some(ui) = weak.upgrade() {
                ui.set_filter_input(-1);
            }
        }
    });
    ui.on_filter_select({
        let (weak, engine) = (ui.as_weak(), Rc::downgrade(engine));
        move |i| {
            if let (Some(ui), Some(engine)) = (weak.upgrade(), engine.upgrade()) {
                ui.set_selected_filter(i);
                refresh(&ui, &engine.borrow());
            }
        }
    });
    macro_rules! filter_act {
        ($register:ident, |$e:ident, $ui:ident, $u:ident, $i:ident $(, $a:ident)*| $body:expr) => {{
            let (weak, engine, ftypes) = (ui.as_weak(), Rc::downgrade(engine), ftypes.clone());
            ui.$register(move |$($a),*| {
                let (Some($ui), Some(engine)) = (weak.upgrade(), engine.upgrade()) else { return };
                let _ = &ftypes;
                let r: Result<(), String> = (|| {
                    let ($u, $i) = sel(&$ui).ok_or("Elige un filtro de la lista.".to_string())?;
                    let $e = &mut *engine.borrow_mut();
                    $body
                })();
                $ui.set_message(r.err().unwrap_or_default().into());
                refresh(&$ui, &engine.borrow());
            });
        }};
    }
    filter_act!(on_filter_remove, |e, ui, u, i| { e.remove_filter(u, i)?; ui.set_selected_filter(-1); Ok(()) });
    filter_act!(on_filter_up, |e, ui, u, i| { e.move_filter(u, i, -1)?; ui.set_selected_filter((i as i32 - 1).max(0)); Ok(()) });
    filter_act!(on_filter_down, |e, ui, u, i| { e.move_filter(u, i, 1)?; ui.set_selected_filter(i as i32 + 1); Ok(()) });
    filter_act!(on_filter_toggle, |e, ui, u, i| { let on = e.list_filters(u).get(i).map_or(true, |f| f.enabled); e.set_filter_enabled(u, i, !on) });
    filter_act!(on_filter_apply, |e, ui, u, i, text| e.update_filter(u, i, text.as_str()));
    ui.on_filter_add({
        let (weak, engine, ftypes) = (ui.as_weak(), Rc::downgrade(engine), ftypes.clone());
        move |idx| {
            let (Some(ui), Some(engine)) = (weak.upgrade(), engine.upgrade()) else { return };
            let r = (|| {
                let kind = ftypes.borrow().get(idx as usize).cloned().ok_or("Elige un tipo de filtro.".to_string())?;
                engine.borrow_mut().add_filter(ui.get_filter_input() as u32, &kind, None)
            })();
            ui.set_message(r.err().unwrap_or_default().into());
            refresh(&ui, &engine.borrow());
        }
    });
    let keys = type_keys.clone();
    act!(on_add_input, |e, idx, value| {
        let key = keys.get(idx as usize).ok_or("Elige un tipo de input".to_string())?;
        e.add_input_value(key, value.as_str()).map(|_| ())
    });
}

fn ensure(ok: bool, what: &str) -> Result<(), String> {
    if ok { Ok(()) } else { Err(what.to_string()) }
}

/// Diagnostico de CI: llama a los mismos callbacks que los botones y comprueba el estado REAL del motor.
fn selftest(ui: &MainWindow, engine: &Eng, keys: &[String]) -> Result<(), String> {
    let n0 = ui.get_scenes().row_count();
    ui.invoke_new_scene();
    ui.invoke_dup_scene();
    ensure(ui.get_scenes().row_count() == n0 + 2, "escenas nueva y copia")?;
    // atajos: Enter corta la escena en Vista previa a En vivo; Ctrl+1 (Overlay, no migrado) avisa sin fingir
    let other = (0..ui.get_scenes().row_count()).filter_map(|i| ui.get_scenes().row_data(i)).find(|r| !r.text.contains("[EN VIVO]")).ok_or("sin otra escena")?;
    ui.invoke_scene_clicked(other.id);
    ui.invoke_key("\n".into(), false, false, false);
    ensure(engine.borrow().model().program == Some(other.id as u32), "Enter no corto a En vivo")?;
    ui.invoke_key("1".into(), true, false, false);
    ensure(ui.get_message().contains("aún no está migrada"), "Ctrl+1 debe avisar que Overlay no esta migrado")?;
    let mic = keys.iter().position(|k| k == "mic").ok_or("no hay tipo mic")?;
    ui.invoke_add_input(mic as i32, "".into());
    ensure(ui.get_message().is_empty(), &format!("agregar mic: {}", ui.get_message()))?;
    let id = ui.get_strips().row_data(0).ok_or("el input de audio no llego al mezclador")?.id;
    let uid = id as u32;
    ui.invoke_mute_toggled(id);
    ensure(engine.borrow().input_muted(uid), "silenciar")?;
    ui.invoke_volume_changed(id, 0.3);
    ensure(engine.borrow().input_volume(uid).map_or(false, |v| (v - 0.3).abs() < 1e-6), "volumen")?;
    ui.invoke_route_toggled(id, 1);
    ensure(engine.borrow().input_buses(uid) == Some(0b011), "bus A")?;
    ui.invoke_mono_toggled(id);
    ensure(engine.borrow().engine_audio_state(uid).map_or(false, |s| s.2), "mono")?;
    ui.invoke_open_filters(id);
    ensure(ui.get_filter_input() == id && ui.get_filter_types().row_count() > 0, "abrir filtros")?;
    ui.invoke_filter_add(0);
    ensure(ui.get_filters().row_count() == 1, &format!("agregar filtro: {}", ui.get_message()))?;
    ui.invoke_filter_select(0);
    ui.invoke_filter_remove();
    ensure(ui.get_filters().row_count() == 0, "quitar filtro")?;
    ui.invoke_close_filters();
    // grabar y transmitir desde los botones
    ui.invoke_toggle_stream();
    ensure(ui.get_message().starts_with("Falta la clave") && !engine.borrow().streaming(), &format!("transmitir sin clave: {}", ui.get_message()))?;
    ui.invoke_toggle_record();
    ensure(engine.borrow().recording(), &format!("grabar: {}", ui.get_message()))?;
    let file = engine.borrow().rec_path().map(|p| p.to_path_buf()).ok_or("sin ruta de grabacion")?;
    std::thread::sleep(std::time::Duration::from_millis(1500));
    ui.invoke_toggle_record();
    ensure(!engine.borrow().recording(), "detener grabacion")?;
    ensure(std::fs::metadata(&file).map_or(false, |m| m.len() > 1000), "archivo de grabacion vacio")?;
    let _ = std::fs::remove_file(&file);
    ui.invoke_input_remove(id);
    ensure(ui.get_strips().row_count() == 0, "quitar input")?;
    Ok(())
}

fn clock(secs: Option<u64>) -> String {
    secs.map_or(String::new(), |s| format!("{:02}:{:02}", s / 60, s % 60))
}

/// Guarda configuracion y proyecto de forma atomica en la carpeta de esta app (no toca la de Python).
fn save_now(e: &Engine) -> Result<(), String> {
    config::save(&config::config_path(), e.config(), &e.export_project()).map_err(|m| format!("No se pudo guardar: {m}"))
}
