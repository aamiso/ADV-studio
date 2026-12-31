"""Tipos de input, transiciones, constantes y la clase Input (sin dependencias de libobs)."""

from __future__ import annotations

from audio import FLOOR_DB
import logging

log = logging.getLogger("adv.engine")

# --------------------------------------------------------------------------
# Tipos de input que se pueden agregar
#   kinds: nombres internos de libobs, en orden de preferencia
# --------------------------------------------------------------------------
INPUT_TYPES: dict[str, dict] = {
    "camera": dict(label="Cámara o capturadora de video", kinds=["dshow_input"],
                   video=True, base="Cámara"),
    "screen": dict(label="Captura de pantalla", kinds=["monitor_capture", "display_capture"],
                   video=True, base="Pantalla"),
    "image": dict(label="Imagen", kinds=["image_source"], video=True, base="Imagen"),
    "video": dict(label="Video", kinds=["ffmpeg_source"], video=True, base="Video"),
    "stream": dict(label="Stream / SRT", kinds=["ffmpeg_source"], video=True, base="Stream"),
    "text": dict(label="Título o texto",
                 kinds=["text_gdiplus_v3", "text_gdiplus_v2", "text_gdiplus"],
                 video=True, base="Título"),
    "mic": dict(label="Entrada de audio (micrófono)", kinds=["wasapi_input_capture"],
                video=False, base="Micrófono"),
    "wifi": dict(label="Audio por WiFi (consola, VBAN)", kinds=["adv_vban_input"],
                 video=False, base="Audio WiFi"),
    "desktop_audio": dict(label="Audio de la computadora", kinds=["wasapi_output_capture"],
                          video=False, base="Audio PC"),
}

# clave, nombre en pantalla, id interno de libobs
TRANSITIONS = [
    ("cut", "Corte", "cut_transition"),
    ("fade", "Fundido", "fade_transition"),
    ("swipe", "Barrido", "swipe_transition"),
    ("slide", "Deslizar", "slide_transition"),
    ("fade_black", "Fundido a negro", "fade_to_color_transition"),
]
TRANSITION_BY_KEY = {k: (n, i) for k, n, i in TRANSITIONS}

MAX_AUDIO_INPUTS = 32  # canales de salida 1..32 (libobs tiene 64)
N_OVERLAYS = 8
TOOL_INPUT_NAMES = ("Biblia (texto)", "Subtítulos (texto)", "Título (texto)", "Voz (texto)", "Título (fondo)", "Biblia (imagen)")  # los usan las herramientas
OVERLAY_CHANNEL0 = 40  # canales de video 40..47 (encima del en vivo), lejos de los de audio


def parse_resolution(text: str) -> tuple[int, int]:
    try:
        w, h = text.lower().split("x")
        return int(w), int(h)
    except Exception:
        return 1280, 720


class Input:
    """Un input de la lista (cámara, imagen, micrófono...)."""

    @property
    def tool(self) -> bool:
        """Texto interno de Biblia, títulos o subtítulos: no se muestra como una fuente más."""
        if self.type_key == "text":
            return self.name in TOOL_INPUT_NAMES[:4]
        return self.type_key in ("image", "video") and self.name in TOOL_INPUT_NAMES[4:]  # fondo del título, versículo

    def __init__(self, uid: int, type_key: str, name: str, source) -> None:
        self.uid = uid
        self.type_key = type_key
        self.name = name
        self.source = source
        self.scene = None
        self.scene_src = None
        self.item = None
        self.transform = {"pct": 100, "x": 0, "y": 0}
        self.filter_items = []
        self.has_audio = False       # la fuente puede producir audio
        self.audio_enabled = False   # el canal aparece y participa en el mezclador
        self.audio_buses_saved = None
        self.vol = 1.0   # volumen del canal (antes del master)
        self.meter = None          # VolumeMeter de libobs, solo para comparar en el log
        self.tap = None            # medidor propio (audio.LevelTap)
        self.net = None            # receptor de red (solo inputs de audio por WiFi)
        self.vm_calls = 0
        self.vm_db = FLOOR_DB
        self.gain = 1.0            # volumen efectivo (canal x master, 0 si está silenciado)
        self.buses = None          # máscara de mezclas de audio (bit 0 = Master, 1 = A, 2 = B)
        self.solo = False
        self.mono = False
        self.channel: int | None = None
        self.level_db = FLOOR_DB   # nivel después del volumen, lo actualiza poll_levels()

    @property
    def is_video(self) -> bool:
        return bool(INPUT_TYPES[self.type_key]["video"])

    @property
    def is_audio(self) -> bool:
        return not self.is_video

    @property
    def scene_ptr(self):
        return self.scene_src._ptr if self.scene_src is not None else None
