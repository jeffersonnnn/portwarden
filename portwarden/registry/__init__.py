"""Persistent per-machine registry of reserved port ranges.

Each project on a machine can claim a contiguous block of host ports.
The remap allocator and the ``check`` command can then consult the
registry so that independent stacks never get handed the same ports.
"""

from portwarden.registry.store import (
    DEFAULT_HIGH,
    DEFAULT_LOW,
    DEFAULT_RANGE_SIZE,
    REGISTRY_ENV,
    Registry,
    RegistryError,
    Reservation,
    default_registry_path,
)

__all__ = [
    "DEFAULT_HIGH",
    "DEFAULT_LOW",
    "DEFAULT_RANGE_SIZE",
    "REGISTRY_ENV",
    "Registry",
    "RegistryError",
    "Reservation",
    "default_registry_path",
]
