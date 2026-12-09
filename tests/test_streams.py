import unittest

from core.streams import normalize_url, stream_settings


class Streams(unittest.TestCase):
    def test_urls(self):
        self.assertEqual(normalize_url("srt", "host:9000"), "srt://host:9000")
        self.assertEqual(normalize_url("srt_listen", "srt://0.0.0.0:9000"), "srt://0.0.0.0:9000?mode=listener")
        self.assertEqual(normalize_url("srt_listen", "srt://0.0.0.0:9000?latency=200"), "srt://0.0.0.0:9000?latency=200&mode=listener")
        self.assertEqual(normalize_url("srt", "srt://h:1?mode=caller"), "srt://h:1?mode=caller")
        self.assertEqual(normalize_url("other", "udp://@:1234"), "udp://@:1234")
        self.assertEqual(normalize_url("srt", ""), "")

    def test_settings(self):
        s = stream_settings("rtsp_tcp", "cam/stream", 4, False)
        self.assertEqual((s["input"], s["ffmpeg_options"], s["buffering_mb"]), ("rtsp://cam/stream", "rtsp_transport=tcp", 4))
        self.assertFalse(s["is_local_file"])
        low = stream_settings("srt", "srt://h:1", 8, True)
        self.assertEqual((low["buffering_mb"], low["ffmpeg_options"]), (1, "fflags=nobuffer"))


if __name__ == "__main__":
    unittest.main()
