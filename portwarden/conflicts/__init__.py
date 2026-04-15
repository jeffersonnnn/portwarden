"""Collision analysis between declared and live port usage.

This package sits between the static scanners (``portwarden.scanners``) and
the live inspectors (``portwarden.live``). It combines their output into a
single list of :class:`Collision` records that the CLI and the remapper act on.
"""

from portwarden.conflicts.detector import (
    Collision,
    CollisionKind,
    CollisionReport,
    DeclaredPortLike,
    LivePortLike,
    detect_collisions,
)

__all__ = [
    "Collision",
    "CollisionKind",
    "CollisionReport",
    "DeclaredPortLike",
    "LivePortLike",
    "detect_collisions",
]
