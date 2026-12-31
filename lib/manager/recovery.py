"""Private, per-profile snapshots. Leave replaced configurations beside the active one."""

import json
import os
import re
import secrets
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from common import CONFIG, STATE, Error, atomic_write, check_directory, read_record

_BACKUPS = STATE / "backups"
_ID = re.compile(r"[0-9]{8}T[0-9]{6}\.[0-9]{6}Z-[0-9a-f]{12}")


def _check_storage():
    check_directory(STATE)
    check_directory(_BACKUPS)
    if _BACKUPS.exists() and _BACKUPS.stat().st_mode & 0o077:
        raise Error(f"Make the backup directory private (mode 700): {_BACKUPS}")


def _manifest(directory, name):
    if directory.parent != _BACKUPS or not _ID.fullmatch(directory.name):
        raise Error("Invalid snapshot ID.")
    check_directory(directory)
    data = read_record(directory / "snapshot.json")
    if data.get("schema") != 1 or data.get("profile") != name:
        raise Error("Missing snapshot or profile mismatch. Check the backup list.")
    if data.get("tree") is True and "link" not in data:
        tree = directory / "profile"
        if (
            not tree.is_symlink()
            and tree.is_dir()
            and any(
                (tree / init).is_file() or (tree / init).is_symlink() for init in ("init.lua", "init.vim")
            )
        ):
            return data
    elif isinstance(data.get("link"), str) and data["link"] and "tree" not in data:
        return data
    raise Error("Missing profile files in snapshot.")


def list_backups(name):
    """Only completed snapshots of this profile, newest first."""
    _check_storage()
    if not _BACKUPS.exists():
        return []
    ids = []
    for directory in sorted(_BACKUPS.iterdir(), reverse=True):
        try:
            _manifest(directory, name)
        except (Error, OSError):
            continue
        ids.append(directory.name)
    return ids


def backup_profile(name):
    _check_storage()
    path = CONFIG / name
    if not path.is_symlink() and _BACKUPS.resolve().is_relative_to(path.resolve()):
        raise Error("Cannot snapshot the backup directory into itself.")
    _BACKUPS.mkdir(mode=0o700, parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    directory = _BACKUPS / f"{now}-{secrets.token_hex(6)}"
    directory.mkdir(mode=0o700)
    data = {"schema": 1, "profile": name}
    if path.is_symlink():
        data["link"] = os.readlink(path)
    else:
        shutil.copytree(path, directory / "profile", symlinks=True, ignore=shutil.ignore_patterns(".git"))
        data["tree"] = True
    # An interrupted copy without a manifest never becomes a restore point.
    atomic_write(directory / "snapshot.json", json.dumps(data) + "\n")
    return directory.name


def restore_profile(name, snapshot_id, *, identify=None):
    """Stage beside the profile so a failed rename can be rolled back."""
    _check_storage()
    directory = _BACKUPS / snapshot_id
    data = _manifest(directory, name)
    tree = directory / "profile"
    path = CONFIG / name
    if not path.is_symlink() and _BACKUPS.resolve().is_relative_to(path.resolve()):
        raise Error("The profile contains Orbit's backup directory.")
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".orbit-restore-", dir=CONFIG) as folder:
        pending = Path(folder) / "profile"
        if "link" in data:
            # Resolve a relative link beside the final profile, not inside
            # the staging folder. Verify again after moving the old path.
            target = CONFIG / data["link"]
            if not any((target / init).is_file() for init in ("init.lua", "init.vim")):
                raise Error("The saved link no longer points to a Neovim profile.")
            pending.symlink_to(data["link"])
        else:
            shutil.copytree(tree, pending, symlinks=True)
        saved = CONFIG / f".{name}-previous-{secrets.token_hex(8)}"
        existing = os.path.lexists(path)
        if existing:
            if not any((path / init).is_file() for init in ("init.lua", "init.vim")):
                raise Error("Refusing to replace a non-profile path.")
            path.rename(saved)
        try:
            if "link" in data and not any((target / init).is_file() for init in ("init.lua", "init.vim")):
                raise Error("The saved link depends on the profile being replaced.")
            restored = identify(pending, create=True) if identify else None
            pending.rename(path)
            try:
                if not any((path / init).is_file() for init in ("init.lua", "init.vim")):
                    raise Error("The restored profile has no usable init.lua or init.vim.")
            except BaseException:
                path.rename(pending)
                raise
        except BaseException:
            if existing:
                saved.rename(path)
            raise
    if existing:
        print(f"Previous profile kept at {saved}")
    return restored
