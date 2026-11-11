import io

import pytest

from portwarden import _term


class _TTY(io.StringIO):
    def isatty(self) -> bool:
        return True


class _Closed(io.StringIO):
    def isatty(self) -> bool:
        raise ValueError("I/O operation on closed file")


def test_no_color_disables_even_on_tty():
    assert _term.supports_color(_TTY(), env={"NO_COLOR": "1"}) is False


def test_force_color_enables_on_pipe():
    assert _term.supports_color(io.StringIO(), env={"FORCE_COLOR": "1"}) is True


def test_force_color_zero_is_ignored():
    assert _term.supports_color(io.StringIO(), env={"FORCE_COLOR": "0"}) is False


def test_dumb_terminal_disables_color():
    assert _term.supports_color(_TTY(), env={"TERM": "dumb"}) is False


def test_tty_enables_color_by_default():
    assert _term.supports_color(_TTY(), env={}) is True


def test_closed_stream_is_treated_as_no_color():
    assert _term.supports_color(_Closed(), env={}) is False


def test_style_passthrough_when_disabled():
    assert _term.style("hello", fg="red", bold=True, enabled=False) == "hello"


def test_style_wraps_codes_when_enabled():
    assert _term.style("hi", fg="green", bold=True, enabled=True) == "\033[1;32mhi\033[0m"


def test_style_without_attributes_is_noop():
    assert _term.style("plain", enabled=True) == "plain"


def test_style_rejects_unknown_color():
    with pytest.raises(ValueError):
        _term.style("x", fg="chartreuse", enabled=True)


@pytest.mark.parametrize(
    "count, expected",
    [(0, "0 conflicts"), (1, "1 conflict"), (2, "2 conflicts")],
)
def test_pluralize(count, expected):
    assert _term.pluralize(count, "conflict") == expected


def test_pluralize_irregular():
    assert _term.pluralize(2, "process", "processes") == "2 processes"


def test_format_port_normalises_protocol():
    assert _term.format_port("8080", "UDP") == "8080/udp"
