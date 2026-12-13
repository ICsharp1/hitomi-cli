"""Run with the project's Python and FFmpeg on PATH. No Internet access needed."""
import contextlib
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import hitomi_cli as cli


class SettingsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name) / "settings.json"
        self.enterContext(patch.object(cli, "CONFIG", self.config))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def test_playlists_enabled_by_default_with_single_item_opt_out(self):
        url = "https://www.youtube.com/watch?v=jNQXAC9IVRw&list=PLexample"
        args = cli.video_args(cli.DEFAULTS, url)
        self.assertIn("--yes-playlist", args)
        self.assertNotIn("--playlist-items", args)
        single = cli.video_args(cli.DEFAULTS | {"playlist": "off"}, url)
        self.assertIn("--no-playlist", single)
        self.assertEqual(single[single.index("--playlist-items") + 1], "1")

    def test_modes_follow_defaults_and_overrides_do_not_leak(self):
        self.assertEqual(cli.main(["--add-mode", "Music", "--format", "mp3"]), 0)
        self.assertEqual(cli.main(["--set", "quality", "720", "--set", "playlist", "off"]), 0)
        self.assertEqual(cli.main(["--mode", "music", "--set", "format", "m4a"]), 0)
        url = "https://example.org/video.mp4?a=1&b=2"
        with patch.object(cli, "download", return_value=0) as run:
            for args, fmt in [(["--mode", "music", "--format", "wav"], "wav"),
                              (["--mode", "music"], "m4a"), ([], "mp4")]:
                self.assertEqual(cli.main(["-d", url, *args]), 0)
                run.assert_called_with(cli.DEFAULTS | {"format": fmt, "playlist": "off", "quality": "720p"}, url)
        self.assertEqual(cli.main(["--reset"]), 0)
        self.assertEqual(cli.read_settings(), ({}, {"music": {"format": "m4a"}}))
        self.assertEqual(cli.main(["--remove-mode", "music"]), 0)
        self.assertEqual(cli.read_settings(), ({}, {}))

    def test_invalid_changes_leave_previous_config_intact(self):
        self.assertEqual(cli.main(["--add-mode", "hd", "--quality", "720p"]), 0)
        saved = self.config.read_bytes()
        for args in [["--add-mode", "hd", "--format", "wav"],
                     ["--set", "format", "mp3", "--set", "quality", "bad"],
                     ["--mode", "none", "--download", "https://example.org"],
                     ["--download", "file:///c:/private.txt"]]:
            self.assertNotEqual(cli.main(args), 0)
            self.assertEqual(self.config.read_bytes(), saved)

    def test_site_selection(self):
        for url, engine in [("https://youtu.be/jNQXAC9IVRw", "video"),
                            ("https://imgur.com/a/abcd123", "gallery"),
                            ("https://example.org/file.png?name=1", "gallery"),
                            ("https://example.org/file.mp4", "video")]:
            self.assertEqual(cli.select_engine(cli.parse_url(url), url, cli.DEFAULTS), engine)

    def test_desktop_handoff(self):
        url = "https://example.org/?a=1&b=2"
        with patch.object(subprocess, "Popen") as popen:
            cli.download(cli.DEFAULTS | {"engine": "hitomi", "hitomi-path": "test.exe"}, url)
            popen.assert_called_once_with(["test.exe", url, "--no-admin", "--tray"], cwd=Path("."))

    def test_corrupt_config_preserved(self):
        self.config.write_text("{", encoding="utf8")
        self.assertNotEqual(cli.main(["--set", "format", "mp3"]), 0)
        self.assertEqual(self.config.read_bytes(), b"{")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


class DownloadTests(unittest.TestCase):
    def test_real_downloads(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        out = root / "test downloads"
        env = dict(os.environ, APPDATA=str(root), NO_PROXY="localhost,127.0.0.1")
        command = [sys.executable, str(Path(cli.__file__).resolve())]

        def invoke(*args):
            result = subprocess.run([*command, *args], cwd=root, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45)
            self.assertEqual(result.returncode, 0, result.stdout.decode(errors="replace"))

        def probe(path):
            result = subprocess.check_output(["ffprobe", "-v", "error", "-of", "json",
                                              "-show_streams", str(path)])
            return json.loads(result)["streams"]

        server = ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(root)))
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        origin = f"http://127.0.0.1:{server.server_port}"
        master = "#EXTM3U\n"
        for w, h in [(1280, 720), (1920, 1080), (2560, 1440)]:
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i",
                            f"color=size={w}x{h}:rate=5", "-f", "lavfi", "-i", "sine",
                            "-t", "1", "-c:v", "libx264", "-preset", "ultrafast",
                            "-c:a", "aac", "-f", "hls", f"{h}.m3u8"], cwd=root, check=True)
            master += f"#EXT-X-STREAM-INF:BANDWIDTH={h*1000},RESOLUTION={w}x{h}\n{h}.m3u8\n"
        (root / "master.m3u8").write_text(master, encoding="ascii")
        url = origin + "/master.m3u8?one=1&two=2"
        invoke("--set", "folder", str(out))
        invoke("--add-mode", "music", "--format", "mp3")
        invoke("--download", url)
        video, = out.glob("*.mp4")
        self.assertEqual({s["codec_type"]: s.get("height") for s in probe(video)},
                         {"video": 1080, "audio": None})
        invoke("--download", url, "--mode", "music")
        audio, = out.glob("*.mp3")
        self.assertEqual([s["codec_name"] for s in probe(audio)], ["mp3"])
        self.assertTrue(video.exists(), "Audio conversion should preserve the previous download")
        invoke("--download", url, "--quality", "720")
        small, = (p for p in out.glob("*.mp4") if p != video)
        self.assertIn(720, [s.get("height") for s in probe(small)])
        self.assertIn(1080, [s.get("height") for s in probe(video)])
        (root / "audio.mp3").write_bytes(audio.read_bytes())
        invoke("-d", origin + "/audio.mp3", "--folder", str(out / "direct"))
        direct, = (out / "direct").glob("*.mp3")
        self.assertEqual(direct.read_bytes(), audio.read_bytes())
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=size=16x16",
                        "-frames:v", "1", "image.png"], cwd=root, check=True)
        invoke("-d", origin + "/image.png")
        self.assertEqual((root / "image.png").read_bytes(), (out / "image.png").read_bytes())


if __name__ == "__main__":
    unittest.main()
