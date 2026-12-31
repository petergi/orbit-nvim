"""Archive only configurations Orbit created. Leave runtime directories alone."""

import ctypes
import fcntl
import os
import re
import secrets
import stat
import sys
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

from common import CACHE, CONFIG, DATA, ORBIT_HOST, ROOT, STATE, STATE_HOME, Error, check_directory
from orbit import COMMAND, RESERVED, _config, _confirm, _name, _ordinary_profile, _registry, _save

_ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}")
_ATTRIBUTE = "user.orbit-nvim.install"


def identity(path, *, create=False):
    """An inode alone can be reused when a directory is deleted and recreated."""
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
        return None
    if hasattr(info, "st_birthtime"):
        born = str(info.st_birthtime)
    elif hasattr(os, "getxattr"):
        try:
            if create:
                os.setxattr(path, _ATTRIBUTE, secrets.token_bytes(16), follow_symlinks=False)
            born = os.getxattr(path, _ATTRIBUTE, follow_symlinks=False).hex()
            if len(born) != 32:
                return None
        except OSError:
            return None  # Unsupported filesystem: keep the profile, disable removal.
    else:
        return None
    return {"root": str(CONFIG.resolve()), "device": info.st_dev, "inode": info.st_ino, "born": born}


def validate_archives(db):
    archives = db.get("removed", {})
    if not isinstance(archives, dict):
        raise Error("Invalid removed profiles in orbit.json.")
    names = set()
    for ident, entry in archives.items():
        if not _ID.fullmatch(ident) or not isinstance(entry, dict):
            raise Error("Invalid archive in orbit.json.")
        name = _name(entry.get("name"))
        profile = entry.get("profile")
        projects = entry.get("projects")
        if (
            name.lower() in RESERVED
            or name.lower() in names
            or not isinstance(profile, dict)
            or profile.get("kind") not in ("catalogue", "clone")
            or not isinstance(profile.get("ownership"), dict)
            or "executable" in profile
            or not isinstance(entry.get("default"), bool)
            or not isinstance(projects, list)
            or any(not isinstance(path, str) or not Path(path).is_absolute() for path in projects)
        ):
            raise Error("Invalid removed profile in orbit.json.")
        names.add(name.lower())


def check_available(db, name):
    for ident, entry in db.get("removed", {}).items():
        if entry["name"].lower() == name.lower():
            raise Error(f"This name is reserved for recovery. Use '{COMMAND} recover {ident}'.")


def preference_changed(db, project=None):
    # Even choosing the fallback explicitly is a new decision. Do not undo it.
    for entry in db.get("removed", {}).values():
        if project is None:
            entry["default"] = False
        elif project in entry["projects"]:
            entry["projects"].remove(project)


def _lock(path, mode):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, mode | fcntl.LOCK_NB)
        return fd
    except BaseException as error:
        os.close(fd)
        if isinstance(error, BlockingIOError):
            raise Error("This profile is running or being managed. Close it and try again.") from error
        raise


def hold_for_editor(name):
    """Keep a shared directory lock across exec, released when the editor exits."""
    path = CONFIG / name
    if not path.is_dir() or path.is_symlink():
        return
    fd = _lock(path, fcntl.LOCK_SH)
    if not os.path.samestat(os.fstat(fd), path.lstat()):
        raise Error("The profile changed before launch.")
    os.set_inheritable(fd, True)


def _exclusive_rename(source, destination):
    # Plain rename may silently replace an occupied empty directory. Use the
    # platform's no-replace primitive on both supported operating systems.
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform == "darwin" and hasattr(libc, "renameatx_np"):
        rename, flag = libc.renameatx_np, 0x4  # RENAME_EXCL
    elif sys.platform == "linux" and hasattr(libc, "renameat2"):
        rename, flag = libc.renameat2, 1  # RENAME_NOREPLACE
    else:
        raise Error("Safe no-overwrite moves are unavailable on this platform.")
    parent = os.open(CONFIG, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    try:
        if rename(parent, os.fsencode(source.name), parent, os.fsencode(destination.name), flag):
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), destination)
    finally:
        os.close(parent)


def _check_tree(path):
    # Reject shared entries, mount points and links anywhere inside the tree.
    with os.scandir(path) as children:
        for child in children:
            info = child.stat(follow_symlinks=False)
            if stat.S_ISDIR(info.st_mode) and not os.path.ismount(child.path):
                _check_tree(child.path)
            elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise Error("This configuration contains a link, shared file or special path.")


def _overlap(first, second):
    return first.is_relative_to(second) or second.is_relative_to(first)


def _check_swap_files(name):
    # A separately started editor may hold no Orbit lock. Leftover swap files
    # can also represent unsaved edits from an interrupted session.
    swap = STATE_HOME / name / "swap"
    if swap.parent.is_symlink() or swap.is_symlink():
        raise Error("Cannot check for active swap files through a symbolic link.")
    if swap.is_dir() and any(re.search(r"\.s[a-w][a-z]$", child.name) for child in swap.iterdir()):
        raise Error("Close this profile and review any remaining Neovim swap files first.")


