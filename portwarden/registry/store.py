"""JSON-backed store for per-project port range reservations."""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterator

REGISTRY_ENV = "PORTWARDEN_REGISTRY"
SCHEMA_VERSION = 1

DEFAULT_LOW = 20000
DEFAULT_HIGH = 29999
DEFAULT_RANGE_SIZE = 100

MIN_PORT = 1
MAX_PORT = 65535


class RegistryError(Exception):
    """Raised when the registry cannot be read, written or satisfied."""


@dataclass(frozen=True)
class Reservation:
    """An inclusive block of host ports claimed by a single project."""

    project: str
    start: int
    end: int
    root: str | None = None
    created_at: float = 0.0

    def __post_init__(self) -> None:
        if not self.project:
            raise RegistryError("reservation requires a project name")
        if not (MIN_PORT <= self.start <= self.end <= MAX_PORT):
            raise RegistryError(
                f"invalid port range {self.start}-{self.end} for {self.project!r}"
            )

    @property
    def size(self) -> int:
        return self.end - self.start + 1

    def contains(self, port: int) -> bool:
        return self.start <= port <= self.end

    def overlaps(self, start: int, end: int) -> bool:
        return self.start <= end and start <= self.end

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Reservation":
        try:
            return cls(
                project=str(data["project"]),
                start=int(data["start"]),
                end=int(data["end"]),
                root=data.get("root"),
                created_at=float(data.get("created_at", 0.0)),
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise RegistryError(f"malformed reservation entry: {data!r}") from exc

    def __str__(self) -> str:
        return f"{self.project}: {self.start}-{self.end}"


def default_registry_path() -> Path:
    """Resolve where the machine-wide registry file lives.

    ``$PORTWARDEN_REGISTRY`` wins, then ``$XDG_CONFIG_HOME``, then the
    platform's conventional config directory.
    """
    override = os.environ.get(REGISTRY_ENV)
    if override:
        return Path(override).expanduser()

    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        base = Path(xdg).expanduser()
    elif os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home())
    else:
        base = Path.home() / ".config"
    return base / "portwarden" / "registry.json"


class Registry:
    """In-memory view of the registry file with explicit load/save."""

    def __init__(self, path: str | os.PathLike[str] | None = None) -> None:
        self.path = Path(path) if path is not None else default_registry_path()
        self._reservations: dict[str, Reservation] = {}

    # ------------------------------------------------------------------ io

    @classmethod
    def load(cls, path: str | os.PathLike[str] | None = None) -> "Registry":
        registry = cls(path)
        registry.reload()
        return registry

    def reload(self) -> None:
        self._reservations = {}
        if not self.path.exists():
            return
        try:
            raw = self.path.read_text(encoding="utf-8")
            data = json.loads(raw) if raw.strip() else {}
        except (OSError, json.JSONDecodeError) as exc:
            raise RegistryError(f"cannot read registry at {self.path}: {exc}") from exc

        if not isinstance(data, dict):
            raise RegistryError(f"registry at {self.path} is not a JSON object")

        version = data.get("version", SCHEMA_VERSION)
        if not isinstance(version, int) or version > SCHEMA_VERSION:
            raise RegistryError(
                f"registry at {self.path} uses unsupported schema version {version!r}"
            )

        entries = data.get("reservations", [])
        if not isinstance(entries, list):
            raise RegistryError(f"registry at {self.path} has malformed reservations")

        for entry in entries:
            reservation = Reservation.from_dict(entry)
            self._reservations[reservation.project] = reservation

    def save(self) -> None:
        """Atomically persist the registry to disk."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": SCHEMA_VERSION,
            "reservations": [r.to_dict() for r in self.reservations()],
        }
        fd, tmp_name = tempfile.mkstemp(
            dir=self.path.parent, prefix=".registry-", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2, sort_keys=True)
                fh.write("\n")
            os.replace(tmp_name, self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise

    # ------------------------------------------------------------- queries

    def __iter__(self) -> Iterator[Reservation]:
        return iter(self.reservations())

    def __len__(self) -> int:
        return len(self._reservations)

    def __contains__(self, project: object) -> bool:
        return project in self._reservations

    def reservations(self) -> list[Reservation]:
        return sorted(self._reservations.values(), key=lambda r: (r.start, r.project))

    def get(self, project: str) -> Reservation | None:
        return self._reservations.get(project)

    def owner_of(self, port: int) -> Reservation | None:
        for reservation in self._reservations.values():
            if reservation.contains(port):
                return reservation
        return None

    def conflicts(
        self, start: int, end: int, exclude: str | None = None
    ) -> list[Reservation]:
        return [
            r
            for r in self.reservations()
            if r.project != exclude and r.overlaps(start, end)
        ]

    def find_free_range(
        self,
        size: int,
        low: int = DEFAULT_LOW,
        high: int = DEFAULT_HIGH,
        preferred_start: int | None = None,
        exclude: str | None = None,
    ) -> int:
        """Return the start of the first free block of ``size`` ports."""
        if size < 1:
            raise RegistryError("range size must be at least 1")
        if not (MIN_PORT <= low <= high <= MAX_PORT):
            raise RegistryError(f"invalid search window {low}-{high}")

        if preferred_start is not None:
            pref_end = preferred_start + size - 1
            if (
                MIN_PORT <= preferred_start
                and pref_end <= MAX_PORT
                and not self.conflicts(preferred_start, pref_end, exclude=exclude)
            ):
                return preferred_start

        candidate = low
        while candidate + size - 1 <= high:
            clashes = self.conflicts(candidate, candidate + size - 1, exclude=exclude)
            if not clashes:
                return candidate
            candidate = max(r.end for r in clashes) + 1

        raise RegistryError(
            f"no free block of {size} ports available between {low} and {high}"
        )

    # ----------------------------------------------------------- mutations

    def reserve(
        self,
        project: str,
        size: int = DEFAULT_RANGE_SIZE,
        *,
        root: str | os.PathLike[str] | None = None,
        preferred_start: int | None = None,
        low: int = DEFAULT_LOW,
        high: int = DEFAULT_HIGH,
        replace: bool = False,
    ) -> Reservation:
        """Claim a port block for ``project``.

        Existing reservations are returned unchanged unless ``replace`` is
        set, in which case the project's own block is ignored while
        searching so it may be resized or moved.
        """
        if not project:
            raise RegistryError("project name must not be empty")

        existing = self.get(project)
        if existing is not None and not replace:
            return existing

        start = self.find_free_range(
            size,
            low=low,
            high=high,
            preferred_start=preferred_start,
            exclude=project,
        )
        reservation = Reservation(
            project=project,
            start=start,
            end=start + size - 1,
            root=str(Path(root).resolve()) if root is not None else None,
            created_at=time.time(),
        )
        self._reservations[project] = reservation
        return reservation

    def release(self, project: str) -> Reservation | None:
        return self._reservations.pop(project, None)
