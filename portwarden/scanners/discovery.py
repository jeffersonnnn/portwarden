"""Locate files in a project tree that scanners can process."""

from __future__ import annotations

import os
from pathlib import Path
from typing import FrozenSet, Iterator, List, Sequence, Tuple

from portwarden.scanners.base import Scanner

DEFAULT_IGNORED_DIRS: FrozenSet[str] = frozenset(
    {
        ".git",
        ".hg",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".tox",
        ".mypy_cache",
        "dist",
        "build",
    }
)


def iter_project_files(
    root: Path,
    max_depth: int = 4,
    ignored_dirs: FrozenSet[str] = DEFAULT_IGNORED_DIRS,
) -> Iterator[Path]:
    """Walk ``root`` yielding regular files, skipping ignored directories.

    ``max_depth`` limits recursion so large monorepos stay fast; a depth of
    0 means only files directly inside ``root``.
    """
    root = root.resolve()
    base_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        depth = len(current.parts) - base_depth
        if depth >= max_depth:
            dirnames[:] = []
        else:
            dirnames[:] = sorted(d for d in dirnames if d not in ignored_dirs)
        for filename in sorted(filenames):
            yield current / filename


def discover(
    root: Path,
    scanners: Sequence[Scanner],
    max_depth: int = 4,
) -> List[Tuple[Scanner, Path]]:
    """Pair each matching file under ``root`` with the scanners that accept it."""
    matches: List[Tuple[Scanner, Path]] = []
    for path in iter_project_files(root, max_depth=max_depth):
        for scanner in scanners:
            if scanner.matches(path):
                matches.append((scanner, path))
    return matches
