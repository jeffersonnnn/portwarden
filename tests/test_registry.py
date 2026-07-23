import json

import pytest

from portwarden.registry import (
    REGISTRY_ENV,
    Registry,
    RegistryError,
    Reservation,
    default_registry_path,
)


@pytest.fixture
def registry(tmp_path):
    return Registry(tmp_path / "registry.json")


def test_reserve_allocates_non_overlapping_blocks(registry):
    a = registry.reserve("alpha", 10, low=30000, high=30100)
    b = registry.reserve("beta", 10, low=30000, high=30100)

    assert (a.start, a.end) == (30000, 30009)
    assert (b.start, b.end) == (30010, 30019)
    assert not a.overlaps(b.start, b.end)


def test_reserve_is_idempotent_without_replace(registry):
    first = registry.reserve("alpha", 10, low=30000, high=30100)
    again = registry.reserve("alpha", 50, low=30000, high=30100)
    assert again == first


def test_replace_can_resize_in_place(registry):
    registry.reserve("alpha", 10, low=30000, high=30100)
    resized = registry.reserve("alpha", 20, low=30000, high=30100, replace=True)
    assert (resized.start, resized.end) == (30000, 30019)
    assert len(registry) == 1


def test_preferred_start_used_when_free(registry):
    r = registry.reserve("alpha", 5, preferred_start=31000)
    assert r.start == 31000


def test_preferred_start_falls_back_on_clash(registry):
    registry.reserve("alpha", 10, preferred_start=30000)
    r = registry.reserve(
        "beta", 10, preferred_start=30005, low=30000, high=30100
    )
    assert r.start == 30010


def test_exhaustion_raises(registry):
    registry.reserve("alpha", 10, low=30000, high=30009)
    with pytest.raises(RegistryError):
        registry.reserve("beta", 1, low=30000, high=30009)


def test_owner_of_and_release(registry):
    registry.reserve("alpha", 10, low=30000, high=30100)
    assert registry.owner_of(30005).project == "alpha"
    assert registry.owner_of(30010) is None

    released = registry.release("alpha")
    assert released is not None
    assert registry.owner_of(30005) is None
    assert registry.release("alpha") is None


def test_roundtrip_persistence(tmp_path):
    path = tmp_path / "nested" / "registry.json"
    reg = Registry(path)
    reg.reserve("alpha", 10, root=tmp_path, low=30000, high=30100)
    reg.save()

    data = json.loads(path.read_text())
    assert data["version"] == 1
    assert data["reservations"][0]["project"] == "alpha"

    loaded = Registry.load(path)
    assert "alpha" in loaded
    assert loaded.get("alpha").root == str(tmp_path.resolve())
    assert not list(path.parent.glob(".registry-*.tmp"))


def test_missing_file_loads_empty(tmp_path):
    reg = Registry.load(tmp_path / "nope.json")
    assert len(reg) == 0


def test_corrupt_file_raises(tmp_path):
    path = tmp_path / "registry.json"
    path.write_text("{not json")
    with pytest.raises(RegistryError):
        Registry.load(path)


def test_future_schema_rejected(tmp_path):
    path = tmp_path / "registry.json"
    path.write_text(json.dumps({"version": 99, "reservations": []}))
    with pytest.raises(RegistryError):
        Registry.load(path)


def test_invalid_reservation_range():
    with pytest.raises(RegistryError):
        Reservation(project="x", start=500, end=100)


def test_default_path_honours_env(monkeypatch, tmp_path):
    target = tmp_path / "custom.json"
    monkeypatch.setenv(REGISTRY_ENV, str(target))
    assert default_registry_path() == target


def test_default_path_uses_xdg(monkeypatch, tmp_path):
    monkeypatch.delenv(REGISTRY_ENV, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert default_registry_path() == tmp_path / "portwarden" / "registry.json"
