"""Core data models shared across scanners, inspectors and resolvers."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Iterable, Optional


class SourceKind(str, Enum):
    """Where a port declaration or occupation was discovered."""

    COMPOSE = "compose"
    ENV = "env"
    PROCFILE = "procfile"
    LIVE = "live"


class Protocol(str, Enum):
    TCP = "tcp"
    UDP = "udp"

    @classmethod
    def parse(cls, value: Optional[str]) -> "Protocol":
        if not value:
            return cls.TCP
        try:
            return cls(value.strip().lower())
        except ValueError as exc:
            raise ValueError(f"unsupported protocol: {value!r}") from exc


@dataclass(frozen=True)
class PortDeclaration:
    """A single host port claimed by some source.

    ``container_port`` is only meaningful for container-backed sources such as
    docker-compose services. ``host_ip`` is ``None`` when the port is bound on
    all interfaces.
    """

    host_port: int
    source: SourceKind
    protocol: Protocol = Protocol.TCP
    container_port: Optional[int] = None
    host_ip: Optional[str] = None
    file: Optional[Path] = None
    service: Optional[str] = None
    raw: Optional[str] = None

    def __post_init__(self) -> None:
        if not 0 < self.host_port < 65536:
            raise ValueError(f"host port out of range: {self.host_port}")
        if self.container_port is not None and not 0 < self.container_port < 65536:
            raise ValueError(f"container port out of range: {self.container_port}")

    @property
    def key(self) -> tuple[int, Protocol]:
        """Identity used for collision detection."""
        return (self.host_port, self.protocol)

    def describe(self) -> str:
        origin = self.source.value
        if self.file is not None:
            origin = f"{origin}:{self.file}"
        if self.service:
            origin = f"{origin} [{self.service}]"
        bind = f"{self.host_ip}:" if self.host_ip else ""
        target = f" -> {self.container_port}" if self.container_port else ""
        return f"{bind}{self.host_port}/{self.protocol.value}{target} ({origin})"


@dataclass
class Collision:
    """Two or more declarations claiming the same host port and protocol."""

    port: int
    protocol: Protocol
    declarations: list[PortDeclaration] = field(default_factory=list)

    def describe(self) -> str:
        lines = [f"port {self.port}/{self.protocol.value} claimed {len(self.declarations)} times:"]
        lines.extend(f"  - {decl.describe()}" for decl in self.declarations)
        return "\n".join(lines)


def _binds_overlap(a: PortDeclaration, b: PortDeclaration) -> bool:
    """Wildcard binds overlap everything; specific IPs only overlap themselves."""
    wildcard = {None, "0.0.0.0", "::", ""}
    if a.host_ip in wildcard or b.host_ip in wildcard:
        return True
    return a.host_ip == b.host_ip


def find_collisions(declarations: Iterable[PortDeclaration]) -> list[Collision]:
    """Group declarations by (port, protocol) and return overlapping groups."""
    grouped: dict[tuple[int, Protocol], list[PortDeclaration]] = defaultdict(list)
    for decl in declarations:
        grouped[decl.key].append(decl)

    collisions: list[Collision] = []
    for (port, protocol), decls in sorted(grouped.items(), key=lambda item: (item[0][0], item[0][1].value)):
        if len(decls) < 2:
            continue
        overlapping = any(
            _binds_overlap(decls[i], decls[j])
            for i in range(len(decls))
            for j in range(i + 1, len(decls))
        )
        if overlapping:
            collisions.append(Collision(port=port, protocol=protocol, declarations=list(decls)))
    return collisions
