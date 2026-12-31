"""Orbit discovers profiles without running their configuration."""

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from common import (
    CACHE,
    CONFIG,
    DATA,
    ORBIT_HOST,
    ORBIT_ROOT,
    ROOT,
    STATE,
    STATE_HOME,
    Error,
    atomic_write,
    check_directory,
    locked,
    read_record,
)
from common import orbit_git as git

CATALOGUE = {
    "astro": "AstroNvim/template",
    "kickstart": "nvim-lua/kickstart.nvim",
    "lazyvim": "LazyVim/starter",
    "nvchad": "NvChad/starter",
}
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
RESERVED = ("apogee", "nvim", "orbit-nvim")
COMMAND = "apogee orbit" if ORBIT_HOST else "orbit"
LAUNCHER = ROOT / "bin" / ("apogee" if ORBIT_HOST else "orbit")


def _name(value):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise Error(
            "Profile names must start with a letter or number and use only a-z, A-Z, 0-9, ., _ or - (64 max)."
        )
    return value


def _registry():
    check_directory(STATE)
    return validate_registry(read_record(STATE / "orbit.json"))


def validate_registry(db):
    from removal import validate_archives

    if not isinstance(db, dict):
        raise Error("Expected an Orbit registry object.")
    _name(db.setdefault("default", "nvim"))
    for key in ("profiles", "projects"):
        if not isinstance(db.setdefault(key, {}), dict):
            raise Error("Invalid Orbit registry. Check orbit.json.")
    for name, record in db["profiles"].items():
        _name(name)
        if name.lower() in RESERVED or not isinstance(record, dict):
            raise Error("Invalid profile in orbit.json.")
        if record.get("kind") not in ("clone", "catalogue", "custom"):
            raise Error("Unknown profile type in orbit.json.")
        if record["kind"] != "custom" and "executable" in record:
            raise Error("Only custom profiles can specify a launcher.")
        if record["kind"] == "custom":
            path = record.get("executable")
            if not isinstance(path, str) or not Path(path).is_absolute() or not path.isprintable():
                raise Error("Invalid launcher in orbit.json.")
    for name in db["projects"].values():
        _name(name)
    validate_archives(db)
    return db


def _save(db):
    atomic_write(STATE / "orbit.json", json.dumps(db, indent=2, sort_keys=True) + "\n")


def _config(path):
    try:
        return any((path / file).is_file() for file in ("init.lua", "init.vim"))
    except OSError:
        return False  # An unreadable sibling should not hide the other profiles.


def _profiles(db):
    # Other programs can have an init.lua too. Never source it for discovery.
    profiles = {"nvim": {"kind": "original"}}
    if CONFIG.is_dir():
        for child in CONFIG.iterdir():
            if NAME.fullmatch(child.name) and child.name != "nvim" and _config(child):
                kind = "apogee" if ORBIT_HOST and child.name == "apogee" else "discovered"
                profiles[child.name] = {"kind": kind}
    for name, record in db["profiles"].items():
        if name in profiles or record["kind"] == "custom":
            profiles[name] = record
    return profiles


def _profile(db, name):
    record = _profiles(db).get(_name(name))
    if not record:
        raise Error(f"Unknown or missing profile {name}. Check '{COMMAND} list'.")
    return record


def default_profile() -> str:
    return _registry()["default"]


def set_default(name: str):
    from removal import preference_changed

    db = _registry()
    _profile(db, name)
    preference_changed(db)
    db["default"] = name
    _save(db)


def _project_profile(db):
    here = Path.cwd()
    for folder in (here, *here.parents):
        if str(folder) in db["projects"]:
            return db["projects"][str(folder)]
    return db["default"]


def _count(directory):
    try:
        return sum(item.is_dir() for item in directory.iterdir())
    except OSError:
        return None


def _inventory():
    db = _registry()
    active = _project_profile(db)
    recent = STATE / "orbit-recent"
    check_directory(recent)
    for name, record in sorted(_profiles(db).items(), key=lambda pair: (pair[0] != active, pair[0].lower())):
        try:
            stamp = (recent / name).lstat().st_mtime
            last_used = datetime.fromtimestamp(stamp).isoformat(timespec="minutes")
        except OSError:
            last_used = None
        yield {
            "name": name,
            "kind": record["kind"],
            "default": name == db["default"],
            "selected": name == active,
            "managed": record["kind"] in ("clone", "catalogue", "apogee"),
            "executable": record.get("executable", "nvim"),
            "plugins": _count(DATA / name / "lazy"),
            "tools": _count(DATA / name / "mason" / "packages"),
            "last_used": last_used,
        }


