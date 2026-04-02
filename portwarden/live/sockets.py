"""Enumerate listening sockets via psutil and map them to owning processes."""

from __future__ import annotations

import socket
from dataclasses import dataclass, field
from typing import Iterable, Iterator, Optional

try:
    import psutil
except ImportError:  # pragma: no cover - psutil is a hard dependency
    psutil = None  # type: ignore[assignment]


class LiveInspectionError(RuntimeError):
    """Raised when the live system cannot be inspected at all."""


@dataclass(frozen=True)
class SocketBinding:
    """A single host port currently bound by a process."""

    port: int
    protocol: str  # "tcp" or "udp"
    address: str
    pid: Optional[int] = None
    process_name: Optional[str] = None
    cmdline: tuple[str, ...] = field(default_factory=tuple)
    container: Optional[str] = None

    @property
    def owner_label(self) -> str:
        """Human-readable description of whoever holds the port."""
        if self.container:
            return f"container:{self.container}"
        if self.process_name and self.pid is not None:
            return f"{self.process_name} (pid {self.pid})"
        if self.pid is not None:
            return f"pid {self.pid}"
        return "unknown process"


_PROTOCOLS = {
    (socket.SOCK_STREAM, "tcp"),
    (socket.SOCK_DGRAM, "udp"),
}


def _require_psutil() -> None:
    if psutil is None:
        raise LiveInspectionError(
            "psutil is required for live port inspection; install portwarden with its dependencies"
        )


def _protocol_name(sock_type: int) -> Optional[str]:
    for kind, name in _PROTOCOLS:
        if sock_type == kind:
            return name
    return None


def _describe_process(pid: Optional[int]) -> tuple[Optional[str], tuple[str, ...]]:
    if pid is None:
        return None, ()
    try:
        proc = psutil.Process(pid)
        name = proc.name()
        try:
            cmdline = tuple(proc.cmdline())
        except (psutil.AccessDenied, psutil.ZombieProcess):
            cmdline = ()
        return name, cmdline
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return None, ()


def _raw_connections(kind: str):
    try:
        return psutil.net_connections(kind=kind)
    except psutil.AccessDenied:
        # macOS requires elevated privileges for system-wide enumeration; fall
        # back to iterating processes we are allowed to see.
        conns = []
        for proc in psutil.process_iter(["pid"]):
            try:
                for conn in proc.net_connections(kind=kind):
                    conns.append(conn._replace(pid=proc.pid) if hasattr(conn, "_replace") and getattr(conn, "pid", None) is None else conn)
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, AttributeError):
                continue
        return conns


def inspect_listening_ports(protocols: Iterable[str] = ("tcp", "udp")) -> list[SocketBinding]:
    """Return every port currently bound for listening on this host.

    TCP sockets are included only in the LISTEN state; UDP sockets are
    included whenever they have a local address, since UDP has no listen
    state.
    """
    _require_psutil()
    wanted = {p.lower() for p in protocols}
    seen: set[tuple[int, str, str, Optional[int]]] = set()
    bindings: list[SocketBinding] = []

    for conn in _raw_connections("inet"):
        proto = _protocol_name(conn.type)
        if proto is None or proto not in wanted:
            continue
        if not conn.laddr:
            continue
        if proto == "tcp" and conn.status != psutil.CONN_LISTEN:
            continue

        address, port = conn.laddr.ip, conn.laddr.port
        key = (port, proto, address, conn.pid)
        if key in seen:
            continue
        seen.add(key)

        name, cmdline = _describe_process(conn.pid)
        bindings.append(
            SocketBinding(
                port=port,
                protocol=proto,
                address=address,
                pid=conn.pid,
                process_name=name,
                cmdline=cmdline,
            )
        )

    bindings.sort(key=lambda b: (b.port, b.protocol, b.address))
    return bindings


def occupied_ports(bindings: Iterable[SocketBinding], protocol: str = "tcp") -> set[int]:
    """Collapse bindings into the set of port numbers in use for ``protocol``."""
    return {b.port for b in bindings if b.protocol == protocol}


def iter_by_port(bindings: Iterable[SocketBinding], port: int) -> Iterator[SocketBinding]:
    """Yield every binding holding ``port`` regardless of protocol or address."""
    return (b for b in bindings if b.port == port)
