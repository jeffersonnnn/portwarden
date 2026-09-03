"""Helpers for parsing and validating docker-style port specifications.

The short syntax used by docker-compose and ``docker run -p`` has several
forms that the original naive ``split(':')`` parser got wrong:

* ``"[::1]:8080:80"``: bracketed IPv6 host addresses contain colons.
* ``"8080:80/udp"``: a protocol suffix made the container port unparsable.
* ``"127.0.0.1::80"``: an empty host port means Docker picks an ephemeral
  port, so nothing fixed is published and it cannot collide.
* ``"80"``: a bare container port is not published on a fixed host port.

These cases used to raise ``ValueError`` or, worse, report bogus host ports
that caused false collisions.
"""

from __future__ import annotations

import re
from typing import Any, List, NamedTuple, Optional, Tuple

MIN_PORT = 1
MAX_PORT = 65535
DEFAULT_PROTOCOL = "tcp"
VALID_PROTOCOLS = frozenset({"tcp", "udp", "sctp"})

_IPV6_PREFIX = re.compile(r"^\[(?P<ip>[0-9a-fA-F:.%]+)\]:(?P<rest>.+)$")


class PortSpecError(ValueError):
    """Raised when a port specification cannot be parsed."""


class PortMapping(NamedTuple):
    """A single host -> container port binding.

    ``host_port`` is ``None`` when the port is not bound to a fixed host port
    (bare container port or an ephemeral ``ip::port`` binding).
    """

    host_port: Optional[int]
    container_port: int
    protocol: str = DEFAULT_PROTOCOL
    host_ip: Optional[str] = None

    @property
    def published(self) -> bool:
        return self.host_port is not None


def is_valid_port(value: Any) -> bool:
    """Return True if ``value`` is an integer within the TCP/UDP port range."""
    if isinstance(value, bool) or not isinstance(value, int):
        return False
    return MIN_PORT <= value <= MAX_PORT


def parse_port(token: Any) -> int:
    """Parse a single port number, raising :class:`PortSpecError` if invalid."""
    if isinstance(token, bool):
        raise PortSpecError(f"invalid port: {token!r}")
    if isinstance(token, int):
        value = token
    else:
        text = str(token).strip()
        if not text.isdigit():
            raise PortSpecError(f"invalid port: {token!r}")
        value = int(text)
    if not is_valid_port(value):
        raise PortSpecError(f"port out of range ({MIN_PORT}-{MAX_PORT}): {value}")
    return value


def parse_port_range(token: Any) -> List[int]:
    """Parse ``"8000"`` or ``"8000-8002"`` into a list of ports."""
    if isinstance(token, int) and not isinstance(token, bool):
        return [parse_port(token)]
    text = str(token).strip()
    if "-" in text:
        start_text, end_text = text.split("-", 1)
        start, end = parse_port(start_text), parse_port(end_text)
        if end < start:
            raise PortSpecError(f"descending port range: {token!r}")
        return list(range(start, end + 1))
    return [parse_port(text)]


def _split_protocol(spec: str) -> Tuple[str, str]:
    if "/" not in spec:
        return spec, DEFAULT_PROTOCOL
    body, protocol = spec.rsplit("/", 1)
    protocol = protocol.strip().lower()
    if protocol not in VALID_PROTOCOLS:
        raise PortSpecError(f"unsupported protocol {protocol!r} in {spec!r}")
    return body, protocol


def _split_host_ip(spec: str) -> Tuple[Optional[str], str]:
    match = _IPV6_PREFIX.match(spec)
    if match:
        return match.group("ip"), match.group("rest")
    parts = spec.split(":")
    if len(parts) == 3:
        return (parts[0] or None), f"{parts[1]}:{parts[2]}"
    if len(parts) > 3:
        raise PortSpecError(
            f"IPv6 host addresses must be bracketed, e.g. [::1]:8080:80: {spec!r}"
        )
    return None, spec


def _pair(
    hosts: List[Optional[int]],
    containers: List[int],
    protocol: str,
    host_ip: Optional[str],
    original: Any,
) -> List[PortMapping]:
    if len(hosts) == len(containers):
        return [
            PortMapping(h, c, protocol, host_ip) for h, c in zip(hosts, containers)
        ]
    if len(containers) == 1:
        # Docker binds one free port from the host range; reserve the whole
        # range conservatively so we never hand any of it to someone else.
        return [PortMapping(h, containers[0], protocol, host_ip) for h in hosts]
    raise PortSpecError(
        f"host and container port ranges differ in length: {original!r}"
    )


def _parse_long_syntax(spec: dict) -> List[PortMapping]:
    if "target" not in spec:
        raise PortSpecError(f"long port syntax requires 'target': {spec!r}")
    containers = parse_port_range(spec["target"])
    protocol = str(spec.get("protocol") or DEFAULT_PROTOCOL).lower()
    if protocol not in VALID_PROTOCOLS:
        raise PortSpecError(f"unsupported protocol {protocol!r} in {spec!r}")
    host_ip = spec.get("host_ip") or None
    published = spec.get("published")
    if published in (None, ""):
        hosts: List[Optional[int]] = [None] * len(containers)
    else:
        hosts = list(parse_port_range(published))
    return _pair(hosts, containers, protocol, host_ip, spec)


def parse_port_spec(spec: Any) -> List[PortMapping]:
    """Parse a compose ``ports`` entry into a list of :class:`PortMapping`.

    Accepts ints, short-syntax strings and long-syntax dicts.
    """
    if isinstance(spec, dict):
        return _parse_long_syntax(spec)
    if isinstance(spec, int) and not isinstance(spec, bool):
        return [PortMapping(None, parse_port(spec))]
    if not isinstance(spec, str) or not spec.strip():
        raise PortSpecError(f"invalid port specification: {spec!r}")

    body, protocol = _split_protocol(spec.strip())
    host_ip, rest = _split_host_ip(body)

    if ":" in rest:
        host_token, container_token = rest.split(":", 1)
    else:
        host_token, container_token = "", rest

    containers = parse_port_range(container_token)
    if host_token.strip():
        hosts: List[Optional[int]] = list(parse_port_range(host_token))
    else:
        hosts = [None] * len(containers)
    return _pair(hosts, containers, protocol, host_ip, spec)


def published_host_ports(spec: Any) -> List[int]:
    """Return only the fixed host ports a spec publishes."""
    return [m.host_port for m in parse_port_spec(spec) if m.host_port is not None]