def _environment():
    env = dict(os.environ)
    # Neovim accepts relative and empty overrides. Use the same absolute
    # roots for discovery and launch, even after changing projects.
    env.update(
        XDG_CONFIG_HOME=str(CONFIG),
        XDG_DATA_HOME=str(DATA),
        XDG_STATE_HOME=str(STATE_HOME),
        XDG_CACHE_HOME=str(CACHE),
    )
    bins = {str(DATA / app / "mason" / "bin") for app in RESERVED}
    current = env.get("NVIM_APPNAME", "")
    if NAME.fullmatch(current):
        bins.add(str(DATA / current / "mason" / "bin"))
    if env.get("MASON_BIN"):
        bins.add(env["MASON_BIN"])
    if env.get("MASON"):
        bins.add(str(Path(env["MASON"]) / "bin"))
    env["PATH"] = os.pathsep.join(p for p in os.get_exec_path(env) if p not in bins)
    for key in (
        "NVIM_APPNAME",
        "APOGEE_ORBIT_PROFILE",
        "LAZY",
        "MASON",
        "MASON_BIN",
        "MASON_SHARE",
        "MYVIMRC",
        "NVIM",
        "NVIM_LOG_FILE",
        "VIMINIT",
        "EXINIT",
    ):
        env.pop(key, None)
    return env


def launch(name: str, args: list[str]):
    """Replace Orbit with the selected editor, preserving argv and the caller's working directory."""
    from removal import hold_for_editor

    if name == "@default" and "NVIM_APPNAME" in os.environ:
        # An explicit one-off override always wins over the shell integration.
        if NAME.fullmatch(os.environ["NVIM_APPNAME"]):
            hold_for_editor(os.environ["NVIM_APPNAME"])
        os.execvp("nvim", ["nvim", *args])
    db = _registry()
    if name == "@default":
        name = _project_profile(db)
    profile = _profile(db, name)
    env = _environment()
    if name != "nvim":
        env["NVIM_APPNAME"] = name
    if ORBIT_HOST:
        ORBIT_HOST.prepare_launch(profile, name, env)
    command = profile.get("executable", "nvim")
    resolved = shutil.which(command, path=env["PATH"])
    if not resolved:
        raise Error(f"The launcher for {name} is unavailable. Check PATH and its Orbit registration.")
    if Path(resolved).samefile(LAUNCHER):
        raise Error("Orbit cannot serve as its own editor.")
    if profile.get("ownership"):
        hold_for_editor(name)
    recent = STATE / "orbit-recent"
    try:
        STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
        check_directory(recent)
        atomic_write(recent / name, "")
    except (OSError, Error):
        pass  # A read-only history must never block opening an editor.
    os.execvpe(command, [command, *args], env)


def _confirm(message, options):
    print(message, flush=True)
    if options.dry_run:
        print("Dry run. No changes made.")
        return False
    if options.yes:
        return True
    if not sys.stdin.isatty():
        raise Error("Review the plan with --dry-run, then use --yes to confirm.")
    return input("Proceed? [y/N] ").strip().lower() in ("y", "yes")


def _vacant(db, name):
    from removal import check_available

    if _name(name).lower() in RESERVED or name in db["profiles"]:
        raise Error(f"Profile name {name} is already in use.")
    check_available(db, name)
    for root in (CONFIG, DATA, STATE_HOME, CACHE):
        if os.path.lexists(root / name):
            raise Error(f"Refusing to use existing path {root / name}. Choose another profile name.")


