"""Exercise the user-facing installer and shell helpers in disposable homes."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class LauncherTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory(prefix="Orbit launcher ")
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.link = self.home / ".local/bin/orbit"
        self.env = {
            "HOME": str(self.home),
            "PATH": f"{self.link.parent}{os.pathsep}{os.environ['PATH']}",
        }

    def run_cli(self, *args, check=True):
        return subprocess.run(
            args,
            cwd=self.home,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
            check=check,
        )

    def test_install_and_retry(self):
        installer = ROOT / "bin/install"
        self.run_cli(installer, "--dry-run")
        self.assertEqual(list(self.home.iterdir()), [])
        self.run_cli(installer)
        self.assertTrue(self.link.is_symlink())
        self.assertTrue(self.link.samefile(ROOT / "bin/orbit"))
        self.run_cli(installer)
        version = (ROOT / "VERSION").read_text().strip()
        self.assertIn(version, self.run_cli(self.link, "--version").stdout)
        self.assertFalse((self.home / ".config").exists())
        self.assertFalse((self.home / ".zshrc").exists())

    def test_refuse_existing_destinations(self):
        self.link.parent.mkdir(parents=True)
        self.link.symlink_to("missing")
        self.assertNotEqual(self.run_cli(ROOT / "bin/install", check=False).returncode, 0)
        self.assertEqual(os.readlink(self.link), "missing")
        self.link.unlink()
        self.link.write_text("mine")
        self.assertNotEqual(self.run_cli(ROOT / "bin/install", check=False).returncode, 0)
        self.assertEqual(self.link.read_text(), "mine")

    @unittest.skipUnless(shutil.which("zsh"), "Requires Zsh")
    def test_shell_routing_is_optional_and_preserves_arguments(self):
        self.link.parent.mkdir(parents=True)
        for program in ("nvim", "orbit"):
            path = self.link.parent / program
            path.write_text('#!/bin/sh\nprintf "%s\\n" "${0##*/}" "$@"\n')
            path.chmod(0o755)

        def run_shell(command):
            return self.run_cli(
                "zsh",
                "-f",
                "-c",
                'source "$1"; ' + command,
                "zsh",
                ROOT / "shell/orbit.zsh",
            ).stdout.splitlines()

        self.assertEqual(run_shell('nvim "a b"'), ["nvim", "a b"])
        self.assertEqual(run_shell('nvims "a b"'), ["orbit", "pick", "a b"])
        self.env["ORBIT_ROUTE_NVIM"] = "1"
        self.assertEqual(run_shell('nvim "a b"'), ["orbit", "launch", "@default", "a b"])
        self.env["NVIM_APPNAME"] = "manual"
        self.assertEqual(run_shell('nvim "a b"'), ["nvim", "a b"])
        self.env.pop("NVIM_APPNAME")
        self.link.unlink()
        self.assertEqual(run_shell('nvim "a b"'), ["nvim", "a b"])
