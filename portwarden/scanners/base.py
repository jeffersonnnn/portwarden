"""Common scanner abstractions.

Every static scanner (docker-compose, .env, Procfile, ...) implements the
:class:`Scanner` interface and registers itself via :func:`register`. The
scanning pipeline can then iterate the registry instead of hard-coding each
source type.
"""

from __future__ import annotations

import fnmatch
from abc import ABC, abstractmethod
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar, Dict, Iterable, List, Tuple, Type

if TYPE_CHECKING:  # pragma: no cover - imported for type hints only
    from portwarden.models import PortDeclaration


class ScannerError(Exception):
    """Raised when a source file cannot be parsed."""

    def __init__(self, path: Path, message: str) -> None:
        self.path = path
        self.message = message
        super().__init__(f"{path}: {message}")


class Scanner(ABC):
    """Base class for static port scanners.

    Subclasses declare a unique ``name`` and a tuple of filename glob
    ``patterns`` they know how to handle.
    """

    name: ClassVar[str] = ""
    patterns: ClassVar[Tuple[str, ...]] = ()

    def matches(self, path: Path) -> bool:
        """Return True if this scanner should handle ``path``."""
        filename = path.name
        return any(fnmatch.fnmatch(filename, pattern) for pattern in self.patterns)

    @abstractmethod
    def scan(self, path: Path) -> Iterable["PortDeclaration"]:
        """Yield port declarations found in ``path``.

        Implementations should raise :class:`ScannerError` for malformed
        input rather than letting parser-specific exceptions escape.
        """

    def __repr__(self) -> str:
        return f"<{type(self).__name__} name={self.name!r}>"


_REGISTRY: Dict[str, Type[Scanner]] = {}


def register(cls: Type[Scanner]) -> Type[Scanner]:
    """Class decorator adding a scanner to the global registry."""
    if not cls.name:
        raise ValueError(f"{cls.__name__} must define a non-empty 'name'")
    existing = _REGISTRY.get(cls.name)
    if existing is not None and existing is not cls:
        raise ValueError(
            f"scanner name {cls.name!r} already registered by {existing.__name__}"
        )
    _REGISTRY[cls.name] = cls
    return cls


def registered_scanners() -> List[Scanner]:
    """Instantiate every registered scanner, sorted by name."""
    return [_REGISTRY[name]() for name in sorted(_REGISTRY)]


def get_scanner(name: str) -> Scanner:
    """Return an instance of the scanner registered under ``name``."""
    try:
        return _REGISTRY[name]()
    except KeyError:
        known = ", ".join(sorted(_REGISTRY)) or "<none>"
        raise KeyError(f"unknown scanner {name!r} (known: {known})") from None
