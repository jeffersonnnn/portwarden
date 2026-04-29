"""Scanner for Procfile / Procfile.dev process definitions.

Procfile commands rarely declare ports in a structured way, so we pattern-match
the common CLI conventions used by dev servers:

* ``-p 3000`` / ``--port 3000`` / ``--port=3000``
* ``-b 0.0.0.0:8000`` / ``--bind :8000`` / ``--listen 127.0.0.1:4000``
* inline env assignments such as ``PORT=5000 node server.js``

Processes that only reference ``$PORT`` get the port foreman/honcho would
assign: a base of 5000 plus 100 per process type, in declaration order.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from portwarden.models import DeclaredPort
from portwarden.scanners.base import Scanner

_PROCFILE_NAME = re.compile(r"^Procfile(\.[\w-]+)?$")
_ENTRY = re.compile(r"^(?P<name>[A-Za-z0-9_-]+)\s*:\s*(?P<command>.+)$")

_PORT_FLAGS = {"-p", "--port", "--http-port"}
_BIND_FLAGS = {"-b", "--bind", "--listen", "--host-port"}
_INLINE_ENV = re.compile(r"^(?:[A-Z0-9_]*_)?PORT=(?P<port>\d{1,5})$")
_TRAILING_PORT = re.compile(r":(?P<port>\d{1,5})$")
_PORT_REF = re.compile(r"\$\{?PORT\}?")

FOREMAN_BASE_PORT = 5000
FOREMAN_PORT_STEP = 100


def _valid(port: int) -> bool:
    return 0 < port <= 65535


def _tokenize(command: str) -> list[str]:
    try:
        return shlex.split(command, comments=True)
    except ValueError:
        # Unbalanced quotes; fall back to a naive split rather than giving up.
        return command.split()


def extract_command_ports(command: str) -> list[int]:
    """Return explicit ports found in a single process command line."""
    tokens = _tokenize(command)
    found: list[int] = []

    for idx, token in enumerate(tokens):
        flag, eq, inline = token.partition("=")
        nxt = tokens[idx + 1] if idx + 1 < len(tokens) else ""

        if flag in _PORT_FLAGS:
            candidate = inline if eq else nxt
            if candidate.isdigit():
                found.append(int(candidate))
            continue

        if flag in _BIND_FLAGS:
            candidate = inline if eq else nxt
            match = _TRAILING_PORT.search(candidate)
            if match:
                found.append(int(match["port"]))
            continue

        env_match = _INLINE_ENV.match(token)
        if env_match:
            found.append(int(env_match["port"]))

    seen: set[int] = set()
    unique: list[int] = []
    for port in found:
        if _valid(port) and port not in seen:
            seen.add(port)
            unique.append(port)
    return unique


class ProcfileScanner(Scanner):
    """Extract host ports from Procfile-style process declarations."""

    name = "procfile"

    def __init__(self, base_port: int = FOREMAN_BASE_PORT) -> None:
        self.base_port = base_port

    def matches(self, path: Path) -> bool:
        return path.is_file() and bool(_PROCFILE_NAME.match(path.name))

    def scan(self, path: Path) -> list[DeclaredPort]:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return []

        results: list[DeclaredPort] = []
        process_index = 0
        for lineno, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            entry = _ENTRY.match(stripped)
            if not entry:
                continue

            name, command = entry["name"], entry["command"]
            ports = extract_command_ports(command)
            if not ports and _PORT_REF.search(command):
                ports = [self.base_port + FOREMAN_PORT_STEP * process_index]
            process_index += 1

            for port in ports:
                results.append(
                    DeclaredPort(
                        port=port,
                        protocol="tcp",
                        source=path,
                        line=lineno,
                        service=name,
                        origin=self.name,
                    )
                )
        return results
