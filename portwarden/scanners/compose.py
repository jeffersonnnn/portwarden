"""Scanner that extracts declared host ports from docker-compose files.

Compose supports two syntaxes for ``ports``:

* Short syntax: ``"[HOST_IP:][HOST_PORT[-HOST_PORT]:]CONTAINER_PORT[-CONTAINER_PORT][/PROTO]"``
* Long syntax: a mapping with ``target``, ``published``, ``host_ip`` and
  ``protocol`` keys.

The previous implementation split short-syntax specs naively on ``:``. That
broke on IPv6 bind addresses (``[::1]:8080:80``), on ranges where only the
first port was reported, on ``/udp`` suffixes, which raised ``ValueError``,
and on container-only ports (``"80"``), which were wrongly reported as host
ports even though Docker assigns an ephemeral host port for them.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, Mapping

import yaml

from portwarden.models import DeclaredPort
from portwarden.scanners.base import BaseScanner, ScanError

__all__ = ["ComposeScanner", "PortBinding", "parse_port_spec", "interpolate"]

VALID_PROTOCOLS = frozenset({"tcp", "udp", "sctp"})

# ${VAR}, ${VAR:-default}, ${VAR-default}, ${VAR:?err}, ${VAR?err}, $VAR
_INTERP_RE = re.compile(
    r"\$(?:\{(?P<braced>[A-Za-z_][A-Za-z0-9_]*)(?P<op>:?[-?])?(?P<arg>[^}]*)\}"
    r"|(?P<bare>[A-Za-z_][A-Za-z0-9_]*)|(?P<escaped>\$))"
)


@dataclass(frozen=True)
class PortBinding:
    """A single published host port parsed from a compose spec."""

    host_port: int
    protocol: str = "tcp"
    host_ip: str | None = None
    container_port: int | None = None


def interpolate(value: str, env: Mapping[str, str]) -> str:
    """Expand compose-style variable references in ``value``."""

    def _sub(match: re.Match[str]) -> str:
        if match.group("escaped"):
            return "$"
        name = match.group("braced") or match.group("bare")
        op = match.group("op")
        arg = match.group("arg") or ""
        current = env.get(name)
        if op is None:
            return current or ""
        unset_or_empty = op.startswith(":")
        missing = current is None or (unset_or_empty and current == "")
        if op.endswith("-"):
            return arg if missing else current  # type: ignore[return-value]
        if missing:
            raise ScanError(f"required variable {name!r} is not set: {arg}")
        return current  # type: ignore[return-value]

    return _INTERP_RE.sub(_sub, value)


def _parse_range(text: str) -> tuple[int, int]:
    text = text.strip()
    if "-" in text:
        lo_s, hi_s = text.split("-", 1)
        lo, hi = int(lo_s), int(hi_s)
    else:
        lo = hi = int(text)
    if not (0 < lo <= hi <= 65535):
        raise ValueError(f"invalid port range {text!r}")
    return lo, hi


def _split_host_ip(spec: str) -> tuple[str | None, str]:
    """Strip a leading bind address, handling bracketed IPv6."""
    if spec.startswith("["):
        end = spec.find("]")
        if end == -1 or spec[end + 1 : end + 2] != ":":
            raise ValueError(f"malformed IPv6 port spec {spec!r}")
        return spec[1:end], spec[end + 2 :]
    parts = spec.split(":")
    if len(parts) == 3:
        return parts[0] or None, ":".join(parts[1:])
    if len(parts) > 3:
        # Unbracketed IPv6: the last two segments are host and container.
        return ":".join(parts[:-2]) or None, ":".join(parts[-2:])
    return None, spec


def parse_port_spec(spec: Any, env: Mapping[str, str] | None = None) -> list[PortBinding]:
    """Parse a short- or long-syntax compose port entry into host bindings.

    Returns an empty list when the entry does not publish a fixed host port.
    """
    env = os.environ if env is None else env

    if isinstance(spec, Mapping):
        return _parse_long_syntax(spec, env)
    if isinstance(spec, int):
        # Container-only port; host port is ephemeral.
        return []
    if not isinstance(spec, str):
        raise ValueError(f"unsupported port spec type: {type(spec).__name__}")

    text = interpolate(spec.strip(), env)
    protocol = "tcp"
    if "/" in text:
        text, protocol = text.rsplit("/", 1)
        protocol = protocol.lower()
        if protocol not in VALID_PROTOCOLS:
            raise ValueError(f"unknown protocol {protocol!r} in {spec!r}")

    host_ip, rest = _split_host_ip(text)
    if ":" not in rest:
        return []
    host_part, container_part = rest.split(":", 1)
    if not host_part:
        return []

    h_lo, h_hi = _parse_range(host_part)
    c_lo, c_hi = _parse_range(container_part)
    host_ports = list(range(h_lo, h_hi + 1))
    container_ports = list(range(c_lo, c_hi + 1))
    if len(container_ports) == len(host_ports):
        pairs = zip(host_ports, container_ports)
    elif len(container_ports) == 1:
        pairs = ((hp, c_lo) for hp in host_ports)
    else:
        raise ValueError(f"mismatched port ranges in {spec!r}")

    return [PortBinding(hp, protocol, host_ip, cp) for hp, cp in pairs]


def _parse_long_syntax(spec: Mapping[str, Any], env: Mapping[str, str]) -> list[PortBinding]:
    published = spec.get("published")
    if published in (None, ""):
        return []
    published = interpolate(str(published), env)
    if not published:
        return []
    protocol = str(spec.get("protocol", "tcp")).lower()
    if protocol not in VALID_PROTOCOLS:
        raise ValueError(f"unknown protocol {protocol!r}")
    host_ip = spec.get("host_ip")
    if host_ip is not None:
        host_ip = interpolate(str(host_ip), env).strip("[]") or None
    target = spec.get("target")
    target_port = int(interpolate(str(target), env)) if target is not None else None
    lo, hi = _parse_range(published)
    return [PortBinding(p, protocol, host_ip, target_port) for p in range(lo, hi + 1)]


class ComposeScanner(BaseScanner):
    """Extract declared host ports from docker-compose YAML files."""

    name = "compose"
    patterns = (
        "docker-compose.yml",
        "docker-compose.yaml",
        "docker-compose.*.yml",
        "docker-compose.*.yaml",
        "compose.yml",
        "compose.yaml",
    )

    def scan(self, path: Path, env: Mapping[str, str] | None = None) -> list[DeclaredPort]:
        return list(self._iter_ports(path, env))

    def _iter_ports(self, path: Path, env: Mapping[str, str] | None) -> Iterator[DeclaredPort]:
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as exc:
            raise ScanError(f"could not read {path}: {exc}") from exc

        services = data.get("services") if isinstance(data, Mapping) else None
        if not isinstance(services, Mapping):
            return

        for service_name, service in services.items():
            if not isinstance(service, Mapping):
                continue
            for entry in service.get("ports") or []:
                try:
                    bindings = parse_port_spec(entry, env)
                except ValueError as exc:
                    raise ScanError(
                        f"{path}: service {service_name!r} has invalid port {entry!r}: {exc}"
                    ) from exc
                for binding in bindings:
                    yield DeclaredPort(
                        port=binding.host_port,
                        protocol=binding.protocol,
                        host_ip=binding.host_ip,
                        source=str(path),
                        service=str(service_name),
                        kind=self.name,
                    )
