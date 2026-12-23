"""Run pr-evidence over past changes and tabulate the labels.

pairs file: one `base,head,expected` row per change; expected names are separated by spaces.
"""

import argparse
import csv
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from previdence.pipeline import run_pipeline

WHO = {
    f"GIT_{role}_{key}": value
    for role in ("AUTHOR", "COMMITTER")
    for key, value in (("NAME", "replay"), ("EMAIL", "replay@localhost"))
}


def _git(repo: Path, *args: str, env: dict | None = None, data: bytes | None = None) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, input=data, env=env
    )
    return done.stdout.decode().strip()


def _with_overlay(repo: Path, sha: str, parent: str | None, overlay: Path) -> str:
    """A temporary commit holding sha's files plus the overlay. Nothing is checked out or branched."""
    with tempfile.TemporaryDirectory() as tmp:
        env = os.environ | WHO | {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        _git(repo, "read-tree", sha, env=env)
        for file in sorted(p for p in overlay.rglob("*") if p.is_file()):
            blob = _git(repo, "hash-object", "-w", "--stdin", data=file.read_bytes())
            path = file.relative_to(overlay).as_posix()
            _git(repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
        tree = _git(repo, "write-tree", env=env)
        parents = ["-p", parent] if parent else []
        return _git(repo, "commit-tree", tree, *parents, "-m", "replay", env=env)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--pairs", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--overlay", type=Path, help="directory with .evidence.yml and evidence/")
    args = parser.parse_args(argv)

    pairs = [line.split(",") for line in args.pairs.read_text(encoding="utf-8").splitlines() if line.strip()]
    results = args.out.with_suffix("")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        table = csv.writer(f)
        table.writerow(["head", "label", "reasons"])
        for number, (base, head, expected) in enumerate(pairs):
            try:
                old, new = base, head
                if args.overlay:
                    old = _with_overlay(args.repo, base, None, args.overlay)
                    # Parented on the temporary base so their merge base is that commit.
                    new = _with_overlay(args.repo, head, old, args.overlay)
                result = run_pipeline(
                    args.repo, old, new, results / f"{number}-{head[:12]}", expected.split()
                )
                row = [head, result.label, "; ".join(result.reasons)]
            except Exception as e:  # one change that cannot run must not lose the others
                row = [head, "error", f"{type(e).__name__}: {e}"]
            table.writerow(row)
            f.flush()
            print(number + 1, "/", len(pairs), head[:12], row[1], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
