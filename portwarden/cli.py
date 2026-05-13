"""Command line entry point for portwarden.

The ``check`` command is designed to be dropped into a git hook or a make
target: it exits non-zero as soon as a collision is detected so that the
calling tool fails fast.

Exit codes:
    0  no collisions (or only warnings without --strict)
    1  collisions found
    2  usage or runtime error
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional, Sequence

from portwarden import __version__
from portwarden.report import CheckReport, filter_ignored, make_reporter

EXIT_OK = 0
EXIT_CONFLICT = 1
EXIT_ERROR = 2


def _parse_port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid port: {value!r}") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError(f"port out of range: {port}")
    return port


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="portwarden",
        description="Detect and resolve local port collisions before they break your stack.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    check = sub.add_parser(
        "check",
        help="fail fast if declared ports collide with each other or with live listeners",
    )
    check.add_argument(
        "root",
        nargs="?",
        default=".",
        help="project directory to scan (default: current directory)",
    )
    check.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="output format",
    )
    check.add_argument(
        "--no-live",
        action="store_true",
        help="only compare static declarations; skip socket and container inspection",
    )
    check.add_argument(
        "--ignore",
        type=_parse_port,
        action="append",
        default=[],
        metavar="PORT",
        help="ignore collisions on PORT (repeatable)",
    )
    check.add_argument(
        "--strict",
        action="store_true",
        help="treat warnings as failures",
    )
    check.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="print nothing when the check passes",
    )
    check.set_defaults(func=cmd_check)
    return parser


def _collect_declarations(root: Path):
    from portwarden.scanners import scan_project

    return list(scan_project(root))


def _collect_listeners():
    from portwarden.live import snapshot_listeners

    return list(snapshot_listeners())


def run_check(
    root: Path,
    live: bool = True,
    ignore: Sequence[int] = (),
) -> CheckReport:
    """Run the full pre-flight pipeline and return a report."""
    from portwarden.conflicts import detect_conflicts

    declarations = _collect_declarations(root)
    listeners = _collect_listeners() if live else []
    conflicts = detect_conflicts(declarations, listeners)
    conflicts = filter_ignored(conflicts, ignore)
    return CheckReport(
        root=str(root),
        declared_count=len(declarations),
        listener_count=len(listeners),
        conflicts=conflicts,
        live_enabled=live,
    )


def cmd_check(args: argparse.Namespace) -> int:
    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        print(f"portwarden: not a directory: {root}", file=sys.stderr)
        return EXIT_ERROR

    try:
        report = run_check(root, live=not args.no_live, ignore=args.ignore)
    except PermissionError as exc:
        print(
            f"portwarden: permission denied while inspecting sockets ({exc}); "
            "retry with elevated privileges or pass --no-live",
            file=sys.stderr,
        )
        return EXIT_ERROR

    reporter = make_reporter(args.format, quiet=args.quiet)
    reporter.render(report)
    return EXIT_CONFLICT if report.failed(strict=args.strict) else EXIT_OK


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return EXIT_ERROR
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
