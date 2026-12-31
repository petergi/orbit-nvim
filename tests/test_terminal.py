"""Exercise Orbit's real terminal UI with disposable profiles and a fake editor."""

import contextlib
import fcntl
import json
import os
import pty
import select
import shutil
import struct
import tempfile
import termios
import time
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "bin" / "orbit"


def resize(fd, columns, rows):
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, columns, 0, 0))


@contextlib.contextmanager
def terminal(env, *args, columns=80, rows=24):
    """The menu needs a controlling terminal for raw input, size and escape sequences."""
    pid, fd = pty.fork()
    if not pid:
        try:
            os.chdir(env["HOME"])
            resize(0, columns, rows)
            os.execve(str(CLI), [str(CLI), *args], env)
        finally:
            os._exit(127)

    data = b""

    def wait_for(text):
        nonlocal data
        needle = text.encode()
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and needle not in data:
            if not select.select([fd], [], [], 0.1)[0]:
                continue
            try:
                piece = os.read(fd, 8192)
            except OSError:
                break
            if not piece:
                break
            data += piece
        if needle not in data:
            raise AssertionError(f"Missing {text!r} in {data[-600:]!r}")
        data = data.partition(needle)[2]

    try:
        yield fd, wait_for
    finally:
        os.close(fd)
        os.waitpid(pid, 0)


@unittest.skipUnless(shutil.which("zsh"), "interactive picker requires Zsh")
class PickerTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory(prefix="orbit terminal ")
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.state = self.home / "state"
        self.env = {
            "HOME": home.name,
            "XDG_STATE_HOME": str(self.state),
            "PATH": home.name + os.pathsep + os.environ["PATH"],
            "LANG": "en_US.UTF-8",
            "TERM": "xterm-256color",
            "NO_COLOR": "1",
        }
        editor = self.home / "nvim"
        editor.write_text("""#!/bin/sh
printf 'Launched <%s>\\n' "$NVIM_APPNAME"
printf 'Arg <%s>\\n' "$@"
""")
        editor.chmod(0o755)
        profile = self.home / ".config" / "astro"
        profile.mkdir(parents=True)
        (profile / "init.lua").write_text("error('preview must never execute a profile')")

    def test_picker(self):
        self.env.pop("NO_COLOR")
        with terminal(self.env, "pick", "file with spaces", "$(touch nope)") as (fd, seen):
            seen("Profiles")
            os.write(fd, b"i")
            seen("Catalogue")
            os.write(fd, b"q")
            seen("Profiles")
            os.write(fd, b"/astro")
            seen("/ astro▏")
            os.write(fd, b"\r")
            seen("\x1b[?25h\x1b[?1049l")
            seen("Launched <astro>")
            seen("Arg <file with spaces>")
            seen("Arg <$(touch nope)>")
        self.assertFalse((self.home / "nope").exists())

    def test_wide_profile_preview_and_compact_resize(self):
        for folder in ("lazy/first", "lazy/second", "mason/packages/gopls"):
            (self.home / ".local/share/astro" / folder).mkdir(parents=True)
        with terminal(self.env, columns=100, rows=14) as (fd, seen):
            seen("│  Original  ·  Default")
            os.write(fd, b"j")
            seen("│  Mason tools   1")
            # Height alone can force the compact layout, even on a wide display.
            resize(fd, 100, 13)
            seen("discovered  ·  2 plugins  ·  1 tool")
            os.write(fd, b"/astr")
            seen("/ astr▏")
            resize(fd, 120, 24)
            seen("│  Plugins       2")
            os.write(fd, b"z")
            seen("No matches")
            os.write(fd, b"\x7f")
            seen("│  astro")
            os.write(fd, b"\x1b")
            seen("│  Original  ·  Default")
            os.write(fd, b"q")
            seen("\x1b[?25h\x1b[?1049l")
        self.assertFalse(self.state.exists())

    def test_wide_catalogue_navigation_and_narrow_preview(self):
        with terminal(self.env, columns=120) as (fd, seen):
            seen("Profiles")
            os.write(fd, b"i")
            seen("│  github.com/AstroNvim/template")
            os.write(fd, b"\x1b[B")
            seen("│  github.com/nvim-lua/kickstart.nvim")
            resize(fd, 80, 24)
            seen("│ github.com/nvim-lua/kickstart.nvim")
            os.write(fd, b"q")
            seen("Profiles")
            os.write(fd, b"q")
            seen("\x1b[?25h\x1b[?1049l")
        self.assertFalse(self.state.exists())

    def test_default_and_project_keys(self):
        registry = self.state / "orbit-nvim" / "orbit.json"
        with terminal(self.env) as (fd, seen):
            seen("Profiles")
            os.write(fd, b"j ")
            seen("\x1b[?1049l")
            seen("astro")
        self.assertEqual(json.loads(registry.read_text())["default"], "astro")
        with terminal(self.env) as (fd, seen):
            seen("★ astro")
            os.write(fd, b"jp")
            seen("\x1b[?1049l")
            seen("Updated project preference")
        self.assertEqual(json.loads(registry.read_text())["projects"], {str(self.home.resolve()): "nvim"})

    def test_clean_session(self):
        with terminal(self.env, "pick", "example.txt") as (fd, seen):
            seen("Profiles")
            os.write(fd, b"jj\r")
            seen("Launched <>")
            seen("Arg <--clean>")
            seen("Arg <example.txt>")
