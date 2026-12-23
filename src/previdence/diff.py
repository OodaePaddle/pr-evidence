import re
from dataclasses import dataclass
from pathlib import Path

from .workspace import git

HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", re.M)


@dataclass
class FileChange:
    path: str
    removed: set[int]  # line numbers in base
    added: set[int]  # line numbers in head
    binary: bool


def _lines(start: str, count: str | None) -> range:
    return range(int(start), int(start) + int(1 if count is None else count))


def changes(repo: Path, base: str, head: str) -> list[FileChange]:
    diff = ("diff", "--no-renames", "--no-ext-diff", "--no-textconv")
    found = []
    for entry in git(repo, *diff, "--numstat", "-z", base, head).split("\0"):
        if not entry:
            continue
        added_count, _, path = entry.split("\t", 2)
        change = FileChange(path, set(), set(), binary=added_count == "-")
        if not change.binary:
            patch = git(repo, "--literal-pathspecs", *diff, "-U0", base, head, "--", path)
            for hunk in HUNK.finditer(patch):
                change.removed.update(_lines(hunk[1], hunk[2]))
                change.added.update(_lines(hunk[3], hunk[4]))
        found.append(change)
    return found