def _copy_profile(source, destination):
    # Deliberately copy editor resources only, never the whole checkout.
    files = {"init.lua", "init.vim", "lazy-lock.json"}
    dirs = {
        "after",
        "autoload",
        "colors",
        "compiler",
        "dict",
        "doc",
        "ftdetect",
        "ftplugin",
        "indent",
        "keymap",
        "lua",
        "lsp",
        "pack",
        "plugin",
        "queries",
        "rplugin",
        "snippets",
        "spell",
        "syntax",
        "templates",
        "docs",
    }

    def ignore(directory, names):
        excluded = []
        for name in names:
            path = Path(directory) / name
            if (
                path.is_symlink()
                or name.startswith(".")
                or name in ("local.lua", "node_modules", "__pycache__")
                or name.lower().endswith((".key", ".pem", ".p12", ".log", ".bak", "~"))
                or not (path.is_dir() or path.is_file())
                or (Path(directory) == source and name not in (files | dirs))
            ):
                excluded.append(name)
        return excluded

    shutil.copytree(source, destination, ignore=ignore)


def _ordinary_profile(name):
    if ORBIT_HOST:
        return  # The host also supplies its own clone and snapshot handling.
    # Standalone Orbit cannot reconstruct a managed Apogee installation.
    if name.lower() == "apogee" or (CONFIG / name / "lua/apogee/bootstrap.lua").is_file():
        raise Error("Use ApogeeNvim's own tools to copy or recover this profile.")


def _create(options, db):
    from removal import identity

    installing = options.cmd == "install"
    target = options.target or options.source
    _vacant(db, target)
    if installing:
        source = CATALOGUE[options.source]
        url = f"https://github.com/{source}.git"
        detail = f"Fetch {url}. Review its code before the first launch."
        record = {"kind": "catalogue", "source": source}
    else:
        original = _profile(db, options.source)
        _ordinary_profile(options.source)
        source = CONFIG / options.source
        if not _config(source):
            raise Error("This profile has no Neovim configuration to clone.")
        detail = f"Copy editor files from {options.source}. Excludes symlinks, local.lua and Git history."
        record = {
            "kind": "clone",
            "source": options.source,
        }
        if ORBIT_HOST:
            ORBIT_HOST.prepare_clone(original, record)
    if not _confirm(f"{detail}\nCreate {CONFIG / target}", options):
        return
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".orbit-", dir=CONFIG) as folder:
        draft = Path(folder) / "profile"
        if installing:
            # Retain all resources from the template, without adopting its Git history.
            source = Path(folder) / "source"
            git(folder, "clone", "--quiet", "--depth=1", "--", url, str(source))
            commit = git(source, "rev-parse", "--verify", "HEAD")
            if not re.fullmatch(r"[a-f0-9]{40}", commit):
                raise Error("Could not identify the starter revision.")
            record["commit"] = commit
            print(f"Starter revision {commit}. Review this checkout before launching it.")
            shutil.copytree(source, draft, symlinks=True, ignore=shutil.ignore_patterns(".git"))
            if any(path.is_symlink() for path in draft.rglob("*")):
                raise Error("This template contains symlinks. Inspect it manually.")
        else:
            _copy_profile(source.resolve(), draft)
        if not _config(draft):
            raise Error("The copy would lack init.lua or init.vim. Nothing was installed.")
        _vacant(db, target)
        record["ownership"] = identity(draft, create=True)
        draft.rename(CONFIG / target)
        db["profiles"][target] = record
        try:
            if ORBIT_HOST and not installing:
                ORBIT_HOST.save_clone(record, target, lambda: _save(db))
            else:
                _save(db)
        except BaseException:
            (CONFIG / target).rename(draft)
            raise
    print(f"Ready. Launch with {COMMAND} launch {target}")


def _register(options, db):
    from removal import check_available

    name = _name(options.name)
    if name.lower() in RESERVED:
        raise Error("This name is reserved. Choose a different profile name.")
    check_available(db, name)
    current = db["profiles"].get(name)
    if options.cmd == "unregister":
        if not current or current["kind"] != "custom":
            raise Error("Only a custom launcher can be unregistered.")
        if name in db["projects"].values() or db["default"] == name:
            raise Error("Remove the project preference or change the default first.")
        del db["profiles"][name]
    else:
        if current:
            raise Error("Name already registered. Choose another name.")
        program = options.executable
        if (not NAME.fullmatch(program) and not Path(program).is_absolute()) or not program.isprintable():
            raise Error("Pass a command name or absolute executable path without arguments.")
        resolved = shutil.which(program, path=_environment()["PATH"])
        if not resolved or not Path(resolved).is_absolute() or not resolved.isprintable():
            raise Error("Executable not found. Check PATH or use an absolute path.")
        if Path(resolved).samefile(LAUNCHER):
            raise Error("Orbit cannot serve as its own editor.")
        db["profiles"][name] = {"kind": "custom", "executable": resolved}
    _save(db)
    print(f"Updated launcher registration for {name}.")


