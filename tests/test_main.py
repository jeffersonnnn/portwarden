import pytest

from portwarden import __main__ as entry_mod
from portwarden.__main__ import (
    EXIT_FAILURE,
    EXIT_INTERRUPTED,
    EXIT_OK,
    normalize_exit,
    run,
)


@pytest.mark.parametrize(
    "value, expected",
    [
        (None, EXIT_OK),
        (0, EXIT_OK),
        (2, 2),
        (False, EXIT_OK),
        (True, EXIT_FAILURE),
        (object(), EXIT_FAILURE),
    ],
)
def test_normalize_exit(value, expected):
    assert normalize_exit(value) == expected


def test_normalize_exit_string_writes_message(capsys):
    assert normalize_exit("boom") == EXIT_FAILURE
    assert "boom" in capsys.readouterr().err


def test_run_passes_argv_and_returns_code():
    seen = {}

    def entry(argv):
        seen["argv"] = argv
        return 3

    assert run(["check"], entry=entry) == 3
    assert seen["argv"] == ["check"]


def test_run_honours_system_exit():
    def entry(argv):
        raise SystemExit(2)

    assert run([], entry=entry) == 2


def test_run_system_exit_none_is_success():
    def entry(argv):
        raise SystemExit()

    assert run([], entry=entry) == EXIT_OK


def test_run_keyboard_interrupt(capsys):
    def entry(argv):
        raise KeyboardInterrupt

    assert run([], entry=entry) == EXIT_INTERRUPTED
    assert "interrupted" in capsys.readouterr().err


def test_run_broken_pipe_is_quiet(monkeypatch):
    calls = []
    monkeypatch.setattr(entry_mod, "_silence_stdout", lambda: calls.append(True))

    def entry(argv):
        raise BrokenPipeError

    assert run([], entry=entry) == EXIT_OK
    assert calls == [True]


def test_run_does_not_swallow_unexpected_errors():
    def entry(argv):
        raise RuntimeError("bug")

    with pytest.raises(RuntimeError):
        run([], entry=entry)
