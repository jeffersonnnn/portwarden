"""Scanner that extracts published host ports from docker-compose files.

The parser accepts the short and long port syntaxes used by Compose:

* ``"8080:80"``                   host 8080 -> container 80
* ``"127.0.0.1:8080:80"``         bound to a specific interface
* ``"[::1]:8080:80"``             bound to an IPv6 interface
* ``"8000-8005:8000-8005"``       port ranges
* ``"6060:6060/udp"``             explicit protocol
* ``"${WEB_PORT:-8080}:80"``      variable interpolation
* ``{target: 80, published: 8080, host_ip: ..., protocol: tcp}``

Specs that do not publish a fixed host port (``"80"``, ``"127.0.0.1::80"``)
are ignored because Docker picks an ephemeral port that cannot collide with
anything declared elsewhere.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping, Optional

import yaml

from portwarden.models import DeclaredPort
from portwarden.scanners.base import BaseScanner

COMPOSE_FILENAMES = (
    "docker-compose.yml",
    "docker-compose.yaml",
    "compose.yml",
    "compose.yaml",
)

VALID_PROTOCOLS = {"tcp", "udp", "sctp"}
MAX_PORT = 65535

_INTERPOLATION_RE = re.compile(
    r"\$(?:\{(?P<braced>[A-Za-z_][A-Za-z0-9_]*)(?:(?P<op>:?[-?])(?P<default>[^}]*))?\}"
    r"|(?P<bare>[A-Za-z_][A-Za-z0-9_]*)|(?P<escaped>\$))"
)


class PortSpecError(ValueError):
    """Raised when a compose port specification cannot be understood."""


@dataclass(frozen=True)
class PublishedPort:
    """A single published host port extracted from a compose spec."""

    host_port: int
    container_port: Optional[int]
    protocol: str = "tcp"
    host_ip: Optional[str] = None


def interpolate(value: str, env: Mapping[str, str]) -> str:
    """Resolve Compose-style ``$VAR`` / ``${VAR:-default}`` references."""

    def _replace(match: re.Match[str]) -> str:
        if match.group("escaped"):
            return "$"
        name = match.group("braced") or match.group("bare")
        op = match.group("op")
        default = match.group("default") or ""
        current = env.get(name)
        if op == ":-":
            return current if current else default
        if op == "-":
            return current if current is not None else default
        if op in (":?", "?"):
            missing = current is None or (op == ":?" and not current)
            if missing:
                raise PortSpecError(
                    f"required variable {name!r} is not set"
                    + (f": {default}" if default else "")
                )
            return current or ""
        return current or ""

    return _INTERPOLATION_RE.sub(_replace, value)


def _parse_port_range(text: str, spec: str) -> list[int]:
    text = text.strip()
    if not text:
        return []
    if "-" in text:
        start_s, _, end_s = text.partition("-")
        start, end = _to_port(start_s, spec), _to_port(end_s, spec)
        if end < start:
            raise PortSpecError(f"descending port range in {spec!r}")
        return list(range(start, end + 1))
    return [_to_port(text, spec)]


def _to_port(text: str, spec: str) -> int:
    try:
        port = int(text.strip())
    except ValueError as exc:
        raise PortSpecError(f"invalid port {text!r} in {spec!r}") from exc
    if not 1 <= port <= MAX_PORT:
        raise PortSpecError(f"port {port} out of range in {spec!r}")
    return port


def _split_protocol(spec: str) -> tuple[str, str]:
    if "/" in spec:
        body, _, proto = spec.rpartition("/")
        proto = proto.strip().lower()
        if proto not in VALID_PROTOCOLS:
            raise PortSpecError(f"unknown protocol {proto!r} in {spec!r}")
        return body, proto
    return spec, "tcp"


def _split_short_syntax(body: str, spec: str) -> tuple[Optional[str], str, str]:
    """Return ``(host_ip, host_part, container_part)`` for a short spec."""
    if body.startswith("["):
        closing = body.find("]")
        if closing == -1 or body[closing + 1 : closing + 2] != ":":
            raise PortSpecError(f"malformed IPv6 binding in {spec!r}")
        host_ip = body[1:closing]
        rest = body[closing + 2 :]
        host_part, sep, container_part = rest.partition(":")
        if not sep:
            raise PortSpecError(f"missing container port in {spec!r}")
        return host_ip, host_part, container_part

    parts = body.split(":")
    if len(parts) == 1:
        return None, "", parts[0]
    if len(parts) == 2:
        return None, parts[0], parts[1]
    if len(parts) == 3:
        return parts[0] or None, parts[1], parts[2]
    raise PortSpecError(
        f"cannot parse {spec!r}; wrap IPv6 addresses in brackets"
    )


def parse_port_spec(
    spec: Any, env: Optional[Mapping[str, str]] = None
) -> list[PublishedPort]:
    """Parse a single entry of a service's ``ports`` list.

    Returns an empty list when the entry does not publish a fixed host port.
    """
    env = os.environ if env is None else env

    if isinstance(spec, bool):
        raise PortSpecError(f"invalid port spec {spec!r}")
    if isinstance(spec, int):
        # Container-only port: Docker assigns an ephemeral host port.
        return []
    if isinstance(spec, Mapping):
        return _parse_long_syntax(spec, env)
    if not isinstance(spec, str):
        raise PortSpecError(f"unsupported port spec type {type(spec).__name__}")

    raw = interpolate(spec.strip(), env)
    if not raw:
        return []
    body, protocol = _split_protocol(raw)
    host_ip, host_part, container_part = _split_short_syntax(body, spec)

    host_ports = _parse_port_range(host_part, spec)
    if not host_ports:
        return []
    container_ports = _parse_port_range(container_part, spec)

    if len(container_ports) > 1 and len(container_ports) != len(host_ports):
        raise PortSpecError(f"host and container ranges differ in size in {spec!r}")

    results = []
    for idx, host_port in enumerate(host_ports):
        if len(container_ports) == 1:
            container = container_ports[0]
        elif container_ports:
            container = container_ports[idx]
        else:
            container = None
        results.append(
            PublishedPort(
                host_port=host_port,
                container_port=container,
                protocol=protocol,
                host_ip=host_ip,
            )
        )
    return results


def _parse_long_syntax(
    spec: Mapping[str, Any], env: Mapping[str, str]
) -> list[PublishedPort]:
    published = spec.get("published")
    if published is None or published == "":
        return []
    published_text = interpolate(str(published), env)
    host_ports = _parse_port_range(published_text, str(dict(spec)))

    target = spec.get("target")
    container = (
        _to_port(interpolate(str(target), env), str(dict(spec)))
        if target is not None
        else None
    )

    protocol = str(spec.get("protocol") or "tcp").lower()
    if protocol not in VALID_PROTOCOLS:
        raise PortSpecError(f"unknown protocol {protocol!r}")

    host_ip = spec.get("host_ip") or None
    if isinstance(host_ip, str):
        host_ip = interpolate(host_ip, env).strip("[]") or None

    return [
        PublishedPort(
            host_port=port,
            container_port=container,
            protocol=protocol,
            host_ip=host_ip,
        )
        for port in host_ports
    ]


class ComposeScanner(BaseScanner):
    """Extract declared host ports from docker-compose files."""

    name = "compose"
    patterns = COMPOSE_FILENAMES

    def __init__(self, env: Optional[Mapping[str, str]] = None) -> None:
        self.env = env

    def scan(self, path: Path) -> list[DeclaredPort]:
        return list(self._iter_ports(Path(path)))

    def _iter_ports(self, path: Path) -> Iterator[DeclaredPort]:
        try:
            document = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError as exc:
            raise PortSpecError(f"{path}: invalid YAML ({exc})") from exc

        if not isinstance(document, Mapping):
            return
        services = document.get("services") or {}
        if not isinstance(services, Mapping):
            return

        for service_name, service in services.items():
            if not isinstance(service, Mapping):
                continue
            for entry in service.get("ports") or []:
                try:
                    published = parse_port_spec(entry, self.env)
                except PortSpecError as exc:
                    raise PortSpecError(
                        f"{path}: service {service_name!r}: {exc}"
                    ) from exc
                for item in published:
                    yield DeclaredPort(
                        port=item.host_port,
                        protocol=item.protocol,
                        host_ip=item.host_ip,
                        service=str(service_name),
                        source=path,
                        origin=self.name,
                    )
