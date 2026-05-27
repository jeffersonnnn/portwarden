"""Auto-remap support: allocate free host ports for conflicting services.

This package is intentionally decoupled from the scanners and the live
inspection layer. Callers feed it the set of ports that are already taken
(declared or occupied) and a list of remap requests; it returns a plan
describing which host ports should move where.
"""

from portwarden.remap.allocator import (
    DEFAULT_RANGE_END,
    DEFAULT_RANGE_START,
    AllocationError,
    PortAllocator,
)
from portwarden.remap.plan import RemapEntry, RemapPlan, RemapRequest, plan_remaps

__all__ = [
    "DEFAULT_RANGE_END",
    "DEFAULT_RANGE_START",
    "AllocationError",
    "PortAllocator",
    "RemapEntry",
    "RemapPlan",
    "RemapRequest",
    "plan_remaps",
]
