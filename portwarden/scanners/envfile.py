"""Scanner for dotenv-style files (.env, .env.local, .env.development, ...).

Port declarations in env files are mostly conventions. We look for keys that
clearly hold a port (``PORT``, ``*_PORT``, ``*_PORTS``) and for address-like
keys (``*_ADDR``, ``*_BIND``, ``*_LISTEN``) whose values carry a
``host:port`` pair. URL values such as ``DATABASE_URL`` usually point at
services the project *consumes* rather than ports it *binds*, so they are
skipped to avoid false conflicts.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator

from portwarden.models import DeclaredPort
from portwarden.scanners.base import Scanner

_ENV_FILENAME = re.compile(r"^\.env(\.[\w.-]+)?$")
_SKIP_SUFFIXES = (".example", ".sample", ".template", ".dist")

_LINE = re.compile(
    r"^\s*(?:export\s+)?(?P<key>[A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?P<value>.*?)\s*$"
)
_PORT_KEY = re.compile(r"(^|_)PORTS?$", re.IGNORECASE)
_ADDR_KEY = re.compile(r"(^|_)(ADDR|ADDRESS|BIND|LISTEN)$", re.IGNORECASE)
_HOST_PORT = re.compile(r"(?:^|[\s\[\]@/])(?:[\w.-]+|\[[0-9a-fA-F:]+\])?:(?P<port>\d{1,5})\b")
_RANGE = re.compile(r"^(?P<start>\d{1,5})\s*-\s*(?P<end>\d{1,5})$")

# Guard against pathological ranges like 1-65535 exploding the result set.
MAX_RANGE_SPAN = 256


def _strip_value(raw: str) -> str:
    """Remove surrounding quotes and trailing inline comments."""
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in ("'", '"'):
        return raw[1:-1].strip()
    # Unquoted values: a ' #' starts an inline comment.
    hash_at = raw.find(" #")
    if hash_at != -1:
        raw = raw[:hash_at]
    return raw.strip()


def _valid(port: int) -> bool:
    return 0 < port <= 65535


def parse_port_value(value: str) -> list[int]:
    """Parse a value that should contain ports: ``8000``, ``8000-8003``, ``80,443``."""
    ports: list[int] = []
    for chunk in re.split(r"[,\s]+", value):
        if not chunk:
            continue
        match = _RANGE.match(chunk)
        if match:
            start, end = int(match["start"]), int(match["end"])
            if start > end or end - start > MAX_RANGE_SPAN:
                continue
            ports.extend(p for p in range(start, end + 1) if _valid(p))
            continue
        if chunk.isdigit() and _valid(int(chunk)):
            ports.append(int(chunk))
            continue
        # Allow host:port in a *_PORT key, e.g. API_PORT=127.0.0.1:9000
        hp = _HOST_PORT.search(chunk)
        if hp and _valid(int(hp["port"])):
            ports.append(int(hp["port"]))
    return ports


def _service_from_key(key: str) -> str | None:
    stem = re.sub(r"_?(PORTS?|ADDR|ADDRESS|BIND|LISTEN)$", "", key, flags=re.IGNORECASE)
    return stem.lower() or None


class EnvFileScanner(Scanner):
    """Extract host ports from dotenv files."""

    name = "env"

    def matches(self, path: Path) -> bool:
        if not path.is_file() or not _ENV_FILENAME.match(path.name):
            return False
        return not path.name.endswith(_SKIP_SUFFIXES)

    def scan(self, path: Path) -> list[DeclaredPort]:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []
        return list(self._iter_ports(path, text))

    def _iter_ports(self, path: Path, text: str) -> Iterator[DeclaredPort]:
        for lineno, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            match = _LINE.match(line)
            if not match:
                continue
            key = match["key"]
            value = _strip_value(match["value"])
            if not value or "${" in value:
                # Interpolated values can't be resolved statically.
                continue

            if _PORT_KEY.search(key):
                ports = parse_port_value(value)
            elif _ADDR_KEY.search(key):
                ports = [
                    int(m["port"])
                    for m in _HOST_PORT.finditer(value)
                    if _valid(int(m["port"]))
                ]
            else:
                continue

            service = _service_from_key(key)
            for port in ports:
                yield DeclaredPort(
                    port=port,
                    protocol="tcp",
                    source=path,
                    line=lineno,
                    service=service,
                    origin=self.name,
                )