def _recovery(options):
    from recovery import backup_profile, list_backups, restore_profile
    from removal import check_available, identity

    name = _name(options.name)
    _ordinary_profile(name)
    if options.cmd == "backup":
        _profile(_registry(), name)
        if not _config(CONFIG / name):
            raise Error("There is no configuration to back up.")
        if _confirm(f"Back up {name}. Symbolic links are saved as links.", options):
            print(backup_profile(name))
        return
    backups = list_backups(name)
    if not backups:
        raise Error(f"No backups for {name}.")
    if options.cmd == "backups":
        print("\n".join(backups))
        return
    db = _registry()
    check_available(db, name)
    snapshot = options.snapshot
    if not snapshot:
        if not sys.stdin.isatty():
            raise Error("Specify the backup ID to restore.")
        for number, label in enumerate(backups, 1):
            print(f"{number}. {label}")
        choice = input("Backup number (Enter to cancel): ").strip()
        if not choice:
            return
        if not choice.isdecimal() or not 1 <= int(choice) <= len(backups):
            raise Error("Invalid backup number.")
        snapshot = backups[int(choice) - 1]
    if snapshot not in backups:
        raise Error(f"Unknown backup for {name}.")
    if os.path.lexists(CONFIG / name) and not _config(CONFIG / name):
        raise Error("Refusing to replace a non-profile path.")
    if _confirm(f"Replace the configuration for {name} from {snapshot}?", options):
        # Only renew ownership for an existing, verified installation. Capture
        # the identity of the staged directory, never an arbitrary replacement.
        record = db["profiles"].get(name, {})
        path = CONFIG / name
        managed = record.get("ownership") and path.exists() and identity(path) == record["ownership"]
        restored = restore_profile(name, snapshot, identify=identity if managed else None)
        if managed:
            record["ownership"] = restored
            _save(db)
        print(f"Restored {name}.")


