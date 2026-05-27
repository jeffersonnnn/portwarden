"""Free-port allocation within a configurable range.

The allocator combines two sources of truth:

* a static ``reserved`` set (ports declared by compose/env/Procfile files or
  already observed in use by the live socket inspector), and
* an optional live probe that attempts to bind the port on the loopback
  interface, catching anything that appeared after the last scan.

Ports handed out by an allocator are remembered so a single remap run never
assigns the same port twice.
"""

from __future__ import annotations

import errno
import socket
from typing import Callable, Iterable, Iterator, Optional

DEFAULT_RANGE_START = 20000
DEFAULT_RANGE_END = 29999

MIN_PORT = 1024
MAX_PORT = 65535

Probe = Callable[[int], bool]


class AllocationError(RuntimeError):
    """Raised when no suitable free port can be found in the range."""


def tcp_bind_probe(port: int, host: str = "127.0.0.1") -> bool:
    """Return True if ``port`` can currently be bound on ``host``.

    ``SO_REUSEADDR`` is deliberately *not* set so that sockets lingering in
    TIME_WAIT are treated as busy; handing those out tends to produce flaky
    "address already in use" errors when the container starts.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
        except OSError as exc:
            if exc.errno in (errno.EADDRINUSE, errno.EACCES):
                return False
            raise
    return True


class PortAllocator:
    """Hands out unused ports from ``[start, end]`` (inclusive)."""

    def __init__(
        self,
        start: int = DEFAULT_RANGE_START,
        end: int = DEFAULT_RANGE_END,
        reserved: Optional[Iterable[int]] = None,
        probe: Optional[Probe] = tcp_bind_probe,
    ) -> None:
        if start > end:
            raise ValueError(f"invalid port range {start}-{end}: start > end")
        if start < MIN_PORT or end > MAX_PORT:
            raise ValueError(
                f"port range {start}-{end} must lie within {MIN_PORT}-{MAX_PORT}"
            )
        self.start = start
        self.end = end
        self._reserved: set[int] = set(reserved or ())
        self._allocated: set[int] = set()
        self._probe = probe

    # ------------------------------------------------------------------ state

    @property
    def allocated(self) -> frozenset[int]:
        return frozenset(self._allocated)

    def reserve(self, *ports: int) -> None:
        """Mark additional ports as unavailable."""
        self._reserved.update(ports)

    def in_range(self, port: int) -> bool:
        return self.start <= port <= self.end

    def is_available(self, port: int) -> bool:
        if not self.in_range(port):
            return False
        if port in self._reserved or port in self._allocated:
            return False
        if self._probe is not None and not self._probe(port):
            # Remember the result so we don't probe it again this run.
            self._reserved.add(port)
            return False
        return True

    # ------------------------------------------------------------ allocation

    def _candidates(self, preferred: Optional[int]) -> Iterator[int]:
        """Yield candidate ports, most desirable first.

        When a preferred (original) port is given we first try ports that
        keep its trailing digits recognisable, e.g. 5432 -> 25432, so that
        developers can still guess which service a remapped port belongs to.
        """
        seen: set[int] = set()
        if preferred is not None:
            span = self.end - self.start + 1
            for modulus in (10000, 1000, 100):
                if modulus > span:
                    continue
                base = self.start - (self.start % modulus)
                candidate = base + (preferred % modulus)
                while candidate <= self.end:
                    if candidate >= self.start and candidate not in seen:
                        seen.add(candidate)
                        yield candidate
                    candidate += modulus
        for port in range(self.start, self.end + 1):
            if port not in seen:
                yield port

    def allocate(self, preferred: Optional[int] = None) -> int:
        """Return a free port, favouring one that resembles ``preferred``."""
        for port in self._candidates(preferred):
            if self.is_available(port):
                self._allocated.add(port)
                return port
        raise AllocationError(
            f"no free port available in range {self.start}-{self.end}"
        )

    def allocate_block(self, size: int) -> range:
        """Return a contiguous block of ``size`` free ports.

        Useful for services that publish a port range (e.g. ``"7000-7005:7000-7005"``).
        """
        if size < 1:
            raise ValueError("block size must be at least 1")
        port = self.start
        while port + size - 1 <= self.end:
            block = range(port, port + size)
            blocker = next((p for p in block if not self.is_available(p)), None)
            if blocker is None:
                self._allocated.update(block)
                return block
            port = blocker + 1
        raise AllocationError(
            f"no contiguous block of {size} ports in range {self.start}-{self.end}"
        )

    def release(self, port: int) -> None:
        """Return a previously allocated port to the pool."""
        self._allocated.discard(port)
