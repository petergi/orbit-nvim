"""Entry point for the isolated Python interpreter started by bin/orbit."""

import sys
from pathlib import Path

if sys.version_info < (3, 9):  # noqa: UP036 - diagnose unsupported host interpreters
    sys.exit("Orbit requires Python 3.9 or later.")

# -I omits both the caller's directory and the script's own path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import Error
from orbit import main

if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (Error, OSError, ValueError, RuntimeError) as exc:
        sys.exit(f"Orbit: {exc}")
    except (KeyboardInterrupt, EOFError):
        sys.exit("Orbit: cancelled.")
