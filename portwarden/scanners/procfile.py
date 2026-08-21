"""Scanner for Procfile process definitions."""

from __future__ import annotations

import re
from pathlib import Path
from typing import List

from portwarden.models import DeclaredPort
from portwarden.ports import find_cli_ports
from portwarden.scanners.base import Scanner

_PROCESS_RE = re.compile(r"^([A-Za-z0-9_\-]+):\s*(.+)$")


class ProcfileScanner(Scanner):
    name = "procfile"

    def matches(self, path: Path) -> bool:
        return path.name == "Procfile" or path.name.startswith("Procfile.")

    def scan(self, path: Path) -> List[DeclaredPort]:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return []

        declared: List[DeclaredPort] = []
        for lineno, raw in enumerate(text.splitlines(), start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            match = _PROCESS_RE.match(line)
            if not match:
                continue
            process, command = match.group(1), match.group(2)
            for port, _offset in find_cli_ports(command):
                declared.append(
                    DeclaredPort(
                        port=port,
                        protocol="tcp",
                        source=path,
                        service=process,
                        line=lineno,
                    )
                )
        return declared
