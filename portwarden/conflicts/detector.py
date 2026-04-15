"""Core collision detection logic.

The detector is deliberately decoupled from the concrete scanner and live
models: it only relies on the small structural protocols defined below. This
keeps the analysis layer easy to test with plain fixtures and lets new
scanners plug in without touching this module.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable, Optional, Protocol, Sequence, Tuple, runtime_checkable


@runtime_checkable
class DeclaredPortLike(Protocol):
    """A host port declared in a static definition (compose, .env, Procfile)."""

    host_port: int
    protocol: str
    project: str
    source: str


@runtime_checkable
class LivePortLike(Protocol):
    """A port currently bound on the machine."""

    port: int
    protocol: str
    pid: Optional[int]
    owner: str


class CollisionKind(str, Enum):
    """Classification of a detected port collision."""

    # Two or more static declarations claim the same host port.
    DECLARED_VS_DECLARED = "declared-declared"
    # A static declaration targets a port that is already bound live.
    DECLARED_VS_LIVE = "declared-live"


@dataclass(frozen=True)
class Collision:
    """A single port conflict and everything involved in it."""

    port: int
    protocol: str
    kind: CollisionKind
    declared: Tuple[DeclaredPortLike, ...] = ()
    live: Tuple[LivePortLike, ...] = ()

    @property
    def projects(self) -> Tuple[str, ...]:
        return tuple(sorted({d.project for d in self.declared}))

    def describe(self) -> str:
        parts = [f"{d.project} ({d.source})" for d in self.declared]
        parts.extend(
            f"{lp.owner}" + (f" [pid {lp.pid}]" if lp.pid is not None else "")
            for lp in self.live
        )
        return f"{self.port}/{self.protocol}: " + " vs ".join(parts)


@dataclass
class CollisionReport:
    """Aggregated result of a detection pass."""

    collisions: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.collisions

    def by_kind(self, kind: CollisionKind) -> list:
        return [c for c in self.collisions if c.kind is kind]

    def ports(self) -> set:
        return {c.port for c in self.collisions}

    def __len__(self) -> int:
        return len(self.collisions)

    def __iter__(self):
        return iter(self.collisions)


def _key(port: int, protocol: str) -> Tuple[int, str]:
    return port, (protocol or "tcp").lower()


def detect_collisions(
    declared: Iterable[DeclaredPortLike],
    live: Sequence[LivePortLike] = (),
    *,
    ignore_projects: Iterable[str] = (),
) -> CollisionReport:
    """Compare declared ports against each other and against live sockets.

    ``ignore_projects`` lets callers exclude projects whose own running
    containers would otherwise be reported as colliding with their own
    declarations (e.g. when checking a stack that is already up).
    """
    ignored = set(ignore_projects)

    declared_index = defaultdict(list)
    for decl in declared:
        declared_index[_key(decl.host_port, decl.protocol)].append(decl)

    live_index = defaultdict(list)
    for lp in live:
        live_index[_key(lp.port, lp.protocol)].append(lp)

    report = CollisionReport()

    for (port, proto), decls in sorted(declared_index.items()):
        distinct_projects = {d.project for d in decls}
        if len(decls) > 1 and len(distinct_projects) > 1:
            report.collisions.append(
                Collision(
                    port=port,
                    protocol=proto,
                    kind=CollisionKind.DECLARED_VS_DECLARED,
                    declared=tuple(decls),
                )
            )

        relevant = [d for d in decls if d.project not in ignored]
        bound = live_index.get((port, proto))
        if relevant and bound:
            report.collisions.append(
                Collision(
                    port=port,
                    protocol=proto,
                    kind=CollisionKind.DECLARED_VS_LIVE,
                    declared=tuple(relevant),
                    live=tuple(bound),
                )
            )

    return report
