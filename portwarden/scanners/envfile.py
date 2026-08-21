"""Scanner for dotenv files declaring host ports."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator, List, Tuple

from portwarden.models import DeclaredPort
from portwarden.ports import coerce_port, is_port_key
from portwarden.scanners.base import Scanner


def _iter_assignments(text: str) -> Iterator[Tuple[int, str, str]]:
    """Yield ``(line_number, key, value)`` for each assignment in a dotenv file."""
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        key, sep, value = line.partition("=")
        if not sep:
            continue
        # Drop trailing inline comments on unquoted values.
        value = value.strip()
        if value and value[0] not in "'\"" and " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        yield lineno, key.strip(), value


class EnvFileScanner(Scanner):
    name = "env"

    def matches(self, path: Path) -> bool:
        name = path.name
        return name == ".env" or name.startswith(".env.") or name.endswith(".env")

    def scan(self, path: Path) -> List[DeclaredPort]:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return []

        declared: List[DeclaredPort] = []
        for lineno, key, value in _iter_assignments(text):
            if not is_port_key(key):
                continue
            port = coerce_port(value)
            if port is None:
                continue
            declared.append(
                DeclaredPort(
                    port=port,
                    protocol="tcp",
                    source=path,
                    service=key,
                    line=lineno,
                )
            )
        return declared
