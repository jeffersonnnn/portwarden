"""Shared primitives for working with TCP/UDP port numbers and ranges.

These helpers were previously duplicated (in slightly different forms)
across the remap allocator and the registry. Centralising them keeps
validation and range semantics consistent: every range is inclusive on
both ends and always lies within the valid port space.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Iterator, List

MIN_PORT = 1
MAX_PORT = 65535

# Ports below this are privileged on most Unix systems and are never
# handed out automatically.
FIRST_UNPRIVILEGED_PORT = 1024


def is_valid_port(port: object) -> bool:
    """Return True if ``port`` is an int within the valid port space."""
    return isinstance(port, int) and not isinstance(port, bool) and MIN_PORT <= port <= MAX_PORT


@dataclass(frozen=True, order=True)
class PortRange:
    """An inclusive range of ports, e.g. ``PortRange(8000, 8099)``."""

    start: int
    end: int

    def __post_init__(self) -> None:
        if not is_valid_port(self.start) or not is_valid_port(self.end):
            raise ValueError(f"port range out of bounds: {self.start}-{self.end}")
        if self.start > self.end:
            raise ValueError(f"port range start exceeds end: {self.start}-{self.end}")

    @classmethod
    def single(cls, port: int) -> "PortRange":
        return cls(port, port)

    @classmethod
    def parse(cls, text: str) -> "PortRange":
        """Parse ``"8000-8099"`` or ``"8080"`` into a range."""
        raw = text.strip()
        if not raw:
            raise ValueError("empty port range")
        if "-" in raw:
            left, _, right = raw.partition("-")
            try:
                return cls(int(left.strip()), int(right.strip()))
            except ValueError as exc:
                raise ValueError(f"invalid port range: {text!r}") from exc
        try:
            return cls.single(int(raw))
        except ValueError as exc:
            raise ValueError(f"invalid port: {text!r}") from exc

    def __contains__(self, port: object) -> bool:
        return isinstance(port, int) and self.start <= port <= self.end

    def __iter__(self) -> Iterator[int]:
        return iter(range(self.start, self.end + 1))

    def __len__(self) -> int:
        return self.end - self.start + 1

    def __str__(self) -> str:
        if self.start == self.end:
            return str(self.start)
        return f"{self.start}-{self.end}"

    def overlaps(self, other: "PortRange") -> bool:
        return self.start <= other.end and other.start <= self.end

    def adjacent_or_overlapping(self, other: "PortRange") -> bool:
        return self.start <= other.end + 1 and other.start <= self.end + 1


def merge_ranges(ranges: Iterable[PortRange]) -> List[PortRange]:
    """Collapse overlapping or touching ranges into a sorted minimal list."""
    merged: List[PortRange] = []
    for current in sorted(ranges):
        if merged and merged[-1].adjacent_or_overlapping(current):
            last = merged[-1]
            merged[-1] = PortRange(last.start, max(last.end, current.end))
        else:
            merged.append(current)
    return merged


DEFAULT_REMAP_RANGE = PortRange(20000, 29999)
