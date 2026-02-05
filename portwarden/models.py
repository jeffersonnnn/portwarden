"""Core data models shared by scanners, the live inspector, and the resolver."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Iterable, List, Optional, Tuple

MIN_PORT = 1
MAX_PORT = 65535


class Protocol(str, Enum):
    """Transport protocol a port is bound on."""

    TCP = "tcp"
    UDP = "udp"


class SourceKind(str, Enum):
    """Where a port declaration or occupation was discovered."""

    COMPOSE = "compose"
    ENV = "env"
    PROCFILE = "procfile"
    PROCESS = "process"
    CONTAINER = "container"

    @property
    def is_static(self) -> bool:
        return self in (SourceKind.COMPOSE, SourceKind.ENV, SourceKind.PROCFILE)


def validate_port(port: int) -> int:
    """Return ``port`` if it is a valid TCP/UDP port number, else raise ValueError."""
    if isinstance(port, bool) or not isinstance(port, int):
        raise ValueError(f"port must be an integer, got {port!r}")
    if not MIN_PORT <= port <= MAX_PORT:
        raise ValueError(f"port {port} outside valid range {MIN_PORT}-{MAX_PORT}")
    return port


@dataclass(frozen=True)
class PortBinding:
    """A single host port claimed by some source.

    ``origin`` identifies the concrete location: a file path for static
    sources, or a process/container identifier for live sources. ``label``
    is a human-friendly name such as a compose service or Procfile entry.
    """

    port: int
    source: SourceKind
    origin: str
    label: Optional[str] = None
    protocol: Protocol = Protocol.TCP
    host_ip: str = "0.0.0.0"
    pid: Optional[int] = None
    line: Optional[int] = None

    def __post_init__(self) -> None:
        validate_port(self.port)

    @property
    def key(self) -> Tuple[int, Protocol]:
        """Identity used when grouping bindings for collision detection."""
        return (self.port, self.protocol)

    def describe(self) -> str:
        where = self.origin if self.line is None else f"{self.origin}:{self.line}"
        name = f" ({self.label})" if self.label else ""
        return f"{self.port}/{self.protocol.value} [{self.source.value}] {where}{name}"


@dataclass
class Collision:
    """Two or more bindings competing for the same host port and protocol."""

    port: int
    protocol: Protocol
    bindings: List[PortBinding] = field(default_factory=list)

    @property
    def involves_live(self) -> bool:
        return any(not b.source.is_static for b in self.bindings)

    @property
    def remappable(self) -> List[PortBinding]:
        """Bindings portwarden is allowed to rewrite (static declarations only)."""
        return [b for b in self.bindings if b.source.is_static]

    def describe(self) -> str:
        lines = [f"Port {self.port}/{self.protocol.value} claimed {len(self.bindings)} times:"]
        lines.extend(f"  - {b.describe()}" for b in self.bindings)
        return "\n".join(lines)


def find_collisions(bindings: Iterable[PortBinding]) -> List[Collision]:
    """Group bindings by (port, protocol) and return groups with more than one claimant.

    Bindings with an identical source and origin are treated as a single
    claim so that a scanner reporting the same declaration twice does not
    produce a false positive.
    """
    groups: Dict[Tuple[int, Protocol], List[PortBinding]] = {}
    seen: set = set()
    for binding in bindings:
        dedupe = (binding.key, binding.source, binding.origin, binding.label)
        if dedupe in seen:
            continue
        seen.add(dedupe)
        groups.setdefault(binding.key, []).append(binding)

    collisions = [
        Collision(port=port, protocol=proto, bindings=items)
        for (port, proto), items in groups.items()
        if len(items) > 1
    ]
    collisions.sort(key=lambda c: (c.port, c.protocol.value))
    return collisions
