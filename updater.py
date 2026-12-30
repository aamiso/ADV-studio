"""Actualización del launcher: baja la versión nueva de GitHub, la comprueba y la instala encima de la actual.

Reglas de seguridad: solo se descarga desde los releases de este repositorio, por https, y el archivo debe coincidir con la
huella SHA-256 que GitHub publica para cada archivo del release. Si algo no cuadra no se instala nada.
La instalación la hace el propio instalador, en silencio, mientras el launcher se cierra."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable

REPO = "aamiso/ADV-studio"
ASSET = "ADV-Studio-Setup.exe"
ALLOWED = f"https://github.com/{REPO}/releases/download/"
LAUNCHER_EXE = "ADV-Launcher.exe"
STUDIO_EXE = "ADV-Transmiter-Studio.exe"
MAX_BYTES = 1_500_000_000  # tope de descarga: un archivo mucho más grande que el programa no es el programa
LOG = Path(tempfile.gettempdir()) / "adv-actualizacion.log"  # lo que hizo el instalador, para revisar fallos


class UpdateError(Exception):
    """Mensaje pensado para mostrarlo tal cual al usuario."""


def pick_asset(release: dict) -> tuple[str, str, int] | None:
    """(enlace, sha256, tamaño) del archivo de actualización del release, o None si no está (todavía) o no es de fiar."""
    for a in release.get("assets", []):
        if a.get("name") != ASSET:
            continue
        url, digest, size = str(a.get("browser_download_url", "")), str(a.get("digest") or ""), int(a.get("size") or 0)
        if not url.startswith(ALLOWED) or not digest.startswith("sha256:") or len(digest) != 71 or not 0 < size <= MAX_BYTES:
            return None  # sin huella no se instala nada: no hay forma de saber que el archivo es el correcto
        return url, digest[7:].lower(), size
    return None


def fetch_release(timeout: float = 5.0) -> dict | None:
    """Último release publicado (el JSON de GitHub) o None sin internet."""
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                                     headers={"Accept": "application/vnd.github+json", "User-Agent": "ADV-Launcher"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except Exception:  # noqa: BLE001  sin internet, límite de GitHub, JSON raro
        return None


def download(url: str, dest: Path, sha256: str, size: int, progress: Callable[[float], None] | None = None,
             opener=urllib.request.urlopen) -> None:
    """Baja `url` a `dest` y comprueba la huella. Si no coincide se borra el archivo y se lanza UpdateError."""
    if not url.startswith(ALLOWED):
        raise UpdateError("El enlace de descarga no es de GitHub.")
    h, got = hashlib.sha256(), 0
    try:
        with opener(urllib.request.Request(url, headers={"User-Agent": "ADV-Launcher"}), timeout=30) as r, open(dest, "wb") as f:
            while chunk := r.read(1 << 20):
                got += len(chunk)
                if got > min(size, MAX_BYTES) + 1024:
                    raise UpdateError("El archivo es más grande de lo esperado.")
                h.update(chunk)
                f.write(chunk)
                if progress:
                    progress(min(1.0, got / max(size, 1)))
    except UpdateError:
        dest.unlink(missing_ok=True)
        raise
    except OSError as ex:
        dest.unlink(missing_ok=True)
        raise UpdateError(f"No se pudo descargar: {ex}") from ex
    if h.hexdigest() != sha256:
        dest.unlink(missing_ok=True)
        raise UpdateError("El archivo descargado no coincide con la huella publicada. No se instaló nada.")


def install_dir(exe: Path | None = None) -> Path | None:
    """Carpeta donde está instalado el launcher si se puede escribir en ella (instalado, no en desarrollo)."""
    if not getattr(sys, "frozen", False):
        return None
    d = (exe or Path(sys.executable)).parent
    return d if (d / LAUNCHER_EXE).is_file() and os.access(d, os.W_OK) else None


def install_command(setup: Path, dst: Path, log: Path) -> list[str]:
    """El instalador en modo silencioso: espera los archivos ocupados, copia encima y vuelve a abrir el launcher."""
    return [str(setup), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/FORCECLOSEAPPLICATIONS",
            f"/DIR={dst}", f"/LOG={log}"]


def studio_running() -> bool:
    """True si ADV Studio está abierto: actualizar lo cerraría a la fuerza, quizá en plena transmisión."""
    if os.name != "nt":
        return False
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {STUDIO_EXE}", "/NH"], capture_output=True, text=True,
                         errors="replace", creationflags=subprocess.CREATE_NO_WINDOW).stdout
    return STUDIO_EXE.lower() in out.lower()


def start_install(setup: Path, dst: Path) -> None:
    """Lanza el instalador aparte. Después el launcher debe cerrarse."""
    env = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}  # el launcher que se reabre arranca limpio
    subprocess.Popen(install_command(setup, dst, LOG), env=env, close_fds=True, cwd=str(setup.parent))


def prepare(url: str, sha256: str, size: int, progress: Callable[[float], None] | None = None) -> Path:
    """Descarga el instalador y comprueba su huella. Devuelve su ruta."""
    for old in Path(tempfile.gettempdir()).glob("adv-update-*"):  # instaladores de actualizaciones anteriores
        shutil.rmtree(old, ignore_errors=True)
    tmp = Path(tempfile.mkdtemp(prefix="adv-update-"))
    try:
        setup = tmp / ASSET
        download(url, setup, sha256, size, progress)
        return setup
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
