"""Entry point for ``python -m portwarden``.

The CLI itself lives in :mod:`portwarden.cli`. This module wraps it so that
every way of leaving the program maps to a predictable process exit code:

* a normal return value (``None``, ``bool`` or ``int``) is normalized,
* ``SystemExit`` raised by argument parsing is honoured,
* ``Ctrl-C`` exits with the conventional 130 instead of a traceback,
* a closed stdout (``portwarden scan | head``) exits quietly.

Keeping this logic here means the git hook / make target integration of the
``check`` command can rely on stable exit codes.
"""

from __future__ import annotations

import os
import sys
from typing import Callable, Optional, Sequence, Union

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_INTERRUPTED = 130

ExitValue = Union[None, bool, int, str]
Entry = Callable[[Optional[Sequence[str]]], ExitValue]


def normalize_exit(value: object) -> int:
    """Translate an arbitrary CLI result into a process exit code."""
    if value is None:
        return EXIT_OK
    if isinstance(value, bool):
        # ``True`` means "problems found" for check-style commands.
        return EXIT_FAILURE if value else EXIT_OK
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        # Mirrors ``sys.exit("message")`` semantics.
        if value:
            sys.stderr.write(value.rstrip("\n") + "\n")
        return EXIT_FAILURE
    return EXIT_FAILURE


def _silence_stdout() -> None:
    """Point stdout at devnull so interpreter shutdown doesn't re-raise EPIPE."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except (OSError, ValueError, AttributeError):
        # stdout may be a replaced object without a real file descriptor.
        pass


def _default_entry() -> Entry:
    from portwarden.cli import main

    return main


def run(argv: Optional[Sequence[str]] = None, entry: Optional[Entry] = None) -> int:
    """Run the CLI and return an exit code instead of raising."""
    if entry is None:
        entry = _default_entry()
    try:
        result = entry(argv)
    except SystemExit as exc:
        return normalize_exit(exc.code)
    except KeyboardInterrupt:
        sys.stderr.write("\nportwarden: interrupted\n")
        return EXIT_INTERRUPTED
    except BrokenPipeError:
        _silence_stdout()
        return EXIT_OK
    return normalize_exit(result)


def main() -> None:
    sys.exit(run())


if __name__ == "__main__":
    main()
