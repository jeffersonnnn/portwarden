"""Static scanners that extract declared host ports from project files."""

from __future__ import annotations

import importlib
from typing import Tuple

from portwarden.scanners.base import (
    Scanner,
    ScannerError,
    get_scanner,
    register,
    registered_scanners,
)
from portwarden.scanners.discovery import discover, iter_project_files

BUILTIN_SCANNER_MODULES: Tuple[str, ...] = ("portwarden.scanners.compose",)


def load_builtin_scanners() -> None:
    """Import built-in scanner modules so they can self-register.

    Imports are deferred to avoid circular imports between scanner modules
    and this package.
    """
    for module_name in BUILTIN_SCANNER_MODULES:
        importlib.import_module(module_name)


__all__ = [
    "BUILTIN_SCANNER_MODULES",
    "Scanner",
    "ScannerError",
    "discover",
    "get_scanner",
    "iter_project_files",
    "load_builtin_scanners",
    "register",
    "registered_scanners",
]
