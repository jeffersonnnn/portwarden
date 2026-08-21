"""Shared helpers for parsing and validating port numbers.

Scanners used to carry their own regexes and bounds checks, which drifted
apart over time (the Procfile scanner accepted port 0, the env scanner did
not). Everything that turns text into a port number goes through here.
"""

from __future__ import annotations

import re
from typing import Iterator, Optional, Tuple, Union

MIN_PORT = 1
MAX_PORT = 65535
PRIVILEGED_MAX = 1023
EPHEMERAL_START = 49152

# Matches keys such as PORT, WEB_PORT, PORT_HTTP, DB_PORT_5432 but not
# SUPPORT or EXPORT_DIR.
_PORT_KEY_RE = re.compile(r"(?:^|_)PORT(?:$|_)", re.IGNORECASE)

# --port 3000, --port=3000, -p 3000, -p3000, :3000 in bind addresses.
_CLI_PORT_RE = re.compile(
    r"(?:--port[=\s]+|(?<![\w-])-p\s*|--bind[=\s]+[\w.\-\[\]:]*:|\b(?:0\.0\.0\.0|127\.0\.0\.1|localhost):)(\d{1,5})\b"
)

# ${PORT:-5000} / ${PORT-5000}
_ENV_DEFAULT_RE = re.compile(r"\$\{(\w*PORT\w*):?-(\d{1,5})\}", re.IGNORECASE)

PortLike = Union[int, str, None]


def is_valid_port(value: int) -> bool:
    """Return True if *value* is a usable TCP/UDP port number."""
    return MIN_PORT <= value <= MAX_PORT


def is_privileged(value: int) -> bool:
    return MIN_PORT <= value <= PRIVILEGED_MAX


def coerce_port(value: PortLike) -> Optional[int]:
    """Convert *value* to a port number, or None if it is not one.

    Accepts ints and strings with optional surrounding whitespace and quotes.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if is_valid_port(value) else None
    text = str(value).strip().strip("'\"").strip()
    if not text.isdigit():
        return None
    port = int(text)
    return port if is_valid_port(port) else None


def parse_port_range(spec: str) -> Tuple[int, int]:
    """Parse ``"8000"`` or ``"8000-8010"`` into an inclusive (start, end).

    Raises ValueError on malformed or out-of-bounds input.
    """
    text = spec.strip()
    if "-" in text:
        start_s, _, end_s = text.partition("-")
    else:
        start_s = end_s = text
    start = coerce_port(start_s)
    end = coerce_port(end_s)
    if start is None or end is None:
        raise ValueError(f"invalid port range: {spec!r}")
    if start > end:
        raise ValueError(f"port range start exceeds end: {spec!r}")
    return start, end


def is_port_key(key: str) -> bool:
    """Return True if an environment variable name looks like a port setting."""
    return bool(_PORT_KEY_RE.search(key.strip()))


def find_cli_ports(command: str) -> Iterator[Tuple[int, int]]:
    """Yield ``(port, offset)`` for each literal port found in a command line.

    Looks at explicit flags, bind addresses and ``${PORT:-N}`` defaults.
    Duplicate ports are reported once, at their first offset.
    """
    seen = set()
    matches = []
    for match in _CLI_PORT_RE.finditer(command):
        matches.append((match.start(1), match.group(1)))
    for match in _ENV_DEFAULT_RE.finditer(command):
        matches.append((match.start(2), match.group(2)))
    for offset, raw in sorted(matches):
        port = coerce_port(raw)
        if port is None or port in seen:
            continue
        seen.add(port)
        yield port, offset
