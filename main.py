"""
ADV Transmiter Studio - Prueba 1
================================
Abre una ventana con la vista previa de una cámara en vivo.

Usa el motor de OBS (libobs) a través de pylibobs, sin necesitar OBS instalado.
Todo lo que pasa se guarda en el archivo log.txt (al lado del .exe), para que
si algo falla podamos ver exactamente qué ocurrió.
"""

from __future__ import annotations

import logging
import sys
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import messagebox, ttk

# Carpeta donde vive el programa (al lado del .exe cuando está empaquetado)
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).parent
else:
    APP_DIR = Path(__file__).parent

LOG_FILE = APP_DIR / "log.txt"
logging.basicConfig(
    filename=str(LOG_FILE),
    filemode="w",
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
    encoding="utf-8",
)
log = logging.getLogger("adv")


def _excepthook(exc_type, exc, tb):
    log.error("Error no controlado:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))


sys.excepthook = _excepthook

CANVAS_W, CANVAS_H, FPS = 1280, 720, 30
CAMERA_KIND = "dshow_input"  # cámaras y capturadoras de video en Windows


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.obs = None
        self.scene = None
        self.display = None
        self.camera_source = None
        self.camera_item = None
        self.camera_ids: dict[str, str] = {}

        root.title("ADV Transmiter Studio - Prueba 1")
        root.geometry("1100x700")
        root.minsize(700, 450)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        # Vista previa
        self.preview = tk.Frame(root, bg="#0a0a0a", highlightthickness=0)
        self.preview.grid(row=0, column=0, sticky="nsew", padx=6, pady=6)
        self.preview.bind("<Configure>", self._on_resize)

        # Barra de abajo
        bar = ttk.Frame(root, padding=6)
        bar.grid(row=1, column=0, sticky="ew")
        ttk.Label(bar, text="Cámara:").pack(side="left")
        self.cam_var = tk.StringVar()
        self.cam_combo = ttk.Combobox(bar, textvariable=self.cam_var, state="readonly", width=50)
        self.cam_combo.pack(side="left", padx=6)
        self.cam_combo.bind("<<ComboboxSelected>>", self._on_camera_selected)
        ttk.Button(bar, text="Actualizar lista", command=self._refresh_cameras).pack(side="left")

        self.status = tk.StringVar(value="Iniciando el motor...")
        ttk.Label(root, textvariable=self.status, relief="sunken", padding=(6, 2)).grid(
            row=2, column=0, sticky="ew"
        )

        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.after(100, self._init_obs)

    # ------------------------------------------------------------------
    def _init_obs(self) -> None:
        try:
            log.info("Importando pylibobs...")
            from pylibobs import (
                BoundsType, Display, OBSContext, Scene,
                render_main_texture_letterboxed,
            )
            from pylibobs._ffi import get_lib

            self._BoundsType = BoundsType
            self._get_lib = get_lib

            log.info("Iniciando libobs...")
            self.obs = OBSContext(locale="es-ES")
            self.obs.startup()
            self.obs.set_video(CANVAS_W, CANVAS_H, fps_num=FPS)
            self.obs.set_audio()
            self.obs.load_modules()
            if self.obs.failed_modules:
                log.warning("Módulos que no cargaron: %s", self.obs.failed_modules)
            log.info("libobs versión %s", self.obs.version)

            self.scene = Scene.create("Escena 1")
            get_lib().obs_set_output_source(0, self.scene.as_source()._ptr)

            # Vista previa dentro de la ventana
            self.root.update_idletasks()
            hwnd = int(self.preview.winfo_id())
            w = max(self.preview.winfo_width(), 100)
            h = max(self.preview.winfo_height(), 100)
            self.display = Display.from_window(hwnd, w, h)
            self.display.add_draw_callback(
                lambda cx, cy: render_main_texture_letterboxed(CANVAS_W, CANVAS_H, cx, cy)
            )

            self._refresh_cameras()
            self.status.set(f"Listo  |  motor {self.obs.version}  |  {CANVAS_W}x{CANVAS_H} a {FPS} fps")
        except Exception as exc:
            log.exception("Falló el inicio del motor")
            messagebox.showerror(
                "No se pudo iniciar el motor",
                f"{exc!r}\n\nRevisa el archivo log.txt que está junto al programa.",
            )
            self.root.destroy()

    # ------------------------------------------------------------------
    def _refresh_cameras(self) -> None:
        """Pregunta al motor qué cámaras / capturadoras hay conectadas."""
        try:
            from pylibobs import Properties

            props = Properties.from_source_id(CAMERA_KIND)
            prop = props.get("video_device_id")
            self.camera_ids = {}
            if prop is not None:
                for item in prop.items:
                    if isinstance(item.value, str) and item.value and not item.disabled:
                        self.camera_ids[item.name] = item.value
            names = list(self.camera_ids.keys())
            self.cam_combo["values"] = names
            log.info("Cámaras encontradas: %s", names)
            if not names:
                self.status.set("No se encontraron cámaras. Conecta una y pulsa 'Actualizar lista'.")
            elif not self.cam_var.get():
                self.cam_combo.current(0)
                self._on_camera_selected()
        except Exception:
            log.exception("Error buscando cámaras")
            self.status.set("Error buscando cámaras (mira log.txt)")

    def _on_camera_selected(self, _event=None) -> None:
        name = self.cam_var.get()
        device_id = self.camera_ids.get(name)
        if not device_id or self.scene is None:
            return
        try:
            from pylibobs import Source

            log.info("Usando cámara: %s (%s)", name, device_id)
            if self.camera_source is None:
                self.camera_source = Source.create(CAMERA_KIND, "Camara", {"video_device_id": device_id})
                self.camera_item = self.scene.add(self.camera_source)
                # Ajustar la cámara para que llene el lienzo sin deformarse
                self.camera_item.bounds_type = int(self._BoundsType.SCALE_INNER)
                self.camera_item.bounds = (float(CANVAS_W), float(CANVAS_H))
            else:
                self.camera_source.update({"video_device_id": device_id})
            self.status.set(f"Cámara activa: {name}")
        except Exception:
            log.exception("Error al activar la cámara")
            self.status.set("Error al activar la cámara (mira log.txt)")

    # ------------------------------------------------------------------
    def _on_resize(self, ev) -> None:
        if self.display is not None:
            try:
                self.display.resize(max(ev.width, 1), max(ev.height, 1))
            except Exception:
                pass

    def _on_close(self) -> None:
        log.info("Cerrando...")
        try:
            from pylibobs._ffi import ffi

            self._get_lib().obs_set_output_source(0, ffi.NULL)
        except Exception:
            pass
        self.root.destroy()


def main() -> None:
    log.info("Arrancando. Python %s", sys.version)
    root = tk.Tk()
    App(root)
    root.mainloop()
    log.info("Programa cerrado normalmente")


if __name__ == "__main__":
    main()
