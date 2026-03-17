"""Project-level configuration for portwarden.

Settings are resolved from (in order of precedence):

1. ``.portwarden.toml`` in the project root
2. ``[tool.portwarden]`` in ``pyproject.toml``
3. Built-in defaults
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - exercised only on older interpreters
    import tomli as tomllib

CONFIG_FILENAME = ".portwarden.toml"
PYPROJECT_FILENAME = "pyproject.toml"

DEFAULT_COMPOSE_GLOBS: Tuple[str, ...] = (
    "docker-compose*.yml",
    "docker-compose*.yaml",
    "compose*.yml",
    "compose*.yaml",
)
DEFAULT_ENV_FILES: Tuple[str, ...] = (".env",)
DEFAULT_PROCFILES: Tuple[str, ...] = ("Procfile",)
DEFAULT_REMAP_RANGE: Tuple[int, int] = (20000, 29999)
DEFAULT_OVERRIDE_FILENAME = "docker-compose.portwarden.yml"


class SettingsError(ValueError):
    """Raised when a configuration file contains invalid values."""


def default_registry_path() -> Path:
    """Return the per-machine registry location, honouring XDG_CONFIG_HOME."""
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / "portwarden" / "registry.json"


@dataclass(frozen=True)
class Settings:
    root: Path
    compose_globs: Tuple[str, ...] = DEFAULT_COMPOSE_GLOBS
    env_files: Tuple[str, ...] = DEFAULT_ENV_FILES
    procfiles: Tuple[str, ...] = DEFAULT_PROCFILES
    ignore_ports: frozenset = field(default_factory=frozenset)
    remap_range: Tuple[int, int] = DEFAULT_REMAP_RANGE
    override_filename: str = DEFAULT_OVERRIDE_FILENAME
    registry_path: Path = field(default_factory=default_registry_path)
    source: Optional[Path] = None


def _read_toml(path: Path) -> Dict[str, Any]:
    try:
        with path.open("rb") as fh:
            return tomllib.load(fh)
    except tomllib.TOMLDecodeError as exc:
        raise SettingsError(f"{path}: invalid TOML ({exc})") from exc


def _str_tuple(raw: Mapping[str, Any], key: str, default: Tuple[str, ...]) -> Tuple[str, ...]:
    value = raw.get(key)
    if value is None:
        return default
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise SettingsError(f"'{key}' must be a list of strings")
    return tuple(value)


def _validate_port(value: Any, key: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 65535:
        raise SettingsError(f"'{key}' contains invalid port {value!r}")
    return value


def _parse(raw: Mapping[str, Any], root: Path, source: Optional[Path]) -> Settings:
    ignore_raw = raw.get("ignore-ports", [])
    if not isinstance(ignore_raw, list):
        raise SettingsError("'ignore-ports' must be a list of integers")
    ignore_ports = frozenset(_validate_port(p, "ignore-ports") for p in ignore_raw)

    remap_range = DEFAULT_REMAP_RANGE
    if "remap-range" in raw:
        rr = raw["remap-range"]
        if not isinstance(rr, list) or len(rr) != 2:
            raise SettingsError("'remap-range' must be a two-element list [low, high]")
        low = _validate_port(rr[0], "remap-range")
        high = _validate_port(rr[1], "remap-range")
        if low > high:
            raise SettingsError("'remap-range' low bound exceeds high bound")
        remap_range = (low, high)

    override = raw.get("override-filename", DEFAULT_OVERRIDE_FILENAME)
    if not isinstance(override, str) or not override:
        raise SettingsError("'override-filename' must be a non-empty string")

    registry_raw = raw.get("registry-path")
    registry_path = (
        Path(os.path.expanduser(registry_raw)) if isinstance(registry_raw, str) else default_registry_path()
    )

    return Settings(
        root=root,
        compose_globs=_str_tuple(raw, "compose-globs", DEFAULT_COMPOSE_GLOBS),
        env_files=_str_tuple(raw, "env-files", DEFAULT_ENV_FILES),
        procfiles=_str_tuple(raw, "procfiles", DEFAULT_PROCFILES),
        ignore_ports=ignore_ports,
        remap_range=remap_range,
        override_filename=override,
        registry_path=registry_path,
        source=source,
    )


def load_settings(root: Path) -> Settings:
    """Load settings for the project rooted at ``root``."""
    root = root.resolve()

    dedicated = root / CONFIG_FILENAME
    if dedicated.is_file():
        data = _read_toml(dedicated)
        section = data.get("portwarden", data)
        return _parse(section, root, dedicated)

    pyproject = root / PYPROJECT_FILENAME
    if pyproject.is_file():
        data = _read_toml(pyproject)
        section = data.get("tool", {}).get("portwarden")
        if isinstance(section, dict):
            return _parse(section, root, pyproject)

    return Settings(root=root)


__all__: List[str] = [
    "Settings",
    "SettingsError",
    "default_registry_path",
    "load_settings",
]
