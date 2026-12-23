import argparse
import os
import sys
from pathlib import Path

from .config import ConfigError
from .label import parse_expected, revoke
from .pipeline import run_pipeline
from .publish import describe, publish, run_gh, shadow
from .report import Result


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
    run.add_argument("--expect", type=names, help="default: read from $PR_BODY")
    post = commands.add_parser("publish", help="post a result to its pull request")
    post.add_argument("--result", required=True, type=Path)
    post.add_argument("--repo", required=True)
    post.add_argument("--pr", required=True, type=int)
    drop = commands.add_parser("revoke", help="remove the risk labels from a pull request")
    drop.add_argument("--repo", required=True)
    drop.add_argument("--pr", required=True, type=int)
    log = commands.add_parser("shadow", help="count merged pull requests by risk label and outcome")
    log.add_argument("--repo", required=True)
    args = parser.parse_args(argv)

    try:
        if args.command == "shadow":
            print(describe(shadow(args.repo, run_gh)))
            return 0
        if args.command == "revoke":
            revoke(args.repo, args.pr, run_gh)
            return 0
        if args.command == "publish":
            publish(Result.from_json(args.result.read_text(encoding="utf-8")), args.repo, args.pr, run_gh)
            return 0
        result = run_pipeline(
            args.repo,
            args.base,
            args.head,
            args.out,
            args.expect if args.expect is not None else parse_expected(os.environ.get("PR_BODY", "")),
        )
    except (ConfigError, RuntimeError) as e:
        print(f"pr-evidence: {e}", file=sys.stderr)
        return 2
    print(result.label)
    return 0
