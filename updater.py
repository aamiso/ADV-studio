"""Actualización del launcher: baja la versión nueva de GitHub, la comprueba y la instala encima de la actual.

Reglas de seguridad: solo se descarga desde los releases de este repositorio, por https, y el archivo debe coincidir con la
huella SHA-256 que GitHub publica para cada archivo del release. Si algo no cuadra no se instala nada.
La instalación la hace un script aparte (.cmd) cuando el launcher y ADV Studio ya se cerraron, porque Windows no deja
sobrescribir un programa que está abierto."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

REPO = "aamiso/ADV-studio"
ASSET = "ADV-Launcher-windows.zip"
ALLOWED = f"https://github.com/{REPO}/releases/download/"
LAUNCHER_EXE = "ADV-Launcher.exe"
STUDIO_EXE = "ADV-Transmiter-Studio.exe"
MAX_BYTES = 1_500_000_000  # tope de descarga: un archivo mucho más grande que el programa no es el programa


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


def extract(zip_path: Path, dest: Path) -> Path:
    """Descomprime en `dest` y devuelve la carpeta que contiene ADV-Launcher.exe (en la raíz o dentro de una sola carpeta)."""
    dest = dest.resolve()
    try:
        with zipfile.ZipFile(zip_path) as z:
            for n in z.namelist():
                target = (dest / n).resolve()
                if dest != target and dest not in target.parents:  # nombres con ../ escaparían de la carpeta
                    raise UpdateError("El archivo de actualización trae rutas no permitidas.")
            z.extractall(dest)
    except zipfile.BadZipFile as ex:
        raise UpdateError("El archivo de actualización está dañado.") from ex
    for root in (dest, *[p for p in dest.iterdir() if p.is_dir()]):
        if (root / LAUNCHER_EXE).is_file():
            return root
    raise UpdateError(f"El archivo de actualización no trae {LAUNCHER_EXE}.")


def script_text(src: Path, dst: Path, pid: int, tmp: Path) -> str:
    """Script de Windows: espera a que se cierren el launcher y ADV Studio, copia lo nuevo encima y vuelve a abrir el launcher.
    robocopy /E copia sin borrar: nada que el usuario tenga dentro de la carpeta (por ejemplo log.txt) se pierde."""
    return f"""@echo off
setlocal
:espera
tasklist /FI "PID eq {pid}" 2>NUL | find "{pid}" >NUL
if not errorlevel 1 (
  timeout /t 1 /nobreak >NUL
  goto espera
)
tasklist /FI "IMAGENAME eq {STUDIO_EXE}" 2>NUL | find /I "{STUDIO_EXE}" >NUL
if not errorlevel 1 (
  timeout /t 2 /nobreak >NUL
  goto espera
)
robocopy "{src}" "{dst}" /E /R:10 /W:2 /NFL /NDL /NJH /NJS /NP >NUL
if errorlevel 8 echo La actualizacion no pudo copiar todos los archivos. > "{dst}\\actualizacion_fallida.txt"
start "" "{dst}\\{LAUNCHER_EXE}"
cd /d "%TEMP%"
rmdir /S /Q "{tmp}" >NUL 2>&1
"""


def install_dir(exe: Path | None = None) -> Path | None:
    """Carpeta donde está instalado el launcher si se puede escribir en ella (instalado, no en desarrollo)."""
    if not getattr(sys, "frozen", False):
        return None
    d = (exe or Path(sys.executable)).parent
    return d if (d / LAUNCHER_EXE).is_file() and os.access(d, os.W_OK) else None


def start_install(src: Path, dst: Path, tmp: Path) -> None:
    """Deja el script listo y lo lanza aparte. Después el launcher debe cerrarse."""
    script = tmp / "actualizar.cmd"
    script.write_text(script_text(src, dst, os.getpid(), tmp), encoding="utf-8")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) \
        | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(["cmd", "/c", str(script)], creationflags=flags, close_fds=True, cwd=str(tmp))


def prepare(url: str, sha256: str, size: int, progress: Callable[[float], None] | None = None) -> tuple[Path, Path]:
    """Descarga, comprueba y descomprime. Devuelve (carpeta con lo nuevo, carpeta temporal a borrar al final)."""
    tmp = Path(tempfile.mkdtemp(prefix="adv-update-"))
    try:
        z = tmp / ASSET
        download(url, z, sha256, size, progress)
        src = extract(z, tmp / "nuevo")
        z.unlink(missing_ok=True)
        return src, tmp
    except Exception:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        raise