def _check_paths(name, source, db):
    if os.environ.get("NVIM_APPNAME", "").lower() == name.lower():
        raise Error("Close this profile before removing or recovering it.")
    _check_swap_files(name)
    if not _config(source) or source.is_mount():
        raise Error("Expected an ordinary Neovim configuration directory.")
    current = source.resolve()
    if Path.cwd().is_relative_to(current):
        raise Error("Leave the profile directory first.")
    if os.environ.get("MYVIMRC") and Path(os.environ["MYVIMRC"]).resolve().is_relative_to(current):
        raise Error("Close this profile first.")
    targets = {current, (CONFIG / name).resolve()}
    protected = [STATE, DATA / name, CACHE / name, STATE_HOME / name]
    protected += [Path(p["executable"]) for p in db["profiles"].values() if p["kind"] == "custom"]
    if ROOT.is_relative_to(current) or any(
        _overlap(target, path.resolve()) for target in targets for path in protected
    ):
        raise Error("The configuration overlaps another managed path.")
    for sibling in CONFIG.iterdir():
        if sibling == source:
            continue
        links = [sibling]
        if not sibling.is_symlink() and _config(sibling):
            links += [sibling / child for child in ("init.lua", "init.vim", "lua", "plugin", "after")]
        if any(link.is_symlink() and _overlap(current, link.resolve()) for link in links):
            raise Error("Another configuration link shares this profile.")
    _check_tree(source)


@contextmanager
def _verified(name, profile, source, destination, db):
    if not ORBIT_HOST and profile.get("apogee_clone"):
        raise Error("Use ApogeeNvim's tools for managed copies.")
    check_directory(CONFIG)
    check_directory(source)
    if not profile.get("ownership") or identity(source) != profile["ownership"]:
        raise Error("Cannot verify the original Orbit installation. No files were moved.")
    if os.path.lexists(destination):
        raise Error(f"Refusing to replace {destination}.")
    fd = _lock(source, fcntl.LOCK_EX)
    try:
        if not os.path.samestat(os.fstat(fd), source.lstat()):
            raise Error("The profile changed during verification.")
        _check_paths(name, source, db)
        yield
    finally:
        os.close(fd)


def _archive_id(options, archives):
    if not archives:
        raise Error("No removed profiles.")
    if options.id:
        if options.id not in archives:
            raise Error(f"Unknown archive. Check '{COMMAND} removed'.")
        return options.id
    if not sys.stdin.isatty():
        raise Error(f"Specify an archive ID from '{COMMAND} removed'.")
    ids = sorted(archives, reverse=True)
    for pos, ident in enumerate(ids, 1):
        print(f"{pos}. {ident}  {archives[ident]['name']}")
    choice = input("Archive number (Enter to cancel): ").strip()
    if not choice:
        return None
    if not choice.isdecimal() or not 1 <= int(choice) <= len(ids):
        raise Error("Invalid archive number.")
    return ids[int(choice) - 1]


def _remove(db, ident, name):
    profile = db["profiles"].get(name)
    if name.lower() in RESERVED or not profile or profile["kind"] not in ("clone", "catalogue"):
        raise Error("Only Orbit-created clones and catalogue installs can be removed.")
    if any(other != name and other.lower() == name.lower() for other in db["profiles"]):
        raise Error("Another profile or launcher differs only in case. Resolve the conflict first.")
    _ordinary_profile(name)
    check_available(db, name)
    projects = [folder for folder, selected in db["projects"].items() if selected == name]
    entry = {"name": name, "profile": profile, "default": db["default"] == name, "projects": projects}
    db.setdefault("removed", {})[ident] = entry
    del db["profiles"][name]
    if entry["default"]:
        db["default"] = "nvim"
    for folder in projects:
        del db["projects"][folder]
    return entry


def _recover(db, ident):
    entry = db["removed"].pop(ident)
    name = entry["name"]
    if any(other.lower() == name.lower() for other in db["profiles"]):
        raise Error("Another launcher or profile has claimed this name.")
    db["profiles"][name] = entry["profile"]
    if entry["default"] and db["default"] == "nvim":
        db["default"] = name
    for folder in entry["projects"]:
        db["projects"].setdefault(folder, name)
    return entry


def run(options):
    original = _registry()
    archives = original.get("removed", {})
    if options.cmd == "removed":
        for ident in sorted(archives, reverse=True):
            print(ident, archives[ident]["name"])
        return
    db = deepcopy(original)
    removing = options.cmd == "remove"
    if removing:
        ident = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(6)
        entry = _remove(db, ident, _name(options.name))
    else:
        ident = _archive_id(options, archives)
        if not ident:
            return
        entry = _recover(db, ident)
    name = entry["name"]
    active = CONFIG / name
    hidden = CONFIG / f".orbit-removed-{ident}"
    # Archive metadata is durable before moving out and retained until moving
    # back. If interrupted between steps, recover can finish at the live path.
    move = removing or os.path.lexists(hidden)
    source, destination = (active, hidden) if removing or not move else (hidden, active)
    plan = [f"Move {source} to {destination}." if move else f"Reconnect {active}."]
    plan.append("Keep plugins, cache, state and backups in place. Close all editors using this profile.")
    if db["default"] != original["default"]:
        plan.append(f"Change global default from {original['default']} to {db['default']}.")
    for folder in entry["projects"]:
        if original["projects"].get(folder) != db["projects"].get(folder):
            plan.append(f"Project {folder!r}: {db['projects'].get(folder, 'clear preference')}.")
    with _verified(name, entry["profile"], source, destination, original):
        if not _confirm("\n".join(plan), options):
            return
        # Recheck after the interactive confirmation, immediately before committing.
        _check_paths(name, source, original)
        if _registry() != original or identity(source) != entry["profile"]["ownership"]:
            raise Error("The profile or registry changed. Retry the command.")
        if removing:
            _save(db)
            try:
                _exclusive_rename(source, destination)
            except BaseException:
                if os.path.lexists(source):
                    _save(original)
                raise
        else:
            if move:
                _exclusive_rename(source, destination)
            try:
                _save(db)
            except BaseException:
                # A signal can arrive after the registry was atomically replaced.
                # Only undo the move if the archive record is still present.
                if move and _registry() == original:
                    _exclusive_rename(destination, source)
                raise
    print(f"Removed {name}. Recover with {COMMAND} recover {ident}" if removing else f"Recovered {name}.")
