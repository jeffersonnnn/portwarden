"""Build a remap plan from a list of conflicting host-port bindings."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Optional

from portwarden.remap.allocator import AllocationError, PortAllocator


@dataclass(frozen=True)
class RemapRequest:
    """A single host port binding that needs to move."""

    service: str
    host_port: int
    container_port: Optional[int] = None
    source: Optional[str] = None
    protocol: str = "tcp"


@dataclass(frozen=True)
class RemapEntry:
    request: RemapRequest
    new_host_port: int

    @property
    def old_host_port(self) -> int:
        return self.request.host_port

    def describe(self) -> str:
        where = f" ({self.request.source})" if self.request.source else ""
        return (
            f"{self.request.service}{where}: "
            f"{self.old_host_port} -> {self.new_host_port}/{self.request.protocol}"
        )


@dataclass
class RemapPlan:
    entries: list[RemapEntry] = field(default_factory=list)
    failures: list[tuple[RemapRequest, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.failures

    def __bool__(self) -> bool:
        return bool(self.entries)

    def for_service(self, service: str) -> list[RemapEntry]:
        return [e for e in self.entries if e.request.service == service]

    def mapping(self) -> dict[tuple[str, int], int]:
        """Return ``{(service, old_port): new_port}`` for quick lookups."""
        return {
            (e.request.service, e.old_host_port): e.new_host_port
            for e in self.entries
        }


def plan_remaps(
    requests: Iterable[RemapRequest],
    allocator: PortAllocator,
) -> RemapPlan:
    """Allocate a new host port for every request.

    Requests are processed in a stable order (service name, then original
    port) so repeated runs against the same state produce the same plan.
    Duplicate requests for the same service/port/protocol collapse into one
    entry. Allocation failures are collected instead of aborting the whole
    plan so callers can report every problem at once.
    """
    plan = RemapPlan()
    seen: set[tuple[str, int, str]] = set()

    ordered = sorted(requests, key=lambda r: (r.service, r.host_port, r.protocol))
    for request in ordered:
        key = (request.service, request.host_port, request.protocol)
        if key in seen:
            continue
        seen.add(key)
        try:
            new_port = allocator.allocate(preferred=request.host_port)
        except AllocationError as exc:
            plan.failures.append((request, str(exc)))
            continue
        plan.entries.append(RemapEntry(request=request, new_host_port=new_port))

    return plan
