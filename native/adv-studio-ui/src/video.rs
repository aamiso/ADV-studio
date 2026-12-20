//! Puente entre los huecos de video de Slint y las pantallas de libobs (Vista previa y Program).
//! Rect = [x, y, ancho, alto] en pixeles fisicos.
pub type Rects = [[i32; 4]; 2];

#[cfg(windows)]
mod imp {
    use super::Rects;
    use crate::native_view::ChildWindow;
    use adv_core::{Display, DisplayMode, Engine};
    use std::rc::Rc;

    struct View {
        display: Rc<Display>, // primero: se destruye antes que su ventana
        window: ChildWindow,
    }

    pub struct VideoViews([View; 2]);

    impl VideoViews {
        pub fn new(parent: isize, engine: &mut Engine, rects: &Rects) -> Result<Self, String> {
            let mut mk = |r: [i32; 4], mode: DisplayMode| -> Result<View, String> {
                let window = ChildWindow::new(parent, r)?;
                let display = engine.create_display(window.handle(), r[2] as u32, r[3] as u32, mode)?;
                Ok(View { display, window })
            };
            Ok(VideoViews([mk(rects[0], DisplayMode::Source)?, mk(rects[1], DisplayMode::Main)?]))
        }

        pub fn sync(&mut self, rects: &Rects) {
            for (v, r) in self.0.iter_mut().zip(rects) {
                if v.window.set_rect(*r) {
                    v.display.resize(r[2] as u32, r[3] as u32);
                }
            }
        }

        pub fn draws(&self) -> [u32; 2] {
            [self.0[0].display.draws(), self.0[1].display.draws()]
        }

        /// true si Windows Y libobs tienen exactamente la geometria pedida (verificacion, no suposicion).
        pub fn matches(&self, rects: &Rects) -> bool {
            self.0.iter().zip(rects).all(|(v, r)| v.window.actual_rect() == *r && v.display.size() == (r[2] as u32, r[3] as u32))
        }
    }
}

#[cfg(not(windows))]
mod imp {
    use super::Rects;
    use adv_core::Engine;

    pub struct VideoViews;

    impl VideoViews {
        pub fn new(_: isize, _: &mut Engine, _: &Rects) -> Result<Self, String> {
            Err("el video nativo solo esta implementado en Windows".into())
        }
        pub fn sync(&mut self, _: &Rects) {}
        pub fn matches(&self, _: &Rects) -> bool {
            false
        }
        pub fn draws(&self) -> [u32; 2] {
            [0, 0]
        }
    }
}

pub use imp::VideoViews;
