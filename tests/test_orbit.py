"""Exercise the standalone Orbit command in disposable homes, with no network access."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "bin" / "orbit"
NVIM = shutil.which("nvim")


class OrbitTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory(prefix="Orbit tests ")
        self.addCleanup(home.cleanup)
        self.home = Path(home.name).resolve()
        self.config = self.home / "cfg"
        self.state = self.home / "state"
        self.registry = self.state / "orbit-nvim" / "orbit.json"
        self.tools = self.home / "bin"
        self.tools.mkdir()
        self.env = {
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.config),
            "XDG_STATE_HOME": str(self.state),
            "XDG_DATA_HOME": str(self.home / "data"),
            "XDG_CACHE_HOME": str(self.home / "cache"),
            "XDG_CONFIG_DIRS": str(self.home / "system-config"),
            "XDG_DATA_DIRS": str(self.home / "system-data"),
            "PATH": str(self.tools) + os.pathsep + os.environ["PATH"],
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        self.git = self.tools / "git"
        self.git.write_text('#!/bin/sh\ntouch "$HOME/git-called"\nexit 1\n')
        self.git.chmod(0o755)
        self.editor = self.tools / "nvim"
        self.editor.write_text("""#!/usr/bin/env python3
import json, os, sys
print(json.dumps([os.getenv("NVIM_APPNAME"), os.path.basename(sys.argv[0]), *sys.argv[1:]]))
""")
        self.editor.chmod(0o755)
        self.minimal = self.profile("minimal")
        self.profile("nvim")

    def profile(self, name):
        folder = self.config / name
        folder.mkdir(parents=True)
        (folder / "init.lua").write_text("error('never source for discovery')")
        return folder

    def cli(self, *args, ok=True, cwd=None):
        result = subprocess.run(
            [str(CLI), *args],
            cwd=cwd or self.home,
            env=self.env,
            check=False,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=8,
        )
        self.assertNotIn("Traceback", result.stderr)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertGreater(result.returncode, 0, args)
        return result.stdout.strip()

    def launch(self, name, *args, cwd=None):
        return json.loads(self.cli("launch", name, *args, cwd=cwd))

    def test_discovery_and_dry_runs_are_read_only(self):
        for name in ("two words", "$(echo)", ".hidden"):
            self.profile(name)
        vimscript = self.config / "classic"
        vimscript.mkdir()
        (vimscript / "init.vim").write_text("throw 'do not source'")
        self.assertEqual(self.cli(), self.cli("list"))
        records = json.loads(self.cli("list", "--json"))
        self.assertEqual([x["name"] for x in records], ["nvim", "classic", "minimal"])
        self.assertTrue(records[0]["default"])
        self.assertFalse(records[2]["managed"])
        self.assertIn("LazyVim/starter", self.cli("catalogue"))
        self.assertIn("LazyVim/starter", self.cli("install", "lazyvim", "--dry-run"))
        self.assertIn("Dry run", self.cli("clone", "minimal", "trial", "--dry-run"))
        self.assertFalse((self.home / "git-called").exists())
        self.assertFalse(self.state.exists())
        self.assertFalse((self.config / "trial").exists())
        self.assertFalse((self.config / "lazyvim").exists())

    def test_environment_and_argument_boundaries(self):
        self.env["NVIM_APPNAME"] = "parent"
        self.assertEqual(self.launch("nvim", "."), [None, "nvim", "."])
        args = ["--headless", "+8", "--", "a b", "$(touch nope)", "-f", "a\nb", ""]
        self.assertEqual(self.launch("minimal", *args), ["minimal", "nvim", *args])
        self.assertFalse((self.home / "nope").exists())
        self.assertEqual(json.loads(self.cli("clean", "one two")), [None, "nvim", "--clean", "one two"])
        self.assertEqual(self.launch("@default", "+8"), ["parent", "nvim", "+8"])
        recent = json.loads(self.cli("list", "--json"))
        self.assertTrue(next(item for item in recent if item["name"] == "minimal")["last_used"])

    @unittest.skipUnless(NVIM, "requires a local Neovim executable")
    def test_real_neovim_loads_only_the_selected_profile(self):
        # Bypass the fake editor for this test. All four XDG roots are still disposable.
        self.env["PATH"] = os.path.dirname(NVIM) + os.pathsep + self.env["PATH"]
        (self.minimal / "init.lua").write_text("""vim.fn.writefile({
  vim.fn.stdpath("config"), vim.fn.stdpath("data"),
  vim.fn.stdpath("cache"), vim.fn.stdpath("state"), vim.fn.argv(0)
}, vim.env.HOME .. "/loaded")
""")
        self.cli("launch", "minimal", "--headless", "--noplugin", "-i", "NONE", "+qa", "--", "a file.lua")
        expected = [str(self.home / root / "minimal") for root in ("cfg", "data", "cache", "state")]
        self.assertEqual((self.home / "loaded").read_text().splitlines(), [*expected, "a file.lua"])

    def test_default_and_nested_project_preferences(self):
        folder = self.home / "a project"
        child = folder / "src"
        child.mkdir(parents=True)
        self.assertEqual(self.cli("default"), "nvim")
        self.assertEqual(self.cli("default", "minimal"), "minimal")
        self.assertEqual(json.loads(self.registry.read_text())["default"], "minimal")
        self.cli("project", "nvim", cwd=folder)
        self.assertEqual(self.launch("@default", cwd=child), [None, "nvim"])
        self.assertEqual(self.launch("@default"), ["minimal", "nvim"])
        self.cli("forget", str(folder))
        self.assertEqual(self.launch("@default", cwd=child), ["minimal", "nvim"])
        self.cli("default", "unknown", ok=False)
        self.assertEqual(self.cli("default"), "minimal")
        self.assertEqual(list(folder.iterdir()), [child])

    def test_custom_executable(self):
        (self.tools / "lvim").symlink_to(self.editor)
        self.cli("register", "lunar", "lvim")
        self.assertEqual(self.launch("lunar", "src/file"), ["lunar", "lvim", "src/file"])
        self.cli("unregister", "lunar")
        self.cli("launch", "lunar", ok=False)
        self.cli("register", "bad", "nvim +qa", ok=False)
        self.cli("register", "bad", str(CLI), ok=False)
        self.cli("register", "nvim", "lvim", ok=False)

    def test_clone_omits_private_files_and_links(self):
        (self.minimal / ".git").mkdir()
        (self.minimal / "local.lua").write_text("return {}")
        lua = self.minimal / "lua"
        lua.mkdir()
        (lua / "file.lua").write_text("return {}")
        (lua / "link.lua").symlink_to(self.minimal / "local.lua")
        self.cli("clone", "minimal", "lab", ok=False)
        copied = self.config / "lab"
        self.assertFalse(copied.exists())
        self.cli("clone", "minimal", "lab", "--yes")
        self.assertEqual(self.launch("lab"), ["lab", "nvim"])
        self.assertEqual(sorted(p.name for p in copied.iterdir()), ["init.lua", "lua"])
        self.assertEqual([p.name for p in (copied / "lua").iterdir()], ["file.lua"])
        self.cli("clone", "minimal", "lab", "--yes", ok=False)
        self.assertTrue((self.minimal / ".git").exists())
        self.assertEqual([p.name for p in self.state.iterdir()], ["orbit-nvim"])

    def test_collisions_in_all_xdg_roots_are_refused(self):
        dangling = self.config / "dangling"
        dangling.symlink_to(self.home / "absent")
        for root in ("cfg", "data", "cache", "state"):
            name = "used-" + root
            sentinel = self.home / root / name / "keep"
            sentinel.parent.mkdir(parents=True)
            sentinel.write_text("original")
            self.cli("clone", "minimal", name, "--yes", ok=False)
            self.assertEqual(sentinel.read_text(), "original")
            self.assertFalse((self.config / name / "init.lua").exists())
        for target in ("../outside", "Nvim", "minimal", "dangling", ".hidden", "orbit-nvim"):
            self.cli("clone", "minimal", target, "--yes", ok=False)
        self.assertTrue(dangling.is_symlink())
        self.assertFalse((self.home / "outside").exists())
        self.assertFalse((self.home / "absent").exists())

    def test_apogee_is_discovered_but_its_state_is_independent(self):
        apogee = self.profile("apogee")
        old = self.state / "apogee" / "manager" / "orbit.json"
        old.parent.mkdir(parents=True)
        old.write_text('{"default":"apogee"}')
        self.assertEqual(self.cli("default"), "nvim")
        self.assertEqual(self.launch("apogee"), ["apogee", "nvim"])
        self.cli("clone", "apogee", "trial", "--yes", ok=False)
        self.cli("backup", "apogee", "--yes", ok=False)
        self.cli("default", "minimal")
        self.assertEqual(old.read_text(), '{"default":"apogee"}')
        self.assertEqual(list(old.parent.iterdir()), [old])
        self.assertEqual((apogee / "init.lua").read_text(), "error('never source for discovery')")
        self.assertFalse((self.config / "trial").exists())

    def test_install_offline_with_fake_git(self):
        self.git.write_text("""#!/bin/sh
