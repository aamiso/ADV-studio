//! Encoders, servicio y salidas de libobs (grabar y transmitir). Cada objeto suelta su referencia al caerse.
//! Orden de cierre que debe respetar quien los use: primero la `Output`, despues encoders y servicio.
use crate::{Obs, Result, Settings};
use std::ffi::{c_void, CStr, CString};
use std::ptr::null_mut;

fn cstr(s: &str) -> Result<CString> {
    CString::new(s).map_err(|_| format!("texto con byte nulo: {s:?}"))
}

fn opt(s: Option<&Settings>) -> *mut c_void {
    s.map_or(null_mut(), |s| s.raw())
}

pub struct VideoEncoder {
    obs: Obs,
    ptr: *mut c_void,
}

impl VideoEncoder {
    pub fn create(obs: &Obs, id: &str, name: &str, settings: &Settings) -> Result<VideoEncoder> {
        let a = obs.api();
        let p = unsafe { (a.video_encoder_create)(cstr(id)?.as_ptr(), cstr(name)?.as_ptr(), opt(Some(settings)), null_mut()) };
        if p.is_null() {
            return Err(format!("libobs no pudo crear el encoder de video '{id}'"));
        }
        unsafe { (a.encoder_set_video)(p, (a.get_video)()) };
        Ok(VideoEncoder { obs: obs.clone(), ptr: p })
    }
}

impl Drop for VideoEncoder {
    fn drop(&mut self) {
        unsafe { (self.obs.api().encoder_release)(self.ptr) }
    }
}

pub struct AudioEncoder {
    obs: Obs,
    ptr: *mut c_void,
}

impl AudioEncoder {
    /// `mixer`: pista de audio que codifica (0 = Master, 1 = A, 2 = B).
    pub fn create(obs: &Obs, id: &str, name: &str, settings: &Settings, mixer: usize) -> Result<AudioEncoder> {
        let a = obs.api();
        let p = unsafe { (a.audio_encoder_create)(cstr(id)?.as_ptr(), cstr(name)?.as_ptr(), opt(Some(settings)), mixer, null_mut()) };
        if p.is_null() {
            return Err(format!("libobs no pudo crear el encoder de audio '{id}'"));
        }
        unsafe { (a.encoder_set_audio)(p, (a.get_audio)()) };
        Ok(AudioEncoder { obs: obs.clone(), ptr: p })
    }
}

impl Drop for AudioEncoder {
    fn drop(&mut self) {
        unsafe { (self.obs.api().encoder_release)(self.ptr) }
    }
}

pub struct Service {
    obs: Obs,
    ptr: *mut c_void,
}

impl Service {
    pub fn create(obs: &Obs, id: &str, name: &str, settings: &Settings) -> Result<Service> {
        let p = unsafe { (obs.api().service_create)(cstr(id)?.as_ptr(), cstr(name)?.as_ptr(), opt(Some(settings)), null_mut()) };
        if p.is_null() {
            return Err(format!("libobs no pudo crear el servicio '{id}'"));
        }
        Ok(Service { obs: obs.clone(), ptr: p })
    }
}

impl Drop for Service {
    fn drop(&mut self) {
        unsafe { (self.obs.api().service_release)(self.ptr) }
    }
}

pub struct Output {
    obs: Obs,
    ptr: *mut c_void,
}

impl Output {
    pub fn create(obs: &Obs, id: &str, name: &str, settings: Option<&Settings>) -> Result<Output> {
        let p = unsafe { (obs.api().output_create)(cstr(id)?.as_ptr(), cstr(name)?.as_ptr(), opt(settings), null_mut()) };
        if p.is_null() {
            return Err(format!("libobs no pudo crear la salida '{id}'"));
        }
        Ok(Output { obs: obs.clone(), ptr: p })
    }
    pub fn set_video_encoder(&self, e: &VideoEncoder) {
        unsafe { (self.obs.api().output_set_video_encoder)(self.ptr, e.ptr) }
    }
    pub fn set_audio_encoder(&self, e: &AudioEncoder) {
        unsafe { (self.obs.api().output_set_audio_encoder)(self.ptr, e.ptr, 0) }
    }
    pub fn set_service(&self, s: &Service) {
        unsafe { (self.obs.api().output_set_service)(self.ptr, s.ptr) }
    }
    pub fn set_reconnect(&self, retries: i32, secs: i32) {
        unsafe { (self.obs.api().output_set_reconnect)(self.ptr, retries, secs) }
    }
    /// Err con el motivo de libobs si no pudo empezar.
    pub fn start(&self) -> Result<()> {
        if unsafe { (self.obs.api().output_start)(self.ptr) } {
            Ok(())
        } else {
            Err(self.last_error().unwrap_or_else(|| "libobs no dio el motivo".into()))
        }
    }
    pub fn active(&self) -> bool {
        unsafe { (self.obs.api().output_active)(self.ptr) }
    }
    /// Pide parar y espera hasta `timeout_ms`; si no para, la fuerza. true si termino sin forzar.
    pub fn stop(&self, timeout_ms: u64) -> bool {
        unsafe { (self.obs.api().output_stop)(self.ptr) };
        let t = std::time::Instant::now();
        while self.active() {
            if t.elapsed().as_millis() as u64 > timeout_ms {
                unsafe { (self.obs.api().output_force_stop)(self.ptr) };
                return false;
            }
            std::thread::sleep(std::time::Duration::from_millis(50));
        }
        true
    }
    pub fn last_error(&self) -> Option<String> {
        let p = unsafe { (self.obs.api().output_last_error)(self.ptr) };
        (!p.is_null()).then(|| unsafe { CStr::from_ptr(p) }.to_string_lossy().into_owned()).filter(|s| !s.is_empty())
    }
    pub fn frames_dropped(&self) -> i32 {
        unsafe { (self.obs.api().output_frames_dropped)(self.ptr) }
    }
    pub fn total_bytes(&self) -> u64 {
        unsafe { (self.obs.api().output_total_bytes)(self.ptr) }
    }
    pub fn congestion(&self) -> f64 {
        unsafe { (self.obs.api().output_congestion)(self.ptr) }
    }
    pub fn reconnecting(&self) -> bool {
        unsafe { (self.obs.api().output_reconnecting)(self.ptr) }
    }
}

impl Drop for Output {
    fn drop(&mut self) {
        if self.active() {
            self.stop(5000);
        }
        unsafe { (self.obs.api().output_release)(self.ptr) }
    }
}
