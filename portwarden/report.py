"""Rendering of conflict reports for humans and machines.

The reporter is intentionally tolerant about the shape of the objects it
receives: it reads attributes with ``getattr`` so that scanners and the
live inspector can evolve their models without breaking output.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Iterable, List, Optional, Sequence, TextIO


_RESET = "\033[0m"
_COLORS = {
    "error": "\033[31m",
    "warning": "\033[33m",
    "ok": "\033[32m",
    "dim": "\033[2m",
    "bold": "\033[1m",
}


def _supports_color(stream: TextIO) -> bool:
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("PORTWARDEN_FORCE_COLOR"):
        return True
    isatty = getattr(stream, "isatty", None)
    return bool(isatty and isatty())


def _severity_of(conflict: Any) -> str:
    severity = getattr(conflict, "severity", "error")
    value = getattr(severity, "value", severity)
    return str(value).lower()


def _describe_declaration(decl: Any) -> str:
    source = getattr(decl, "source", None)
    service = getattr(decl, "service", None)
    line = getattr(decl, "line", None)
    location = str(source) if source is not None else "<unknown>"
    if line:
        location = f"{location}:{line}"
    if service:
        return f"{service} ({location})"
    return location


def _describe_listener(listener: Any) -> str:
    container = getattr(listener, "container", None)
    if container:
        name = getattr(container, "name", container)
        return f"container {name}"
    name = getattr(listener, "process_name", None) or "unknown process"
    pid = getattr(listener, "pid", None)
    return f"{name} (pid {pid})" if pid else str(name)


def conflict_to_dict(conflict: Any) -> dict:
    """Serialize a conflict into a JSON-friendly dict."""
    declarations = list(getattr(conflict, "declarations", []) or [])
    listener = getattr(conflict, "listener", None)
    kind = getattr(conflict, "kind", "unknown")
    return {
        "port": getattr(conflict, "port", None),
        "kind": getattr(kind, "value", kind),
        "severity": _severity_of(conflict),
        "declarations": [
            {
                "source": str(getattr(d, "source", "")),
                "service": getattr(d, "service", None),
                "line": getattr(d, "line", None),
                "host": getattr(d, "host", None),
            }
            for d in declarations
        ],
        "listener": None
        if listener is None
        else {
            "pid": getattr(listener, "pid", None),
            "process": getattr(listener, "process_name", None),
            "container": getattr(
                getattr(listener, "container", None), "name",
                getattr(listener, "container", None),
            ),
        },
    }


@dataclass
class CheckReport:
    """Aggregate result of a pre-flight check."""

    root: str
    declared_count: int
    listener_count: int
    conflicts: List[Any] = field(default_factory=list)
    live_enabled: bool = True

    @property
    def errors(self) -> List[Any]:
        return [c for c in self.conflicts if _severity_of(c) == "error"]

    @property
    def warnings(self) -> List[Any]:
        return [c for c in self.conflicts if _severity_of(c) == "warning"]

    def failed(self, strict: bool = False) -> bool:
        if self.errors:
            return True
        return strict and bool(self.warnings)

    def to_dict(self) -> dict:
        return {
            "root": self.root,
            "declared_ports": self.declared_count,
            "live_listeners": self.listener_count if self.live_enabled else None,
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "conflicts": [conflict_to_dict(c) for c in self.conflicts],
        }


class TextReporter:
    def __init__(self, stream: Optional[TextIO] = None, quiet: bool = False) -> None:
        self.stream = stream or sys.stdout
        self.quiet = quiet
        self.color = _supports_color(self.stream)

    def _paint(self, text: str, style: str) -> str:
        if not self.color:
            return text
        return f"{_COLORS[style]}{text}{_RESET}"

    def _write(self, text: str = "") -> None:
        self.stream.write(text + "\n")

    def render(self, report: CheckReport) -> None:
        if not report.conflicts:
            if not self.quiet:
                live = (
                    f", {report.listener_count} live listeners"
                    if report.live_enabled
                    else ""
                )
                self._write(
                    self._paint("✓ no port collisions", "ok")
                    + self._paint(
                        f"  ({report.declared_count} declared ports{live})", "dim"
                    )
                )
            return

        for conflict in sorted(
            report.conflicts, key=lambda c: getattr(c, "port", 0) or 0
        ):
            self._render_conflict(conflict)

        summary = f"{len(report.errors)} error(s), {len(report.warnings)} warning(s)"
        style = "error" if report.errors else "warning"
        self._write()
        self._write(self._paint(summary, style))

    def _render_conflict(self, conflict: Any) -> None:
        severity = _severity_of(conflict)
        style = "error" if severity == "error" else "warning"
        port = getattr(conflict, "port", "?")
        kind = getattr(conflict, "kind", "conflict")
        kind = getattr(kind, "value", kind)
        header = f"{severity.upper():<7} port {port}  [{kind}]"
        self._write(self._paint(header, style))
        for decl in getattr(conflict, "declarations", []) or []:
            self._write(f"    declared by {_describe_declaration(decl)}")
        listener = getattr(conflict, "listener", None)
        if listener is not None:
            self._write(f"    in use by   {_describe_listener(listener)}")


class JsonReporter:
    def __init__(self, stream: Optional[TextIO] = None) -> None:
        self.stream = stream or sys.stdout

    def render(self, report: CheckReport) -> None:
        json.dump(report.to_dict(), self.stream, indent=2, sort_keys=True)
        self.stream.write("\n")


def make_reporter(fmt: str, quiet: bool = False, stream: Optional[TextIO] = None):
    if fmt == "json":
        return JsonReporter(stream)
    return TextReporter(stream, quiet=quiet)


def filter_ignored(conflicts: Iterable[Any], ignored: Sequence[int]) -> List[Any]:
    ignored_set = set(ignored)
    return [c for c in conflicts if getattr(c, "port", None) not in ignored_set]