[ "$GIT_ALLOW_PROTOCOL" = https ] || exit 2
if [ "$3" = rev-parse ]; then echo aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; exit; fi
for destination do :; done
mkdir -p "$destination/.git" || exit 1
printf '%s\\n' '-- fake starter' > "$destination/init.lua"
if [ -n "$LINK" ]; then ln -s "$HOME" "$destination/bad"; fi
""")
        self.cli("install", "unknown", "--yes", ok=False)
        self.cli("install", "kickstart", "--yes")
        db = json.loads(self.registry.read_text())
        self.assertEqual(db["profiles"]["kickstart"]["commit"], "a" * 40)
        self.assertFalse((self.config / "kickstart" / ".git").exists())
        self.assertEqual(self.launch("kickstart"), ["kickstart", "nvim"])
        self.env["LINK"] = "1"
        self.cli("install", "lazyvim", "--yes", ok=False)
        self.assertFalse((self.config / "lazyvim").exists())

    def test_protect_non_profile_config_folders(self):
        folder = self.config / "not-nvim"
        folder.mkdir()
        self.cli("register", "not-nvim", "nvim")
        self.cli("backup", "not-nvim", "--yes", ok=False)
        self.assertFalse((self.registry.parent / "backups").exists())

    def test_backup_restore_requires_confirmation_and_matching_profile(self):
        init = self.minimal / "init.lua"
        original = init.read_text()
        snapshot = self.cli("backup", "minimal", "--yes").splitlines()[-1]
        self.assertEqual(snapshot, self.cli("backups", "minimal"))
        init.write_text("changed")
        self.cli("restore", "minimal", snapshot, "--dry-run")
        self.cli("restore", "minimal", snapshot, ok=False)
        self.cli("restore", "minimal", "../outside", "--yes", ok=False)
        self.assertEqual(init.read_text(), "changed")
        self.cli("restore", "minimal", snapshot, "--yes")
        self.assertEqual(init.read_text(), original)
        self.cli("restore", "nvim", snapshot, "--yes", ok=False)

    def test_restore_refuses_to_replace_unrelated_directory(self):
        snapshot = self.cli("backup", "minimal", "--yes").splitlines()[-1]
        self.minimal.rename(self.home / "moved")
        self.minimal.mkdir()
        sentinel = self.minimal / "unrelated"
        sentinel.write_text("keep")
        self.cli("restore", "minimal", snapshot, "--yes", ok=False)
        self.assertEqual(sentinel.read_text(), "keep")

    def test_restore_a_profile_link_leaves_both_targets_alone(self):
        link = self.config / "linked"
        link.symlink_to(self.minimal)
        snapshot = self.cli("backup", "linked", "--yes").splitlines()[-1]
        (self.minimal / "init.lua").write_text("updated after snapshot")
        link.rename(self.home / "previous-link")
        other = self.config / "nvim"
        (other / "init.lua").write_text("another profile")
        link.symlink_to(other)
        self.cli("restore", "linked", snapshot, "--yes")
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.resolve(), self.minimal)
        self.assertEqual((self.minimal / "init.lua").read_text(), "updated after snapshot")
        self.assertEqual((other / "init.lua").read_text(), "another profile")

    def test_restore_rejects_missing_link_target_without_displacing_profile(self):
        link = self.config / "linked"
        link.symlink_to("minimal")
        snapshot = self.cli("backup", "linked", "--yes").splitlines()[-1]
        link.rename(self.home / "previous-link")
        link.symlink_to("nvim")
        self.minimal.rename(self.home / "relocated")
        self.cli("restore", "linked", snapshot, "--yes", ok=False)
        self.assertEqual(os.readlink(link), "nvim")
        self.assertFalse(list(self.config.glob(".linked-previous-*")))

    @unittest.skipUnless(NVIM, "requires a local Neovim executable")
    def test_launch_uses_discovery_roots_for_invalid_xdg_values(self):
        self.env["PATH"] = os.path.dirname(NVIM) + os.pathsep + self.env["PATH"]
        config = self.home / ".config" / "safe"
        config.mkdir(parents=True)
        (config / "init.lua").write_text("""vim.fn.writefile({
  vim.fn.stdpath("config"), vim.fn.stdpath("data"),
  vim.fn.stdpath("cache"), vim.fn.stdpath("state")
}, vim.env.HOME .. "/loaded")
""")
        for raw in ("", "relative"):
            with self.subTest(override=raw):
                for kind in ("CONFIG", "DATA", "CACHE", "STATE"):
                    self.env[f"XDG_{kind}_HOME"] = raw
                self.cli("launch", "safe", "--headless", "--noplugin", "-i", "NONE", "+qa")
                expected = [
                    str(self.home / d / "safe") for d in (".config", ".local/share", ".cache", ".local/state")
                ]
                self.assertEqual((self.home / "loaded").read_text().splitlines(), expected)
                (self.home / "loaded").unlink()

    def test_registry_symlink_cannot_redirect_writes(self):
        self.registry.parent.mkdir(mode=0o700, parents=True)
        unrelated = self.home / "unrelated.json"
        unrelated.write_text("{}")
        self.registry.symlink_to(unrelated)
        self.cli("default", "minimal", ok=False)
        self.assertTrue(self.registry.is_symlink())
        self.assertEqual(unrelated.read_text(), "{}")
