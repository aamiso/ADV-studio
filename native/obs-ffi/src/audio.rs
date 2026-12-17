//! Medidores de nivel. libobs llama a estas funciones desde su hilo de audio; aqui solo se guarda el pico en un
//! atomico, asi que la interfaz lo lee sin bloquear nada (ni el audio ni la ventana).
use crate::{AsSourcePtr, Obs, Result, Source};
use std::ffi::c_void;
use std::sync::atomic::{AtomicU32, AtomicU64, Ordering};
use std::sync::Arc;

/// struct audio_data de libobs (planos de f32; solo los primeros son validos).
#[repr(C)]
pub struct AudioData {
    data: [*mut u8; 8],
    frames: u32,
    timestamp: u64,
}

pub(crate) type AudioCaptureFn = unsafe extern "C" fn(*mut c_void, *mut c_void, *const AudioData, bool);
pub(crate) type RawAudioFn = unsafe extern "C" fn(*mut c_void, usize, *mut AudioData);

#[derive(Default)]
struct Shared {
    peak: AtomicU32, // bits de f32 >= 0: el orden de los bits coincide con el del numero
    calls: AtomicU64,
}

impl Shared {
    fn push(&self, p: f32) {
        self.calls.fetch_add(1, Ordering::Relaxed);
        self.peak.fetch_max(p.to_bits(), Ordering::Relaxed);
    }
}

/// Pico absoluto de los primeros `planes` planos.
unsafe fn peak_of(d: &AudioData, planes: usize) -> f32 {
    let mut pk = 0f32;
    for p in d.data.iter().take(planes) {
        if p.is_null() {
            continue;
        }
        let s = std::slice::from_raw_parts(*p as *const f32, d.frames as usize);
        pk = s.iter().fold(pk, |m, v| m.max(v.abs()));
    }
    pk
}

unsafe extern "C" fn source_cb(param: *mut c_void, src: *mut c_void, d: *const AudioData, _muted: bool) {
    let (Some(sh), Some(d)) = (unsafe { (param as *const Shared).as_ref() }, unsafe { d.as_ref() }) else { return };
    if d.frames == 0 {
        return;
    }
    // speaker_layout >= 2 (estereo): dos planos validos; sin resolver, solo el primero
    let layout = if src.is_null() { 0 } else { sh_layout(src) };
    sh.push(unsafe { peak_of(d, if layout >= 2 { 2 } else { 1 }) });
}

// El puntero de la API no llega al callback; se guarda por proceso la funcion de layout (misma obs.dll).
static LAYOUT_FN: std::sync::OnceLock<unsafe extern "C" fn(*mut c_void) -> i32> = std::sync::OnceLock::new();
fn sh_layout(src: *mut c_void) -> i32 {
    LAYOUT_FN.get().map_or(0, |f| unsafe { f(src) })
}

unsafe extern "C" fn raw_cb(param: *mut c_void, _mix: usize, d: *mut AudioData) {
    let (Some(sh), Some(d)) = (unsafe { (param as *const Shared).as_ref() }, unsafe { d.as_ref() }) else { return };
    if d.frames > 0 {
        sh.push(unsafe { peak_of(d, 2) });
    }
}

/// Pico (lineal, 0..1+) de lo que entrega una fuente de audio, antes del volumen.
pub struct LevelTap {
    obs: Obs,
    src: *mut c_void,
    shared: *const Shared, // Arc::into_raw: vive hasta soltar el tap
}

impl LevelTap {
    pub fn attach(obs: &Obs, source: &Source) -> Result<LevelTap> {
        let _ = LAYOUT_FN.set(obs.api().source_speaker_layout);
        let shared = Arc::into_raw(Arc::new(Shared::default()));
        let src = source.source_ptr();
        unsafe { (obs.api().source_add_audio_cb)(src, source_cb, shared as *mut c_void) };
        Ok(LevelTap { obs: obs.clone(), src, shared })
    }
    /// Pico desde la ultima lectura (y lo reinicia).
    pub fn read(&self) -> f32 {
        f32::from_bits(unsafe { &*self.shared }.peak.swap(0, Ordering::Relaxed))
    }
    pub fn calls(&self) -> u64 {
        unsafe { &*self.shared }.calls.load(Ordering::Relaxed)
    }
}

impl Drop for LevelTap {
    fn drop(&mut self) {
        // al volver, libobs ya no esta ejecutando el callback
        unsafe { (self.obs.api().source_remove_audio_cb)(self.src, source_cb, self.shared as *mut c_void) };
        drop(unsafe { Arc::from_raw(self.shared) });
    }
}

/// Pico de una mezcla (pista) final de libobs: lo que realmente se graba y transmite.
pub struct MixTap {
    obs: Obs,
    mix: usize,
    shared: *const Shared,
}

impl MixTap {
    pub fn attach(obs: &Obs, mix: usize) -> MixTap {
        let shared = Arc::into_raw(Arc::new(Shared::default()));
        unsafe { (obs.api().add_raw_audio_cb)(mix, std::ptr::null(), raw_cb, shared as *mut c_void) };
        MixTap { obs: obs.clone(), mix, shared }
    }
    pub fn read(&self) -> f32 {
        f32::from_bits(unsafe { &*self.shared }.peak.swap(0, Ordering::Relaxed))
    }
    pub fn calls(&self) -> u64 {
        unsafe { &*self.shared }.calls.load(Ordering::Relaxed)
    }
}

impl Drop for MixTap {
    fn drop(&mut self) {
        unsafe { (self.obs.api().remove_raw_audio_cb)(self.mix, raw_cb, self.shared as *mut c_void) };
        drop(unsafe { Arc::from_raw(self.shared) });
    }
}
