"""Reversible configuration removal, including interrupted saves and competing paths."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "bin/orbit"


class RemovalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="Orbit removal ")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        self.config = self.home / "cfg"
        self.live = self.config / "lab"
        self.registry = self.home / "state/orbit-nvim/orbit.json"
        self.env = {
            "HOME": str(self.home),
            "PATH": str(self.home) + os.pathsep + os.environ["PATH"],
            "XDG_CONFIG_HOME": str(self.config),
            "XDG_DATA_HOME": str(self.home / "data"),
            "XDG_STATE_HOME": str(self.home / "state"),
            "XDG_CACHE_HOME": str(self.home / "cache"),
        }
        for name in ("nvim", "apogee", "other"):
            source = self.config / name
            source.mkdir(parents=True)
            (source / "init.lua").write_text("error('do not execute')")
        self.cli("clone", "nvim", "lab", "--yes")

    def cli(self, *args, fail=False, command=(CLI,)):
        result = subprocess.run(
            [*command, *args],
            cwd=self.home,
            check=False,
            env=self.env,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=10,
        )
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(result.returncode != 0, fail, (args, result.stderr))
        return result.stdout.strip()

    def archive(self):
        self.cli("remove", "lab", "--yes")
        ident, name = self.cli("removed").split()
        self.assertEqual(name, "lab")
        return ident, self.config / (".orbit-removed-" + ident)

    def test_preview_preferences_and_runtime_directories(self):
        self.cli("default", "lab")
        self.cli("project", "lab")
        before = self.registry.read_bytes()
        keeper = self.live / "edited.lua"
        keeper.write_text("after cloning")
        inode = keeper.stat().st_ino
        for root in ("data", "cache", "state"):
            folder = self.home / root / "lab"
            folder.mkdir(parents=True)
            (folder / "keep").touch()
        plan = self.cli("remove", "lab", "--dry-run")
        self.assertIn(str(self.live), plan)
        self.assertIn("global default", plan)
        self.assertIn(str(self.home), plan)
        self.cli("remove", "lab", fail=True)
        self.cli("remove", "lab", "--dry-run", "--yes", fail=True)
        self.assertEqual(self.registry.read_bytes(), before)
        self.assertEqual(self.cli("removed"), "")
        ident, hidden = self.archive()
        self.assertFalse(self.live.exists())
        self.assertEqual((hidden / "edited.lua").stat().st_ino, inode)
        self.assertEqual(self.cli("default"), "nvim")
        self.assertEqual(json.loads(self.registry.read_text())["projects"], {})
        for root in ("data", "cache", "state"):
            self.assertTrue((self.home / root / "lab/keep").is_file())
        archived = self.registry.read_bytes()
        self.cli("recover", ident, "--dry-run")
        self.cli("recover", ident, fail=True)
        self.cli("recover", "../outside", "--yes", fail=True)
        self.assertEqual(self.registry.read_bytes(), archived)
        self.cli("recover", ident, "--yes")
        self.assertEqual(keeper.read_text(), "after cloning")
        self.assertEqual(self.cli("default"), "lab")
        self.assertEqual(json.loads(self.registry.read_text())["projects"], {str(self.home): "lab"})
        self.assertEqual(self.cli("removed"), "")
        self.assertFalse(hidden.exists())

    def test_recover_respects_newer_preferences_and_occupied_paths(self):
        self.cli("default", "lab")
        self.cli("project", "lab")
        ident, hidden = self.archive()
        self.cli("default", "nvim")  # Explicitly keep the fallback.
        self.cli("project", "other")
        self.cli("clone", "nvim", "lab", "--yes", fail=True)
        self.cli("register", "lab", sys.executable, fail=True)
        self.live.mkdir()
        self.cli("recover", ident, "--yes", fail=True)
        self.assertTrue(hidden.is_dir())
        self.assertEqual(list(self.live.iterdir()), [])
        self.live.rename(self.home / "unrelated")
        self.cli("recover", ident, "--yes")
        self.assertEqual(self.cli("default"), "nvim")
        self.assertEqual(json.loads(self.registry.read_text())["projects"], {str(self.home): "other"})

    def test_refuse_reserved_custom_untracked_active_and_replaced_paths(self):
        self.cli("register", "custom", sys.executable)
        for name in ("nvim", "apogee", "orbit-nvim", "custom", "other", "../outside"):
            self.cli("remove", name, "--yes", fail=True)
        self.env["NVIM_APPNAME"] = "lab"
        self.cli("remove", "lab", "--yes", fail=True)
        self.env.pop("NVIM_APPNAME")
        self.live.rename(self.home / "original")
        self.live.mkdir()
        (self.live / "init.lua").touch()
        self.cli("remove", "lab", "--yes", fail=True)
        self.live.rename(self.home / "replacement")
        self.live.symlink_to(self.home / "original")
        self.cli("remove", "lab", "--yes", fail=True)
        self.assertTrue(self.live.is_symlink())
        self.assertEqual(self.cli("removed"), "")

    def test_refuse_links_shared_files_and_overlapping_roots(self):
        alias = self.config / "alias"
        alias.symlink_to(self.live)
        self.cli("remove", "lab", "--yes", fail=True)
        alias.rename(self.home / "alias")
        alias.mkdir()
        linked_init = alias / "init.lua"
        linked_init.symlink_to(self.live / "init.lua")
        self.cli("remove", "lab", "--yes", fail=True)
        alias.rename(self.home / "linked-profile")
        self.env["XDG_CACHE_HOME"] = str(self.config)
        self.cli("remove", "lab", "--yes", fail=True)
        self.env["XDG_CACHE_HOME"] = str(self.home / "cache")
        (self.live / "link").symlink_to(self.home / "missing")
        self.cli("remove", "lab", "--yes", fail=True)
        (self.live / "link").rename(self.home / "link")
        os.link(self.live / "init.lua", self.home / "shared")
        self.cli("remove", "lab", "--yes", fail=True)
        self.assertTrue(self.live.is_dir())

    def test_archive_replacement_is_not_recoverable(self):
        ident, hidden = self.archive()
        hidden.rename(self.home / "moved")
        hidden.mkdir()
        (hidden / "init.lua").touch()
        self.cli("recover", ident, "--yes", fail=True)
        self.assertTrue(hidden.is_dir())
        self.assertFalse(self.live.exists())
        self.assertIn(ident, self.cli("removed"))

    def test_legacy_registry_cannot_claim_ownership(self):
        db = json.loads(self.registry.read_text())
        del db["profiles"]["lab"]["ownership"]
        self.registry.write_text(json.dumps(db))
        self.cli("remove", "lab", "--yes", fail=True)
        self.assertTrue(self.live.is_dir())

    def test_pending_swap_files_block_removal(self):
        swap = self.home / "state/lab/swap/%example.swp"
        swap.parent.mkdir(parents=True)
        swap.write_text("pending edits")
        self.cli("remove", "lab", "--yes", fail=True)
        self.assertEqual(swap.read_text(), "pending edits")
        self.assertTrue(self.live.exists())

    def test_running_editor_keeps_a_lock(self):
        editor = self.home / "nvim"
        editor.write_text('#!/bin/sh\ntouch "$HOME/ready"\nexec sleep 15\n')
        editor.chmod(0o700)
        process = subprocess.Popen([CLI, "launch", "lab"], cwd=self.home, env=self.env)
        try:
            deadline = time.monotonic() + 5
            while not (self.home / "ready").exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertTrue((self.home / "ready").exists())
            self.cli("remove", "lab", "--yes", fail=True)
        finally:
            process.terminate()
            process.wait(timeout=3)
        self.archive()

    def test_catalogue_can_be_recovered_after_an_interruption(self):
        git = self.home / "git"
        git.write_text("""#!/bin/sh
