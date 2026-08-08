"""Allocation of free host ports for remapping conflicting services.

The allocator is deliberately free of any I/O: callers feed it the set of
ports already known to be occupied (from static scans, live sockets and
registry reservations) and it hands out ports from the configured ranges
that are guaranteed not to collide with each other or with that set.
"""

from __future__ import annotations

from typing import Iterable, Iterator, List, Optional, Sequence, Set

from portwarden.ports import (
    DEFAULT_REMAP_RANGE,
    FIRST_UNPRIVILEGED_PORT,
    PortRange,
    is_valid_port,
    merge_ranges,
)


class AllocationError(RuntimeError):
    """Raised when no free port is available in the configured ranges."""


class PortAllocator:
    """Hand out unique free ports from one or more candidate ranges."""

    def __init__(
        self,
        occupied: Iterable[int] = (),
        ranges: Optional[Sequence[PortRange]] = None,
        excluded: Iterable[PortRange] = (),
    ) -> None:
        self._taken: Set[int] = {p for p in occupied if is_valid_port(p)}
        self._ranges: List[PortRange] = merge_ranges(ranges or (DEFAULT_REMAP_RANGE,))
        self._excluded: List[PortRange] = merge_ranges(excluded)

    @property
    def ranges(self) -> List[PortRange]:
        return list(self._ranges)

    @property
    def taken(self) -> Set[int]:
        return set(self._taken)

    def _is_excluded(self, port: int) -> bool:
        return any(port in rng for rng in self._excluded)

    def is_free(self, port: int) -> bool:
        """Return True if ``port`` may be handed out by this allocator."""
        return (
            is_valid_port(port)
            and port >= FIRST_UNPRIVILEGED_PORT
            and port not in self._taken
            and not self._is_excluded(port)
        )

    def reserve(self, port: int) -> None:
        """Mark ``port`` as occupied without allocating it."""
        if not is_valid_port(port):
            raise ValueError(f"invalid port: {port!r}")
        self._taken.add(port)

    def candidates(self) -> Iterator[int]:
        """Yield currently free ports in range order."""
        for rng in self._ranges:
            for port in rng:
                if self.is_free(port):
                    yield port

    def allocate(self, preferred: Optional[int] = None) -> int:
        """Allocate a port, honouring ``preferred`` when it is free.

        A preferred port is accepted even if it lies outside the candidate
        ranges, since keeping a service on its original port is always the
        least surprising outcome.
        """
        if preferred is not None and self.is_free(preferred):
            self._taken.add(preferred)
            return preferred
        for port in self.candidates():
            self._taken.add(port)
            return port
        spans = ", ".join(str(r) for r in self._ranges) or "<none>"
        raise AllocationError(f"no free ports available in {spans}")

    def allocate_many(self, count: int) -> List[int]:
        """Allocate ``count`` ports atomically; nothing is taken on failure."""
        if count < 0:
            raise ValueError("count must be non-negative")
        picked: List[int] = []
        for port in self.candidates():
            if len(picked) == count:
                break
            picked.append(port)
        if len(picked) < count:
            raise AllocationError(
                f"requested {count} ports but only {len(picked)} are free"
            )
        self._taken.update(picked)
        return picked


def find_free_port(
    occupied: Iterable[int],
    start: int = DEFAULT_REMAP_RANGE.start,
    end: int = DEFAULT_REMAP_RANGE.end,
) -> int:
    """Backwards-compatible helper returning the first free port in a range."""
    return PortAllocator(occupied, ranges=[PortRange(start, end)]).allocate()
