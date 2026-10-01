import pytest

from portwarden.remap.allocator import (
    AllocationError,
    PortAllocator,
    PortRange,
    allocate_port,
)


def test_parse_range_and_single_port():
    assert PortRange.parse("20000-20009") == PortRange(20000, 20009)
    assert PortRange.parse(" 8080 ") == PortRange(8080, 8080)
    assert len(PortRange.parse("100-104")) == 5


@pytest.mark.parametrize("text", ["", "abc", "10-x", "0-10", "70000", "200-100"])
def test_parse_rejects_invalid(text):
    with pytest.raises(ValueError):
        PortRange.parse(text)


def test_allocates_sequentially_without_reuse():
    alloc = PortAllocator(ranges=[PortRange(100, 104)], probe=None)
    assert [alloc.allocate() for _ in range(3)] == [100, 101, 102]


def test_skips_taken_ports():
    alloc = PortAllocator(ranges=[PortRange(100, 104)], taken={100, 101}, probe=None)
    assert alloc.allocate() == 102


def test_preferred_port_mirrors_trailing_digits():
    alloc = PortAllocator(ranges=[PortRange(20000, 29999)], probe=None)
    assert alloc.allocate(preferred=5432) == 25432


def test_preferred_search_wraps_around_range():
    alloc = PortAllocator(ranges=[PortRange(100, 104)], taken={104}, probe=None)
    assert alloc.allocate(preferred=104) == 100


def test_probe_rejection_is_respected():
    alloc = PortAllocator(ranges=[PortRange(100, 104)], probe=lambda p: p % 2 == 1)
    assert alloc.allocate() == 101


def test_falls_through_to_second_range():
    alloc = PortAllocator(
        ranges=[PortRange(100, 101), PortRange(200, 201)],
        taken={100, 101},
        probe=None,
    )
    assert alloc.allocate() == 200


def test_exhaustion_raises():
    alloc = PortAllocator(ranges=[PortRange(100, 101)], taken={100, 101}, probe=None)
    with pytest.raises(AllocationError):
        alloc.allocate()


def test_allocate_many_is_atomic_on_failure():
    alloc = PortAllocator(ranges=[PortRange(100, 102)], taken={101}, probe=None)
    with pytest.raises(AllocationError):
        alloc.allocate_many(3)
    assert alloc.taken == {101}
    assert alloc.allocate_many(2) == [100, 102]


def test_functional_wrapper():
    port = allocate_port({300}, PortRange(300, 305), probe=None)
    assert port == 301
