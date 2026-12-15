import csv
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import bench
import resumen_bench


class BenchTests(unittest.TestCase):
    def test_familia_de_encoder(self):
        self.assertEqual(bench.family("obs_nvenc_h264_tex"), "nvenc")
        self.assertEqual(bench.family("obs_qsv11_v2"), "qsv")
        self.assertEqual(bench.family("h264_texture_amf"), "amf")
        self.assertEqual(bench.family("obs_x264"), "x264")
        self.assertEqual(bench.family("ffmpeg_aac"), "otro")

    def test_gpu_por_motor_y_proceso(self):
        items = [("pid_10_luid_0x0_0x1_phys_0_eng_0_engtype_3D", 12.0),
                 ("pid_10_luid_0x0_0x1_phys_0_eng_1_engtype_3D", 3.0),
                 ("pid_10_luid_0x0_0x1_phys_0_eng_2_engtype_VideoEncode", 7.0),
                 ("pid_99_luid_0x0_0x1_phys_0_eng_0_engtype_3D", 20.0),
                 ("pid_99_luid_0x0_0x1_phys_0_eng_5_engtype_Copy", 50.0)]
        r = bench.gpu_aggregate(items, 10)
        self.assertEqual((r["gpu_app_3d_pct"], r["gpu_app_enc_pct"]), (15.0, 7.0))
        self.assertEqual((r["gpu_total_3d_pct"], r["gpu_total_enc_pct"]), (35.0, 7.0))

    def test_memoria_gpu_por_proceso(self):
        items = [("pid_10_luid_0x0_0x1_phys_0", 2097152.0), ("pid_11_luid_0x0_0x1_phys_0", 999.0)]
        self.assertEqual(bench.sum_for_pid(items, 10), 2097152.0)

    def test_delta_nunca_negativo(self):
        self.assertEqual(bench.delta(10, None), 0)
        self.assertEqual(bench.delta(15, 10), 5)
        self.assertEqual(bench.delta(3, 10), 0)

    def test_columnas_sin_repetir(self):
        self.assertEqual(len(bench.COLUMNS), len(set(bench.COLUMNS)))

    def test_desactivada_por_defecto(self):
        self.assertFalse(bench.enabled({}))
        self.assertTrue(bench.enabled({"bench": True}))

    def test_resumen_de_sesion(self):
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=bench.COLUMNS)
        w.writeheader()
        for i, cpu in enumerate([10, 20, 30, 40]):
            w.writerow({"cpu_app_pct": cpu, "atrasados_nuevos": i})
        rows = list(csv.DictReader(io.StringIO(buf.getvalue())))
        r = resumen_bench.resumen(rows)
        self.assertEqual(r["cpu_app_pct"][0], 25.0)
        self.assertEqual(r["atrasados_nuevos"][0], 6)


if __name__ == "__main__":
    unittest.main()
