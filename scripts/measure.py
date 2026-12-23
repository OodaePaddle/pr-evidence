"""Inject bugs into the sample apps and record what pr-evidence says about each."""

import argparse
import csv
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cosmic_ray.plugins
from cosmic_ray.mutating import mutate_code

from previdence.pipeline import run_pipeline

SEED = 1
SOURCE = {"cli": "invoice.py", "api": "app.py"}
# Edits that should change no behaviour, to count false alarms.
NEUTRAL = {
    "cli": [
        ('"""Invoices from a CSV of orders."""', '"""Build invoices from a CSV of orders."""'),
        ("def line_total(row):\n", "# one order line, after volume discount\ndef line_total(row):\n"),
        (
            '    spent = defaultdict(float)\n    for row in rows:\n'
            '        spent[row["customer"]] += line_total(row)\n'
            "    ranked = sorted(spent.items(),",
            '    totals = defaultdict(float)\n    for row in rows:\n'
            '        totals[row["customer"]] += line_total(row)\n'
            "    ranked = sorted(totals.items(),",
        ),
        (
            '    total = row["qty"] * row["price"]\n    if row["qty"] >= 10:\n',
            '    quantity = row["qty"]\n    total = quantity * row["price"]\n    if quantity >= 10:\n',
        ),
        ("    return ranked[:count]\n", "    best = ranked[:count]\n    return best\n"),
    ],
    "api": [
        (
            '"""A small task API on the standard library."""',
            '"""A task API using only the standard library."""',
        ),
        ("class Store:\n", 'class Store:\n    """Tasks held in memory."""\n\n'),
        ("        found = list(self.tasks.values())\n", "        found = [*self.tasks.values()]\n"),
        (
            '        done = sum(1 for t in self.tasks.values() if t["done"])\n',
            '        done = len([t for t in self.tasks.values() if t["done"]])\n',
        ),
        ("        del self.tasks[task_id]\n", "        self.tasks.pop(task_id)\n        return None\n"),
    ],
}


def mutants(source: str) -> list[tuple[str, str]]:
    """Every single-point mutant cosmic-ray can make without operator arguments: (name, code)."""
    found, seen = [], {source}
    for name in sorted(cosmic_ray.plugins.operator_names()):
        try:
            operator = cosmic_ray.plugins.get_operator(name)()
        except Exception:  # some operators need arguments
            continue
        for occurrence in range(10_000):
            code = mutate_code(source, operator, occurrence)
            if code is None:
                break
            if code in seen:
                continue
            try:
                compile(code, "mutant", "exec")
            except SyntaxError:
                continue
            seen.add(code)
            found.append((f"{name}#{occurrence}", code))
    return found


def choose(items: list, count: int) -> list:
    if count >= len(items):
        return items
    return [items[i] for i in sorted(random.Random(SEED).sample(range(len(items)), count))]


def _git(repo: Path, *args: str) -> str:
    who = ["-c", "user.name=measure", "-c", "user.email=measure@localhost", "-c", "core.autocrlf=false"]
    done = subprocess.run(["git", *who, "-C", str(repo), *args], check=True, capture_output=True, text=True)
    return done.stdout.strip()


def sample_repo(sample: Path, target: Path) -> Path:
    shutil.copytree(sample, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    _git(target, "init", "-q")
    _git(target, "add", "-A")
    _git(target, "commit", "-qm", "sample")
    return target


def run_change(repo: Path, path: str, code: str, work: Path) -> dict:
    """Commit one edit on a detached head, run the pipeline on it, and go back."""
    base = _git(repo, "rev-parse", "HEAD")
    original = (repo / path).read_bytes()
    (repo / path).write_text(code, encoding="utf-8", newline="\n")
    _git(repo, "commit", "-qam", "change")
    try:
        with tempfile.TemporaryDirectory(dir=work) as out:
            r = run_pipeline(repo, base, "HEAD", Path(out), [])
    finally:
        _git(repo, "reset", "-q", "--hard", base)
        (repo / path).write_bytes(original)
    if any(s.status != "unchanged" for s in r.scenarios):
        outcome = "changed"
    elif r.uncovered or r.unmeasured:
        outcome = "uncovered_only"
    else:
        outcome = "missed"
    return {"outcome": outcome, "label": r.label, "tests_passed": r.test_ok}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=Path, default=Path(__file__).parents[1] / "samples")
    parser.add_argument("--out", type=Path, default=Path("results.csv"))
    parser.add_argument("--count", type=int, default=40, help="mutants per sample, chosen with a fixed seed")
    parser.add_argument("--only", choices=sorted(SOURCE), help="measure one sample")
    args = parser.parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, open(args.out, "w", newline="") as f:
        table = csv.DictWriter(
            f, ["sample", "kind", "mutant", "outcome", "label", "tests_passed"], lineterminator="\n"
        )
        table.writeheader()
        for name, path in SOURCE.items():
            if args.only and name != args.only:
                continue
            repo = sample_repo(args.samples / name, Path(tmp) / name)
            source = (repo / path).read_text(encoding="utf-8")
            every = mutants(source)
            changes = [("bug", label, code) for label, code in choose(every, args.count)]
            changes += [
                ("neutral", f"neutral#{i}", source.replace(old, new))
                for i, (old, new) in enumerate(NEUTRAL[name])
            ]
            print(f"{name}: {len(every)} mutants, running {len(changes)} changes", flush=True)
            for number, (kind, label, code) in enumerate(changes, 1):
                row = run_change(repo, path, code, Path(tmp))
                table.writerow({"sample": name, "kind": kind, "mutant": label} | row)
                f.flush()
                print(name, number, label, row["outcome"], row["label"], flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
