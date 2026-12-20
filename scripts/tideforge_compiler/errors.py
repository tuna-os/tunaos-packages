"""Error reporting helpers for the Tideforge compiler."""
from __future__ import annotations

import sys
from typing import NoReturn


def fail(message: str) -> NoReturn:
    """Print a compiler error to stderr and abort with exit code 1."""
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(1)
