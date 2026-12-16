// Estructura y ventana principal. Todavia NO hay motor: ni libobs, ni escenas, ni salida.
// Lo unico "vivo" es lo que sale de aqui (version, estado del motor = no conectado).
slint::include_modules!();

mod core;

fn main() -> Result<(), slint::PlatformError> {
    let ui = MainWindow::new()?;
    let estado = core::EngineStatus::detect();
    ui.set_engine_text(estado.text().into());
    ui.set_engine_ok(estado.connected());
    ui.set_app_version(core::VERSION.into());
    ui.run()
}
