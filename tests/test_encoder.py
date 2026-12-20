import unittest

from core.outputs import video_encoder_plan


class EncoderPlanTest(unittest.TestCase):
    def test_por_defecto_es_x264_veryfast_como_antes(self):
        plan = video_encoder_plan({}, {"obs_x264", "obs_nvenc_h264_tex"})
        self.assertEqual([e for e, _ in plan], ["obs_x264"])
        self.assertEqual(plan[0][1], {"rate_control": "CBR", "bitrate": 4000, "keyint_sec": 2, "profile": "high", "preset": "veryfast"})

    def test_gpu_primero_y_x264_de_respaldo(self):
        plan = video_encoder_plan({"video_encoder": "gpu"}, {"obs_x264", "obs_nvenc_h264_tex", "h264_texture_amf"})
        self.assertEqual([e for e, _ in plan], ["obs_nvenc_h264_tex", "h264_texture_amf", "obs_x264"])

    def test_gpu_sin_tarjeta_usa_x264(self):
        plan = video_encoder_plan({"video_encoder": "gpu"}, {"obs_x264"})
        self.assertEqual([e for e, _ in plan], ["obs_x264"])

    def test_preset_invalido_vuelve_a_veryfast_y_el_rapido_se_respeta(self):
        self.assertEqual(video_encoder_plan({"x264_preset": "placebo"}, {"obs_x264"})[0][1]["preset"], "veryfast")
        self.assertEqual(video_encoder_plan({"x264_preset": "ultrafast"}, {"obs_x264"})[0][1]["preset"], "ultrafast")


if __name__ == "__main__":
    unittest.main()
