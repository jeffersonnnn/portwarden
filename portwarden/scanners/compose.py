"""Extract published host ports from docker-compose files.

Supports both the short (``"127.0.0.1:8080:80/udp"``) and long
(``{target: 80, published: 8080}``) port syntaxes, port ranges, and the
subset of variable interpolation that compose itself understands
(``$VAR``, ``${VAR}``, ``${VAR:-default}``, ``${VAR-default}`` and ``$$``).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Mapping, Optional

import yaml

from portwarden.models import PortDeclaration, Protocol, SourceKind

COMPOSE_FILENAMES = (
    "compose.yaml",
    "compose.yml",
    "docker-compose.yaml",
    "docker-compose.yml",
)

_OVERRIDE_GLOBS = (
    "compose.*.yaml",
    "compose.*.yml",
    "docker-compose.*.yaml",
    "docker-compose.*.yml",
)

_INTERPOLATION = re.compile(
    r"\$\$"
    r"|\$\{(?P<braced>[A-Za-z_][A-Za-z0-9_]*)(?:(?P<op>:?-)(?P<default>[^}]*))?\}"
    r"|\$(?P<bare>[A-Za-z_][A-Za-z0-9_]*)"
)


class ComposeParseError(ValueError):
    """Raised when a compose file or port spec cannot be understood."""


def interpolate(value: str, env: Mapping[str, str]) -> str:
    """Apply compose-style variable interpolation to ``value``."""

    def _replace(match: re.Match[str]) -> str:
        text = match.group(0)
        if text == "$$":
            return "$"
        name = match.group("braced") or match.group("bare")
        current = env.get(name)
        op = match.group("op")
        default = match.group("default") or ""
        if op == ":-":
            return current if current else default
        if op == "-":
            return current if current is not None else default
        return current or ""

    return _INTERPOLATION.sub(_replace, value)


def _parse_port_number(value: str, spec: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise ComposeParseError(f"invalid port {value!r} in {spec!r}") from exc
    if not 0 < port < 65536:
        raise ComposeParseError(f"port {port} out of range in {spec!r}")
    return port


def _parse_range(value: str, spec: str) -> list[int]:
    if "-" in value:
        start_s, end_s = value.split("-", 1)
        start = _parse_port_number(start_s, spec)
        end = _parse_port_number(end_s, spec)
        if end < start:
            raise ComposeParseError(f"descending port range in {spec!r}")
        return list(range(start, end + 1))
    return [_parse_port_number(value, spec)]


def parse_port_spec(spec: str) -> list[tuple[Optional[str], int, int, Protocol]]:
    """Parse a short-syntax port spec.

    Returns a list of ``(host_ip, host_port, container_port, protocol)``
    tuples. Specs that do not publish a fixed host port (e.g. ``"80"`` or
    ``"127.0.0.1::80"``) yield an empty list since docker assigns an
    ephemeral port that cannot collide deterministically.
    """
    original = spec
    spec = spec.strip()
    protocol = Protocol.TCP
    if "/" in spec:
        spec, proto = spec.rsplit("/", 1)
        try:
            protocol = Protocol.parse(proto)
        except ValueError as exc:
            raise ComposeParseError(str(exc)) from exc

    host_ip: Optional[str] = None
    if spec.startswith("["):
        end = spec.find("]")
        if end == -1 or spec[end + 1 : end + 2] != ":":
            raise ComposeParseError(f"malformed IPv6 binding in {original!r}")
        host_ip = spec[1:end]
        parts = spec[end + 2 :].split(":")
        if len(parts) != 2:
            raise ComposeParseError(f"malformed port spec {original!r}")
        host_part, container_part = parts
    else:
        parts = spec.split(":")
        if len(parts) == 1:
            return []
        if len(parts) == 2:
            host_part, container_part = parts
        elif len(parts) == 3:
            host_ip, host_part, container_part = parts
            host_ip = host_ip or None
        else:
            raise ComposeParseError(f"malformed port spec {original!r}")

    if not host_part:
        return []

    host_ports = _parse_range(host_part, original)
    container_ports = _parse_range(container_part, original)

    if len(container_ports) == 1:
        container_ports = container_ports * len(host_ports)
    elif len(container_ports) != len(host_ports):
        raise ComposeParseError(f"mismatched port range lengths in {original!r}")

    return [
        (host_ip, host, container, protocol)
        for host, container in zip(host_ports, container_ports)
    ]


def _long_syntax(entry: Mapping[str, Any], env: Mapping[str, str]) -> list[tuple[Optional[str], int, int, Protocol]]:
    published = entry.get("published")
    target = entry.get("target")
    if target is None:
        raise ComposeParseError(f"long-syntax port missing 'target': {dict(entry)!r}")
    if published in (None, ""):
        return []
    host_ip = entry.get("host_ip") or None
    protocol = entry.get("protocol") or "tcp"
    spec = f"{published}:{target}/{protocol}"
    spec = interpolate(spec, env)
    if host_ip:
        ip = interpolate(str(host_ip), env)
        spec = f"[{ip}]:{spec}" if ":" in ip else f"{ip}:{spec}"
    return parse_port_spec(spec)


def _load_dotenv(directory: Path) -> dict[str, str]:
    env_file = directory / ".env"
    values: dict[str, str] = {}
    if not env_file.is_file():
        return values
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export ") :].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key] = value
    return values


def scan_compose_file(
    path: Path | str,
    env: Optional[Mapping[str, str]] = None,
) -> list[PortDeclaration]:
    """Return every fixed host port published by services in ``path``.

    When ``env`` is omitted, the sibling ``.env`` file is merged under the
    current process environment, mirroring docker compose precedence.
    """
    path = Path(path)
    if env is None:
        merged = _load_dotenv(path.parent)
        merged.update(os.environ)
        env = merged

    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ComposeParseError(f"{path}: invalid YAML: {exc}") from exc

    if not isinstance(document, Mapping):
        raise ComposeParseError(f"{path}: top level must be a mapping")

    services = document.get("services") or {}
    if not isinstance(services, Mapping):
        raise ComposeParseError(f"{path}: 'services' must be a mapping")

    declarations: list[PortDeclaration] = []
    for name, service in services.items():
        if not isinstance(service, Mapping):
            continue
        if service.get("network_mode") == "host":
            # Host networking binds directly; ports are only knowable at runtime.
            continue
        for entry in service.get("ports") or []:
            try:
                if isinstance(entry, Mapping):
                    raw = repr(dict(entry))
                    mappings = _long_syntax(entry, env)
                else:
                    raw = str(entry)
                    mappings = parse_port_spec(interpolate(raw, env))
            except ComposeParseError as exc:
                raise ComposeParseError(f"{path} [{name}]: {exc}") from exc

            for host_ip, host_port, container_port, protocol in mappings:
                declarations.append(
                    PortDeclaration(
                        host_port=host_port,
                        container_port=container_port,
                        protocol=protocol,
                        host_ip=host_ip,
                        source=SourceKind.COMPOSE,
                        file=path,
                        service=str(name),
                        raw=raw,
                    )
                )
    return declarations


def find_compose_files(root: Path | str) -> list[Path]:
    """Locate base compose files and their overrides directly under ``root``."""
    root = Path(root)
    found: list[Path] = []
    seen: set[Path] = set()
    for name in COMPOSE_FILENAMES:
        candidate = root / name
        if candidate.is_file():
            found.append(candidate)
            seen.add(candidate.resolve())
    for pattern in _OVERRIDE_GLOBS:
        for candidate in sorted(root.glob(pattern)):
            resolved = candidate.resolve()
            if candidate.is_file() and resolved not in seen:
                found.append(candidate)
                seen.add(resolved)
    return found
