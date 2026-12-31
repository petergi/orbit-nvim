"""Profile locations and primitives shared by the command-line tools."""

import fcntl
import json
import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOME = Path.home()
# An embedding application supplies these bindings in its own common module.
ORBIT_ROOT = ROOT
ORBIT_HOST = None


class Error(Exception):
    """A problem the user can correct without a stack trace."""


def xdg(name: str, fallback: str) -> Path:
    path = Path(os.environ.get("XDG_" + name + "_HOME") or HOME / fallback)
    return path if path.is_absolute() else HOME / fallback


CONFIG = xdg("CONFIG", ".config")
DATA = xdg("DATA", ".local/share")
STATE_HOME = xdg("STATE", ".local/state")
STATE = STATE_HOME / "orbit-nvim"
CACHE = xdg("CACHE", ".cache")


def atomic_write(path: Path, text: str) -> None:
    """Publish a complete private file, without following a final symlink."""
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise Error(f"Refusing to replace a symbolic link at {path}")
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8", delete=False) as f:
        try:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        except BaseException:
            Path(f.name).unlink(missing_ok=True)
            raise


def read_record(path: Path) -> dict:
    if path.is_symlink():
        raise Error(f"Unexpected symbolic link at {path}")
    if not path.exists():
        return {}
    if not path.is_file():
        raise Error(f"Expected a regular file at {path}")
    try:
        item = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise Error(f"Invalid JSON in {path}") from exc
    if not isinstance(item, dict):
        raise Error(f"Expected an object in {path}")
    return item


@contextmanager
def locked():
    """Hold an advisory lock for management operations, never for editing."""
    check_directory(STATE)
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(STATE / "write.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Error("Another Orbit management command is running.") from exc
        yield


def orbit_git(cwd, *args):
    # Avoid writing to an unrelated repository when called from a Git hook.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_TERMINAL_PROMPT="0",
        GIT_ALLOW_PROTOCOL="https",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
    )
    try:
        result = subprocess.run(
            ["git", "-c", "core.hooksPath=/dev/null", *args],
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            env=env,
            check=False,
            text=True,
            capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired as exc:
        raise Error("Git timed out. Check the starter source and retry.") from exc
    if result.returncode:
        # Git stderr can include remote credentials.
        raise Error(f"Git {args[0]} failed. Check the source, permissions and requested revision.")
    return result.stdout.strip()


def check_directory(path: Path) -> None:
    """A manager directory must belong to this user and exclude other writers."""
    if path.is_symlink():
        raise Error(f"Unexpected symbolic link at {path}")
    if path.exists():
        info = path.stat()
        if not path.is_dir() or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            raise Error(f"Use a directory you own without group or public write access at {path}")