if [ "$3" = rev-parse ]; then echo aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; exit; fi
for folder do :; done
mkdir "$folder"
touch "$folder/init.vim"
""")
        git.chmod(0o700)
        self.cli("install", "astro", "--yes")
        self.cli("remove", "astro", "--yes")
        ident, _ = self.cli("removed").split()
        # Simulate an interruption after a move back but before the registry save.
        (self.config / (".orbit-removed-" + ident)).rename(self.config / "astro")
        self.cli("recover", ident, "--yes")
        self.assertEqual(json.loads(self.registry.read_text())["profiles"]["astro"]["commit"], "a" * 40)
        self.assertTrue((self.config / "astro/init.vim").is_file())

    def test_failed_move_or_registry_update_rolls_back(self):
        script = """
import sys
sys.path.insert(0,sys.argv[1])
import orbit, removal
def failed(*args):
    raise OSError('injected failure')
setattr(removal, sys.argv[2], failed)
try:
    orbit.main(sys.argv[3:])
except OSError as exc:
    if str(exc) == 'injected failure':
        sys.exit(1)
    raise
"""
        runner = (sys.executable, "-I", "-S", "-B", "-c", script, ROOT / "lib/manager")
        before = self.registry.read_bytes()
        self.cli("remove", "lab", "--yes", fail=True, command=(*runner, "_exclusive_rename"))
        self.assertEqual(self.registry.read_bytes(), before)
        self.assertTrue(self.live.is_dir())
        ident, hidden = self.archive()
        before = self.registry.read_bytes()
        self.cli("recover", ident, "--yes", fail=True, command=(*runner, "_save"))
        self.assertEqual(self.registry.read_bytes(), before)
        self.assertTrue(hidden.is_dir())
        self.assertFalse(self.live.exists())

    def test_case_conflict_does_not_strand_an_archive(self):
        self.cli("register", "LAB", "/bin/sh")
        self.cli("remove", "lab", "--yes", fail=True)
        self.assertTrue(self.live.is_dir())
        self.assertEqual(self.cli("removed"), "")
        self.cli("unregister", "LAB")
        self.archive()

    def test_snapshot_restore_renews_verified_ownership(self):
        snapshot = self.cli("backup", "lab", "--yes").splitlines()[-1]
        self.cli("restore", "lab", snapshot, "--yes")
        self.archive()

    def test_dangling_init_in_snapshot_does_not_replace_working_profile(self):
        init = self.live / "init.lua"
        init.rename(self.home / "outside")
        init.symlink_to(self.home / "outside")
        snapshot = self.cli("backup", "lab", "--yes").splitlines()[-1]
        init.rename(self.home / "old-link")
        (self.home / "outside").rename(init)
        init.write_text("still working")
        self.cli("restore", "lab", snapshot, "--yes", fail=True)
        self.assertEqual(init.read_text(), "still working")

    def test_interrupt_after_save_keeps_profile_reconnected(self):
        ident, hidden = self.archive()
        script = """
import sys
sys.path.insert(0,sys.argv[1])
import orbit, removal
def interrupt(db):
    orbit._save(db)
    raise KeyboardInterrupt
removal._save = interrupt
try:
    orbit.main(sys.argv[2:])
except KeyboardInterrupt:
    sys.exit(1)
"""
        runner = (sys.executable, "-I", "-S", "-B", "-c", script, ROOT / "lib/manager")
        self.cli("recover", ident, "--yes", fail=True, command=runner)
        self.assertTrue(self.live.is_dir())
        self.assertFalse(hidden.exists())
        self.assertEqual(self.cli("removed"), "")
