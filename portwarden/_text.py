"""Small text-formatting helpers for human-facing output.

These helpers keep reports and CLI messages compact and consistent.
For example, a long list of reserved or conflicting ports is rendered
as ``3000-3004, 8080`` instead of seven separate numbers.
"""

from __future__ import annotations

from typing import Iterable, List, Optional, Tuple

MIN_PORT = 0
MAX_PORT = 65535

PortRange = Tuple[int, int]


def plural(count: int, singular: str, plural_form: Optional[str] = None) -> str:
    """Return ``count`` followed by the correctly pluralised noun.

    >>> plural(1, "conflict")
    '1 conflict'
    >>> plural(3, "process", "processes")
    '3 processes'
    """
    if count == 1:
        word = singular
    else:
        word = plural_form if plural_form is not None else singular + "s"
    return f"{count} {word}"


def _validate_port(port: int) -> int:
    if isinstance(port, bool) or not isinstance(port, int):
        raise TypeError(f"port must be an int, got {type(port).__name__}")
    if not MIN_PORT <= port <= MAX_PORT:
        raise ValueError(f"port {port} is outside {MIN_PORT}-{MAX_PORT}")
    return port


def collapse_ports(ports: Iterable[int]) -> List[PortRange]:
    """Collapse ports into sorted, inclusive ``(start, end)`` ranges.

    Duplicates are ignored and consecutive ports are merged.

    >>> collapse_ports([8080, 3001, 3000, 3002, 3000])
    [(3000, 3002), (8080, 8080)]
    """
    unique = sorted({_validate_port(p) for p in ports})
    ranges: List[PortRange] = []
    for port in unique:
        if ranges and port == ranges[-1][1] + 1:
            start, _ = ranges[-1]
            ranges[-1] = (start, port)
        else:
            ranges.append((port, port))
    return ranges


def format_range(start: int, end: int) -> str:
    """Render a single inclusive range as ``start`` or ``start-end``."""
    return str(start) if start == end else f"{start}-{end}"


def format_ports(ports: Iterable[int], max_items: Optional[int] = None) -> str:
    """Render ports as a compact comma-separated list of ranges.

    When ``max_items`` is given and more segments exist, the output is
    shortened with a trailing ``(+N more)`` marker.

    >>> format_ports([3000, 3001, 3002, 8080])
    '3000-3002, 8080'
    >>> format_ports([1, 3, 5, 7], max_items=2)
    '1, 3, ... (+2 more)'
    """
    if max_items is not None and max_items < 1:
        raise ValueError("max_items must be at least 1")
    segments = [format_range(start, end) for start, end in collapse_ports(ports)]
    if not segments:
        return "-"
    if max_items is not None and len(segments) > max_items:
        hidden = len(segments) - max_items
        return ", ".join(segments[:max_items]) + f", ... (+{hidden} more)"
    return ", ".join(segments)


def truncate(text: str, width: int) -> str:
    """Shorten ``text`` to ``width`` characters, marking the cut with ``...``."""
    if width < 0:
        raise ValueError("width must be non-negative")
    if len(text) <= width:
        return text
    if width <= 3:
        return text[:width]
    return text[: width - 3] + "..."
