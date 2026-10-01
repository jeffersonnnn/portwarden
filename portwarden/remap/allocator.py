"""Free-port allocation used by auto-remap mode.

The allocator walks one or more candidate ranges and hands out ports that are
neither already claimed (declared, live, or registry-reserved) nor rejected by
a probe function. By default the probe attempts a real bind on localhost, but
it can be swapped out (or disabled) so planning stays deterministic in tests
and dry runs.

When a *preferred* port is supplied (typically the port that collided), the
allocator first tries to keep its trailing digits recognisable: remapping
``5432`` into ``20000-29999`` starts searching at ``25432``.
"""

from __future__ import annotations

import socket
from dataclasses import dataclass, field
from typing import Callable, Iterable, Iterator, Optional

DEFAULT_RANGE_START = 20000
DEFAULT_RANGE_END = 29999

MIN_PORT = 1
MAX_PORT = 65535

ProbeFn = Callable[[int], bool]


class AllocationError(RuntimeError):
    """Raised when no free port can be found in the configured ranges."""


@dataclass(frozen=True)
class PortRange:
    """An inclusive range of TCP ports."""

    start: int
    end: int

    def __post_init__(self) -> None:
        if not (MIN_PORT <= self.start <= MAX_PORT and MIN_PORT <= self.end <= MAX_PORT):
            raise ValueError(
                f"port range {self.start}-{self.end} outside {MIN_PORT}-{MAX_PORT}"
            )
        if self.start > self.end:
            raise ValueError(f"port range start {self.start} exceeds end {self.end}")

    @classmethod
    def parse(cls, text: str) -> "PortRange":
        """Parse ``"20000-20999"`` or a single port ``"8080"``."""
        raw = text.strip()
        if not raw:
            raise ValueError("empty port range")
        if "-" in raw:
            lo, _, hi = raw.partition("-")
            try:
                return cls(int(lo.strip()), int(hi.strip()))
            except ValueError as exc:
                raise ValueError(f"invalid port range: {text!r}") from exc
        try:
            port = int(raw)
        except ValueError as exc:
            raise ValueError(f"invalid port range: {text!r}") from exc
        return cls(port, port)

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


DEFAULT_RANGE = PortRange(DEFAULT_RANGE_START, DEFAULT_RANGE_END)


def is_bindable(port: int, host: str = "127.0.0.1") -> bool:
    """Return True if a TCP socket can currently bind to ``host:port``."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


@dataclass
class PortAllocator:
    """Stateful allocator that never hands out the same port twice."""

    ranges: list[PortRange] = field(default_factory=lambda: [DEFAULT_RANGE])
    taken: set[int] = field(default_factory=set)
    probe: Optional[ProbeFn] = is_bindable

    def __post_init__(self) -> None:
        if not self.ranges:
            raise ValueError("PortAllocator requires at least one range")
        self.taken = set(self.taken)

    def reserve(self, ports: Iterable[int] | int) -> None:
        """Mark ports as unavailable without allocating them."""
        if isinstance(ports, int):
            self.taken.add(ports)
        else:
            self.taken.update(ports)

    def is_available(self, port: int) -> bool:
        if port in self.taken:
            return False
        if self.probe is not None and not self.probe(port):
            return False
        return True

    def candidates(self, preferred: Optional[int] = None) -> Iterator[int]:
        """Yield candidate ports in search order, without duplicates."""
        seen: set[int] = set()
        for rng in self.ranges:
            size = len(rng)
            offset = self._start_offset(rng, preferred)
            for i in range(size):
                port = rng.start + (offset + i) % size
                if port not in seen:
                    seen.add(port)
                    yield port

    def allocate(self, preferred: Optional[int] = None) -> int:
        """Claim and return the next free port."""
        for port in self.candidates(preferred):
            if self.is_available(port):
                self.taken.add(port)
                return port
        spans = ", ".join(str(r) for r in self.ranges)
        raise AllocationError(f"no free port available in {spans}")

    def allocate_many(self, count: int) -> list[int]:
        """Claim ``count`` ports; on failure nothing is claimed."""
        if count < 0:
            raise ValueError("count must be non-negative")
        snapshot = set(self.taken)
        try:
            return [self.allocate() for _ in range(count)]
        except AllocationError:
            self.taken = snapshot
            raise

    @staticmethod
    def _start_offset(rng: PortRange, preferred: Optional[int]) -> int:
        if preferred is None:
            return 0
        if preferred in rng:
            return preferred - rng.start
        return preferred % len(rng)


def allocate_port(
    occupied: Iterable[int],
    port_range: Optional[PortRange] = None,
    preferred: Optional[int] = None,
    probe: Optional[ProbeFn] = is_bindable,
) -> int:
    """Functional convenience wrapper for a one-off allocation."""
    allocator = PortAllocator(
        ranges=[port_range or DEFAULT_RANGE],
        taken=set(occupied),
        probe=probe,
    )
    return allocator.allocate(preferred)


__all__ = [
    "AllocationError",
    "DEFAULT_RANGE",
    "PortAllocator",
    "PortRange",
    "allocate_port",
    "is_bindable",
]
