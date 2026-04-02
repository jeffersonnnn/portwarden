"""Attribute host ports to Docker containers via docker-proxy processes.

When Docker publishes a port without iptables-only forwarding, it spawns a
``docker-proxy`` process per mapping. Its command line carries the host and
container endpoints, which lets us label a socket with the container IP it
forwards to without talking to the Docker daemon.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Optional, Sequence

from portwarden.live.sockets import SocketBinding

DOCKER_PROXY_NAMES = frozenset({"docker-proxy", "com.docker.backend", "vpnkit"})


@dataclass(frozen=True)
class ContainerForward:
    """A host-to-container port forward discovered from a proxy process."""

    host_port: int
    protocol: str
    container_ip: Optional[str]
    container_port: Optional[int]
    pid: Optional[int]

    @property
    def label(self) -> str:
        if self.container_ip and self.container_port:
            return f"{self.container_ip}:{self.container_port}"
        return "docker"


def _flag_value(args: Sequence[str], flag: str) -> Optional[str]:
    """Extract ``-flag value`` or ``-flag=value`` from an argv list."""
    for i, arg in enumerate(args):
        if arg == flag and i + 1 < len(args):
            return args[i + 1]
        if arg.startswith(flag + "="):
            return arg.split("=", 1)[1]
    return None


def _to_int(value: Optional[str]) -> Optional[int]:
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def parse_docker_proxy_cmdline(cmdline: Sequence[str], pid: Optional[int] = None) -> Optional[ContainerForward]:
    """Parse a docker-proxy argv into a :class:`ContainerForward`."""
    host_port = _to_int(_flag_value(cmdline, "-host-port"))
    if host_port is None:
        return None
    return ContainerForward(
        host_port=host_port,
        protocol=(_flag_value(cmdline, "-proto") or "tcp").lower(),
        container_ip=_flag_value(cmdline, "-container-ip"),
        container_port=_to_int(_flag_value(cmdline, "-container-port")),
        pid=pid,
    )


def is_docker_owned(binding: SocketBinding) -> bool:
    return (binding.process_name or "") in DOCKER_PROXY_NAMES


def find_container_forwards(bindings: Iterable[SocketBinding]) -> list[ContainerForward]:
    """Return container forwards inferred from docker-owned bindings."""
    forwards: list[ContainerForward] = []
    for binding in bindings:
        if not is_docker_owned(binding):
            continue
        fwd = parse_docker_proxy_cmdline(binding.cmdline, binding.pid)
        if fwd is None:
            # Docker Desktop backends hold ports without per-mapping argv.
            fwd = ContainerForward(
                host_port=binding.port,
                protocol=binding.protocol,
                container_ip=None,
                container_port=None,
                pid=binding.pid,
            )
        forwards.append(fwd)
    return forwards


def attach_container_info(bindings: Sequence[SocketBinding]) -> list[SocketBinding]:
    """Return bindings with ``container`` populated where a forward matches."""
    index = {(f.host_port, f.protocol): f for f in find_container_forwards(bindings)}
    result: list[SocketBinding] = []
    for binding in bindings:
        fwd = index.get((binding.port, binding.protocol))
        if fwd is not None and is_docker_owned(binding):
            result.append(replace(binding, container=fwd.label))
        else:
            result.append(binding)
    return result
