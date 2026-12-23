import argparse
import sys
from pathlib import Path

from .config import ConfigError
from .pipeline import run_pipeline


def names(text: str) -> list[str]:
    return [n.strip() for n in text.split(",") if n.strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pr-evidence")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="compare two commits and write a report")
    run.add_argument("--repo", default=".", type=Path)
    run.add_argument("--base", required=True)
    run.add_argument("--head", required=True)
    run.add_argument("--out", required=True, type=Path)
    run.add_argument("--expect", default="", type=names)
    args = parser.parse_args(argv)

    try:
        result = run_pipeline(args.repo, args.base, args.head, args.out, args.expect)
    except (ConfigError, RuntimeError) as e:
        print(f"pr-evidence: {e}", file=sys.stderr)
        return 2
    print(result.label)
    return 0
