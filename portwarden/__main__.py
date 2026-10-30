"""Entry point for ``python -m portwarden``.

Wraps :func:`portwarden.cli.main` so the tool behaves well in shells and
git hooks:

* ``Ctrl-C`` exits with status 130 and no traceback.
* Piping into ``head`` or another reader that closes early does not dump a
  ``BrokenPipeError`` traceback to stderr.
* An integer or ``None`` returned by ``main`` is used as the exit status.
"""

from __future__ import annotations

import os
import sys

from portwarden import cli

EXIT_INTERRUPTED = 130
EXIT_BROKEN_PIPE = 1


def _silence_stdout() -> None:
    """Point stdout at /dev/null so the interpreter's final flush stays quiet."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except (OSError, ValueError, AttributeError):
        # stdout may be closed or not backed by a real file descriptor.
        pass


def _normalise_status(result: object) -> int:
    if result is None:
        return 0
    if isinstance(result, bool):
        return int(result)
    if isinstance(result, int):
        return result
    # Anything unexpected is treated as a generic failure.
    return 1


def run() -> int:
    """Invoke the CLI and translate interruptions into exit codes."""
    try:
        result = cli.main()
    except KeyboardInterrupt:
        sys.stderr.write("\nportwarden: interrupted\n")
        return EXIT_INTERRUPTED
    except BrokenPipeError:
        _silence_stdout()
        return EXIT_BROKEN_PIPE
    except SystemExit as exc:
        code = exc.code
        if code is None or isinstance(code, int):
            return _normalise_status(code)
        # SystemExit("message") prints the message and exits 1.
        sys.stderr.write(f"{code}\n")
        return 1
    return _normalise_status(result)


if __name__ == "__main__":
    sys.exit(run())
