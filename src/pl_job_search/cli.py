"""The `pl-job-search` command line interface."""

import argparse
from collections.abc import Sequence
from pathlib import Path

from .application import LEVELS
from .assess_command import AssessOptions, assess
from .collect_command import collect
from .log_setup import configure_logging


def _threshold(value: str) -> float:
    try:
        threshold = float(value)
    except ValueError as exc:
        msg = f"invalid float value: {value!r}"
        raise argparse.ArgumentTypeError(msg) from exc
    max_score = len(LEVELS) - 1
    if not 0 <= threshold <= max_score:
        msg = f"must be between 0 and {max_score}"
        raise argparse.ArgumentTypeError(msg)
    return threshold


def _max_required_years(value: str) -> int:
    try:
        years = int(value)
    except ValueError as exc:
        msg = f"invalid int value: {value!r}"
        raise argparse.ArgumentTypeError(msg) from exc
    if years < 0:
        msg = "must be nonnegative"
        raise argparse.ArgumentTypeError(msg)
    return years


def _parse_arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="pl-job-search",
        description="Collect job offers and score them against a CV PDF",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    collect_parser = commands.add_parser(
        "collect",
        help="Export job offers to JSON Lines",
        description="Export job offers to JSON Lines",
    )
    collect_parser.add_argument("input", type=Path, help="CSV file with a 'url' column")
    collect_parser.add_argument("output", type=Path, help="Persistent .jsonl path")

    assess_parser = commands.add_parser(
        "assess",
        help="Score job offers against a CV PDF",
        description="Score job offers against a CV PDF",
    )
    assess_parser.add_argument("offers", type=Path, help="Input offers JSONL")
    assess_parser.add_argument("cv", type=Path, help="Local CV PDF")
    assess_parser.add_argument("history", type=Path, help="All assessments JSONL")
    assess_parser.add_argument("shortlist", type=Path, help="Selected offers CSV")
    assess_parser.add_argument(
        "--threshold",
        type=_threshold,
        default=2.0,
        help="Minimum score from 0 to 4 (default: 2.0)",
    )
    assess_parser.add_argument("--exclusions", type=Path, help="Exclusions JSON file")
    assess_parser.add_argument(
        "--max-required-years",
        type=_max_required_years,
        default=5,
        help="Score clear requirements above this many years as No fit (default: 5)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the `collect` or the `assess` command.

    Args:
        argv (Sequence[str] | None): The arguments, or None to read them from the command line.

    Returns:
        int: The exit code of the command.

    Raises:
        SystemExit: With code 2 for wrong arguments, with code 0 after showing help.

    """
    configure_logging()
    args = _parse_arguments(argv)
    if args.command == "collect":
        return collect(args.input, args.output)
    return assess(
        AssessOptions(
            offers=args.offers,
            cv=args.cv,
            history=args.history,
            shortlist=args.shortlist,
            threshold=args.threshold,
            exclusions=args.exclusions,
            max_required_years=args.max_required_years,
        )
    )
