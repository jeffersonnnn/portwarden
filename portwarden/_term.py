"""Small terminal output helpers shared by the CLI and report renderers.

Color handling follows common conventions:

* ``NO_COLOR`` (any non-empty value) disables color entirely.
  See https://no-color.org.
* ``FORCE_COLOR`` (any non-empty value other than ``0``) enables color
  even when the stream is not a TTY, which helps in CI logs.
* ``TERM=dumb`` disables color.
* Otherwise color is used only when the stream is an interactive TTY.
"""

from __future__ import annotations

import os
import sys
from typing import Mapping, Optional, TextIO

__all__ = [
    "supports_color",
    "style",
    "ok",
    "warn",
    "error",
    "dim",
    "pluralize",
    "format_port",
]

_FG_CODES = {
    "black": 30,
    "red": 31,
    "green": 32,
    "yellow": 33,
    "blue": 34,
    "magenta": 35,
    "cyan": 36,
    "white": 37,
}

_RESET = "\033[0m"


def supports_color(
    stream: Optional[TextIO] = None,
    env: Optional[Mapping[str, str]] = None,
) -> bool:
    """Return True if ANSI color codes should be written to ``stream``."""
    environ = os.environ if env is None else env

    if environ.get("NO_COLOR"):
        return False

    force = environ.get("FORCE_COLOR", "")
    if force and force != "0":
        return True

    if environ.get("TERM") == "dumb":
        return False

    target = sys.stdout if stream is None else stream
    isatty = getattr(target, "isatty", None)
    if isatty is None:
        return False
    try:
        return bool(isatty())
    except (ValueError, OSError):
        # Closed or detached streams raise rather than return False.
        return False


def style(
    text: str,
    *,
    fg: Optional[str] = None,
    bold: bool = False,
    faint: bool = False,
    stream: Optional[TextIO] = None,
    enabled: Optional[bool] = None,
) -> str:
    """Wrap ``text`` in ANSI codes when color output is enabled.

    ``enabled`` overrides auto-detection, which keeps rendering
    deterministic in tests.
    """
    use_color = supports_color(stream) if enabled is None else enabled
    if not use_color:
        return text

    codes = []
    if bold:
        codes.append("1")
    if faint:
        codes.append("2")
    if fg is not None:
        try:
            codes.append(str(_FG_CODES[fg]))
        except KeyError:
            raise ValueError(f"unknown color {fg!r}") from None

    if not codes:
        return text
    return f"\033[{';'.join(codes)}m{text}{_RESET}"


def ok(text: str, **kwargs) -> str:
    """Style a success message."""
    return style(text, fg="green", **kwargs)


def warn(text: str, **kwargs) -> str:
    """Style a warning message."""
    return style(text, fg="yellow", **kwargs)


def error(text: str, **kwargs) -> str:
    """Style an error message."""
    return style(text, fg="red", bold=True, **kwargs)


def dim(text: str, **kwargs) -> str:
    """Style secondary information such as file paths."""
    return style(text, faint=True, **kwargs)


def pluralize(count: int, singular: str, plural: Optional[str] = None) -> str:
    """Return ``"1 conflict"`` / ``"3 conflicts"`` style phrases."""
    word = singular if count == 1 else (plural or f"{singular}s")
    return f"{count} {word}"


def format_port(port: int, protocol: str = "tcp") -> str:
    """Render a port consistently, e.g. ``5432/tcp``."""
    return f"{int(port)}/{protocol.lower()}"