def _pick(args):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise Error(f"The picker needs a terminal. Use '{COMMAND} list' instead.")
    if not shutil.which("zsh"):
        raise Error(f"The picker requires Zsh. Use '{COMMAND} list' or '{COMMAND} launch NAME'.")
    if ORBIT_HOST and "APOGEE_THEME" in os.environ:
        os.environ.setdefault("ORBIT_THEME", os.environ["APOGEE_THEME"])
    fields = []
    for row in _inventory():
        for key in ("name", "kind", "plugins", "tools", "last_used", "default"):
            fields.append(str(row[key] if row[key] is not None else "-"))
    catalogue = [item for pair in CATALOGUE.items() for item in pair]
    os.execvp(
        "zsh",
        [
            "zsh",
            "-f",
            str(ORBIT_ROOT / "lib/terminal/orbit.zsh"),
            str(len(fields) // 6),
            *fields,
            str(len(CATALOGUE)),
            *catalogue,
            *args,
        ],
    )


def _parser():
    p = argparse.ArgumentParser(
        prog=COMMAND,
        description="Launch and manage independent Neovim profiles.",
        epilog="With no arguments, open the picker in a terminal or list profiles when piped.",
    )
    p.add_argument(
        "--version", action="version", version="Orbit " + (ORBIT_ROOT / "VERSION").read_text().strip()
    )
    commands = p.add_subparsers(dest="cmd", required=True)
    commands.add_parser("list", help="Show profiles").add_argument("--json", action="store_true")
    commands.add_parser("catalogue", aliases=["catalog"], help="Show available starter templates")
    commands.add_parser("pick", help="Launch the interactive picker with optional editor arguments")
    commands.add_parser("launch", help="Start NAME or @default with optional editor arguments").add_argument(
        "name", help="A profile name or @default for the current project or global default"
    )
    commands.add_parser("clean", help="Start Neovim with --clean")
    commands.add_parser("default", help="Show or select the global default").add_argument("name", nargs="?")
    project = commands.add_parser("project", help="Associate a profile with the current directory or a path")
    project.add_argument("name")
    project.add_argument("path", nargs="?", default=".")
    commands.add_parser("forget", help="Remove a project association").add_argument(
        "path", nargs="?", default="."
    )
    register = commands.add_parser("register", help="Register an external executable")
    register.add_argument("name")
    register.add_argument("executable")
    commands.add_parser("unregister", help="Forget a custom launcher").add_argument("name")
    commands.add_parser("backups", help="List snapshots").add_argument("name")
    clone = commands.add_parser("clone", help="Create an experimental copy")
    clone.add_argument("source")
    clone.add_argument("target")
    install = commands.add_parser("install", help="Fetch a starter template without launching it")
    install.add_argument("source", choices=CATALOGUE)
    install.add_argument("target", nargs="?")
    backup = commands.add_parser("backup", help="Take a profile snapshot")
    backup.add_argument("name")
    restore = commands.add_parser("restore", help="Restore a profile snapshot")
    restore.add_argument("name")
    restore.add_argument("snapshot", nargs="?")
    remove = commands.add_parser("remove", help="Archive an Orbit-created configuration for recovery")
    remove.add_argument("name")
    commands.add_parser("removed", help="List archived IDs and profile names")
    recover = commands.add_parser("recover", help="Bring back a removed configuration")
    recover.add_argument("id", nargs="?")
    for action in (backup, restore, clone, install, remove, recover):
        action.allow_abbrev = False  # Require the full confirmation flag.
        flags = action.add_mutually_exclusive_group() if action in (remove, recover) else action
        flags.add_argument("--dry-run", action="store_true", help="Show the plan without changing files")
        flags.add_argument("--yes", action="store_true", help="Confirm the plan without prompting")
    return p


def main(argv: list[str]) -> int:
    if not argv:
        argv = ["pick" if sys.stdin.isatty() and sys.stdout.isatty() else "list"]
    if argv == ["version"]:
        argv = ["--version"]
    elif argv == ["help"]:
        argv = ["--help"]
    # Do not interpret editor arguments as Orbit flags or reconstruct a shell command.
    if argv[1:] in (["--help"], ["-h"]):
        _parser().parse_args(argv)
    if argv[0] == "launch" and len(argv) > 1:
        launch(argv[1], argv[2:])
        return 0
    if argv[0] == "clean":
        os.execvpe("nvim", ["nvim", "--clean", *argv[1:]], _environment())
    if argv[0] == "pick":
        _pick(argv[1:])
    options = _parser().parse_args(argv)
    # Parse before locking so help, previews and invalid invocations never create state.
    if (
        options.cmd in ("catalogue", "catalog", "list", "backups", "removed")
        or (options.cmd == "default" and not options.name)
        or getattr(options, "dry_run", False)
    ):
        return _dispatch(options)
    with locked():
        return _dispatch(options)


def _dispatch(options) -> int:
    cmd = options.cmd
    if cmd in ("catalogue", "catalog"):
        for name, repo in CATALOGUE.items():
            print(f"{name:<12} https://github.com/{repo}")
    elif cmd == "list":
        if options.json:
            print(json.dumps(list(_inventory())))
        else:
            for row in _inventory():
                mark = ">" if row["selected"] else " "
                default = " (default)" if row["default"] else ""
                print(f"{mark} {row['name']:<24} {row['kind']}{default}")
    elif cmd == "default":
        if options.name:
            set_default(options.name)
        print(default_profile())
    elif cmd in ("register", "unregister"):
        _register(options, _registry())
    elif cmd in ("project", "forget"):
        from removal import preference_changed

        db = _registry()
        folder = Path(options.path).resolve()
        if cmd == "project":
            _profile(db, options.name)
            if not folder.is_dir():
                raise Error("Project directory not found.")
            db["projects"][str(folder)] = options.name
        elif not db["projects"].pop(str(folder), None):
            raise Error("This directory has no preference.")
        preference_changed(db, str(folder))
        _save(db)
        print("Updated project preference.")
    elif cmd in ("remove", "removed", "recover"):
        from removal import run

        run(options)
    elif cmd in ("backup", "restore", "backups"):
        _recovery(options)
    elif cmd in ("clone", "install"):
        _create(options, _registry())
    return 0
