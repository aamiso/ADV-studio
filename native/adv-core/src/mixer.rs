//! Reglas puras del mezclador (sin libobs). Mismos calculos que audio.py de la version Python.

pub const FLOOR_DB: f32 = -100.0;
/// libobs tiene 6 mezclas (pistas) de audio.
pub const AUDIO_BUSES: u32 = 6;
/// Las tres que usa la app: mezcla 1 (Master), 2 (A) y 3 (B).
pub const BUS_NAMES: [&str; 3] = ["M", "A", "B"];
/// Cada fuente nueva va solo al Master.
pub const ROUTE_DEFAULT: u32 = 0b001;

/// Enciende o apaga un bus en la mascara de mezclas de una fuente.
pub fn set_route(mask: u32, bus: u32, on: bool) -> u32 {
    if on { mask | (1 << bus) } else { mask & !(1 << bus) }
}

/// Se limita a las 6 pistas de libobs.
pub fn clamp_mask(mask: u32) -> u32 {
    mask & ((1 << AUDIO_BUSES) - 1)
}

/// ¿Se oye este canal por los audifonos? Con algun Solo activo suena solo lo que tiene Solo.
pub fn monitor_wants(any_solo: bool, solo: bool, listen: bool, goes_out: bool, muted: bool) -> bool {
    if any_solo { solo } else { listen && goes_out && !muted }
}

pub fn db_of(peak: f32) -> f32 {
    if peak > 1e-5 { 20.0 * peak.log10() } else { FLOOR_DB }
}

/// Nivel despues del volumen (ganancia lineal). Con ganancia 0 (silenciado) no hay nivel.
pub fn post_fader(db: f32, gain: f32) -> f32 {
    if gain <= 0.0 || db <= FLOOR_DB { FLOOR_DB } else { (db + 20.0 * gain.log10()).max(FLOOR_DB) }
}

/// Volumen del canal: silenciado = 0 (asi no se cuela por la transicion), si no volumen x master.
pub fn gain_of(vol: f64, master: f64, muted: bool) -> f32 {
    if muted { 0.0 } else { (vol * master) as f32 }
}

/// Medidor de la interfaz: sube de golpe y baja `fall` dB por lectura (para que se vea y no parpadee).
pub fn decay(prev: f32, now: f32, fall: f32) -> f32 {
    now.max(prev - fall).max(FLOOR_DB)
}

/// db -> 0..1 para dibujar la barra (de -60 dB a 0 dB).
pub fn meter_fraction(db: f32) -> f32 {
    ((db + 60.0) / 60.0).clamp(0.0, 1.0)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rutas_a_buses() {
        assert_eq!(set_route(ROUTE_DEFAULT, 1, true), 0b011);
        assert_eq!(set_route(0b011, 0, false), 0b010);
        assert_eq!(clamp_mask(0xFFFF), 0b111111);
    }

    #[test]
    fn monitoreo_con_solo_y_escuchar() {
        assert!(monitor_wants(true, true, false, false, true)); // con solo, manda el solo
        assert!(!monitor_wants(true, false, true, true, false));
        assert!(monitor_wants(false, false, true, true, false));
        assert!(!monitor_wants(false, false, true, true, true)); // silenciado no se oye
        assert!(!monitor_wants(false, false, true, false, false)); // lo que no sale no se oye
        assert!(!monitor_wants(false, false, false, true, false));
    }

    #[test]
    fn niveles_en_db() {
        assert_eq!(db_of(0.0), FLOOR_DB);
        assert!((db_of(1.0)).abs() < 1e-6);
        assert!((db_of(0.5) + 6.0206).abs() < 1e-3);
        assert_eq!(post_fader(-10.0, 0.0), FLOOR_DB);
        assert!((post_fader(-10.0, 0.5) + 16.0206).abs() < 1e-3);
        assert_eq!(post_fader(FLOOR_DB, 1.0), FLOOR_DB);
    }

    #[test]
    fn volumen_y_silencio() {
        assert_eq!(gain_of(0.8, 0.5, false), 0.4);
        assert_eq!(gain_of(0.8, 0.5, true), 0.0);
    }

    #[test]
    fn barra_del_medidor() {
        assert_eq!(decay(-10.0, -50.0, 3.0), -13.0);
        assert_eq!(decay(-10.0, -5.0, 3.0), -5.0);
        assert_eq!(decay(FLOOR_DB, FLOOR_DB, 3.0), FLOOR_DB);
        assert_eq!(meter_fraction(0.0), 1.0);
        assert_eq!(meter_fraction(-100.0), 0.0);
        assert!((meter_fraction(-30.0) - 0.5).abs() < 1e-6);
    }
}
