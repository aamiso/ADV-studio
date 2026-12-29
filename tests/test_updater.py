import hashlib
import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

import updater

SHA = "a" * 64


def release(**asset):
    a = {"name": updater.ASSET, "browser_download_url": updater.ALLOWED + "v1.2.0/" + updater.ASSET,
         "digest": "sha256:" + SHA, "size": 1000}
    a.update(asset)
    return {"tag_name": "v1.2.0", "assets": [a]}


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def make_zip(path: Path, names: dict) -> None:
    with zipfile.ZipFile(path, "w") as z:
        for n, data in names.items():
            z.writestr(n, data)


class PickTest(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(updater.pick_asset(release()), (updater.ALLOWED + "v1.2.0/" + updater.ASSET, SHA, 1000))

    def test_rechaza_lo_dudoso(self):
        self.assertIsNone(updater.pick_asset({"assets": []}))  # el release aún no tiene el archivo
        self.assertIsNone(updater.pick_asset(release(browser_download_url="https://malo.example/x.zip")))
        self.assertIsNone(updater.pick_asset(release(browser_download_url=updater.ALLOWED.replace("https", "http") + "x")))
        self.assertIsNone(updater.pick_asset(release(digest=None)))  # sin huella no se instala
        self.assertIsNone(updater.pick_asset(release(digest="sha256:123")))
        self.assertIsNone(updater.pick_asset(release(size=updater.MAX_BYTES + 1)))
        self.assertIsNone(updater.pick_asset(release(name="otro.zip")))


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def run_dl(self, data: bytes, sha: str, size: int, url=updater.ALLOWED + "v1/x.zip"):
        prog = []
        dest = self.tmp / "x.zip"
        updater.download(url, dest, sha, size, prog.append, opener=lambda req, timeout: Resp(data))
        return dest, prog

    def test_ok_y_progreso(self):
        data = os.urandom(3 << 20)
        dest, prog = self.run_dl(data, hashlib.sha256(data).hexdigest(), len(data))
        self.assertEqual(dest.read_bytes(), data)
        self.assertEqual(prog[-1], 1.0)

    def test_huella_distinta_borra_el_archivo(self):
        with self.assertRaises(updater.UpdateError):
            self.run_dl(b"hola", SHA, 4)
        self.assertFalse((self.tmp / "x.zip").exists())

    def test_mas_grande_de_lo_esperado(self):
        with self.assertRaises(updater.UpdateError):
            self.run_dl(b"x" * 5000, SHA, 100)
        self.assertFalse((self.tmp / "x.zip").exists())

    def test_enlace_ajeno(self):
        with self.assertRaises(updater.UpdateError):
            self.run_dl(b"", SHA, 0, url="https://malo.example/x.zip")


class ExtractTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_raiz_y_carpeta_unica(self):
        make_zip(self.tmp / "a.zip", {updater.LAUNCHER_EXE: "x", "_internal/d.dll": "y"})
        self.assertEqual(updater.extract(self.tmp / "a.zip", self.tmp / "a"), (self.tmp / "a").resolve())
        make_zip(self.tmp / "b.zip", {"ADV-Launcher/" + updater.LAUNCHER_EXE: "x"})
        self.assertEqual(updater.extract(self.tmp / "b.zip", self.tmp / "b").name, "ADV-Launcher")

    def test_ruta_que_escapa(self):
        make_zip(self.tmp / "c.zip", {"../fuera.txt": "x", updater.LAUNCHER_EXE: "x"})
        with self.assertRaises(updater.UpdateError):
            updater.extract(self.tmp / "c.zip", self.tmp / "c")
        self.assertFalse((self.tmp / "fuera.txt").exists())

    def test_sin_launcher_o_dañado(self):
        make_zip(self.tmp / "d.zip", {"otro.txt": "x"})
        with self.assertRaises(updater.UpdateError):
            updater.extract(self.tmp / "d.zip", self.tmp / "d")
        (self.tmp / "e.zip").write_bytes(b"no es zip")
        with self.assertRaises(updater.UpdateError):
            updater.extract(self.tmp / "e.zip", self.tmp / "e")


class ScriptTest(unittest.TestCase):
    def test_script(self):
        t = updater.script_text(Path("C:/n"), Path("C:/Programas/ADV"), 4321, Path("C:/tmp/u"))
        self.assertIn('PID eq 4321', t)
        self.assertIn(updater.STUDIO_EXE, t)  # espera también a ADV Studio
        self.assertIn(f'robocopy "{Path("C:/n")}" "{Path("C:/Programas/ADV")}" /E', t)  # en Windows las barras son \\
        self.assertNotIn("/MIR", t)  # nunca borra lo que ya hay en la carpeta
        self.assertLess(t.index("robocopy"), t.index("start"))

    def test_en_desarrollo_no_hay_carpeta_de_instalacion(self):
        self.assertIsNone(updater.install_dir())


if __name__ == "__main__":
    unittest.main()
