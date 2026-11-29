import pytest

from portwarden._text import (
    collapse_ports,
    format_ports,
    format_range,
    plural,
    truncate,
)


def test_plural_singular_and_default_plural():
    assert plural(1, "conflict") == "1 conflict"
    assert plural(0, "conflict") == "0 conflicts"
    assert plural(2, "conflict") == "2 conflicts"


def test_plural_custom_form():
    assert plural(2, "process", "processes") == "2 processes"
    assert plural(1, "process", "processes") == "1 process"


def test_collapse_merges_consecutive_and_dedupes():
    assert collapse_ports([8080, 3001, 3000, 3002, 3000]) == [
        (3000, 3002),
        (8080, 8080),
    ]


def test_collapse_empty():
    assert collapse_ports([]) == []


@pytest.mark.parametrize("bad", [-1, 65536])
def test_collapse_rejects_out_of_range(bad):
    with pytest.raises(ValueError):
        collapse_ports([bad])


def test_collapse_rejects_non_int():
    with pytest.raises(TypeError):
        collapse_ports(["8080"])
    with pytest.raises(TypeError):
        collapse_ports([True])


def test_format_range():
    assert format_range(80, 80) == "80"
    assert format_range(3000, 3009) == "3000-3009"


def test_format_ports_compact():
    assert format_ports([3000, 3001, 3002, 8080]) == "3000-3002, 8080"


def test_format_ports_empty_placeholder():
    assert format_ports([]) == "-"


def test_format_ports_truncates_segments():
    assert format_ports([1, 3, 5, 7], max_items=2) == "1, 3, ... (+2 more)"
    assert format_ports([1, 3], max_items=2) == "1, 3"


def test_format_ports_invalid_max_items():
    with pytest.raises(ValueError):
        format_ports([1], max_items=0)


def test_truncate():
    assert truncate("postgres", 20) == "postgres"
    assert truncate("very-long-service-name", 10) == "very-lo..."
    assert truncate("abcdef", 2) == "ab"
    with pytest.raises(ValueError):
        truncate("abc", -1)
