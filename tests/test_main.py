from __future__ import annotations

import pytest

from portwarden import __main__ as entry
from portwarden import cli


def test_returns_zero_when_main_returns_none(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "main", lambda *a, **k: None)
    assert entry.run() == 0


def test_passes_through_integer_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "main", lambda *a, **k: 2)
    assert entry.run() == 2


def test_keyboard_interrupt_exits_130(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "main", boom)
    assert entry.run() == entry.EXIT_INTERRUPTED
    err = capsys.readouterr().err
    assert "interrupted" in err
    assert "Traceback" not in err


def test_broken_pipe_is_silent(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a, **k):
        raise BrokenPipeError

    monkeypatch.setattr(cli, "main", boom)
    monkeypatch.setattr(entry, "_silence_stdout", lambda: None)
    assert entry.run() == entry.EXIT_BROKEN_PIPE


@pytest.mark.parametrize("code, expected", [(None, 0), (0, 0), (3, 3)])
def test_system_exit_codes(monkeypatch: pytest.MonkeyPatch, code, expected) -> None:
    def boom(*a, **k):
        raise SystemExit(code)

    monkeypatch.setattr(cli, "main", boom)
    assert entry.run() == expected


def test_system_exit_with_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom(*a, **k):
        raise SystemExit("port 5432 is taken")

    monkeypatch.setattr(cli, "main", boom)
    assert entry.run() == 1
    assert "port 5432 is taken" in capsys.readouterr().err
