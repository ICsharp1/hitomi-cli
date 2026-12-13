"""Exercise the PowerShell dependency installer without installing system packages."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(os.name == "nt", "Windows installer")
class InstallerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.bin = Path(temp.name)
        self.log = self.bin / "packages.txt"
        self.winget = self.bin / "winget.cmd"
        self.winget.write_text(
            '@echo off\n'
            'echo %*>> packages.txt\n'
            'if "%3"=="Gyan.FFmpeg" (\n'
            '  echo @echo ffmpeg version 8 > ffmpeg.cmd\n'
            '  echo @echo ffprobe version 8 > ffprobe.cmd\n'
            ')\n'
            'if "%3"=="OpenJS.NodeJS.LTS" echo @echo v24.0.0 > node.cmd\n'
            'exit /b 0\n', encoding="ascii")

    def check_tools(self, success=True):
        shell = shutil.which("pwsh") or shutil.which("powershell")
        script = Path(__file__).resolve().with_name("install-tools.ps1")
        env = dict(os.environ, PATH=str(self.bin))
        proc = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-File", str(script)],
                              env=env, cwd=self.bin, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=30)
        output = proc.stdout.decode(errors="replace")
        self.assertEqual(proc.returncode == 0, success, output)
        return output

    def test_clean_install_then_no_reinstall(self):
        self.check_tools()
        self.check_tools()
        self.assertEqual(self.log.read_text().splitlines(), [
            "install --id Gyan.FFmpeg --exact --source winget",
            "install --id OpenJS.NodeJS.LTS --exact --source winget",
        ])

    def test_missing_probe_existing_older_node(self):
        (self.bin / "ffmpeg.cmd").write_text("@echo ffmpeg version 8\n")
        (self.bin / "node.cmd").write_text("@echo v20.0.0\n")
        self.assertIn("Node.js 22", self.check_tools())
        self.assertEqual(self.log.read_text().splitlines(),
                         ["install --id Gyan.FFmpeg --exact --source winget"])

    def test_missing_winget(self):
        self.winget.unlink()
        self.assertIn("App Installer", self.check_tools(success=False))

    def test_install_failure(self):
        self.winget.write_text("@exit /b 17\n")
        self.assertIn("exit 17", self.check_tools(success=False))
