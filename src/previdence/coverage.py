import ast
from collections.abc import Callable
from pathlib import Path

from coverage import CoverageData

from .diff import FileChange
from .workspace import Side

RC = """[run]
parallel = true
sigterm = true
patch = _exit
source = {root}
data_file = {data}
disable_warnings = no-data-collected, module-not-measured, module-not-imported
"""


def enable(side: Side, data_dir: Path) -> dict[str, str]:
    """Environment that starts coverage in every Python process, ignoring the repo's own coverage settings."""
    data_dir.mkdir(parents=True, exist_ok=True)
    rc = data_dir / "coveragerc"
    rc.write_text(RC.format(root=side.root, data=data_dir / ".coverage"), encoding="utf-8")
    (data_dir / "sitecustomize.py").write_text(
        "import coverage\ncoverage.process_startup()\n", encoding="utf-8"
    )
    return side.env | {"PYTHONPATH": str(data_dir), "COVERAGE_PROCESS_START": str(rc)}


def collect(side: Side, data_dir: Path) -> dict[str, set[int]] | None:
    """Lines run per file, relative to the checkout. None if nothing at all was recorded."""
    root = side.root.resolve()
    ran: dict[str, set[int]] = {}
    for file in data_dir.glob(".coverage*"):
        data = CoverageData(str(file))
        data.read()
        for measured in data.measured_files():
            path = Path(measured).resolve()
            if path.is_relative_to(root):
                ran.setdefault(path.relative_to(root).as_posix(), set()).update(data.lines(measured) or ())
    return ran or None


def _is_docstring(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Constant)
        and isinstance(node.value.value, str)
    )


def statement_lines(source: str, lines: set[int]) -> set[int]:
    """Map lines to the first line of the innermost statement holding them; blanks and comments to nothing."""
    owner: dict[int, int | None] = {}
    text = source.splitlines()

    def claim(start: int, end: int, first: int | None) -> None:
        for n in range(start, end + 1):
            owner[n] = first

    def visit(node: ast.AST) -> None:  # parents first, so inner statements overwrite outer ones
        if isinstance(node, (ast.stmt, ast.excepthandler)):
            never_runs = isinstance(node, (ast.Global, ast.Nonlocal)) or _is_docstring(node)
            claim(node.lineno, node.end_lineno, None if never_runs else node.lineno)
            for decorator in getattr(node, "decorator_list", []):
                claim(decorator.lineno, decorator.end_lineno, decorator.lineno)
        elif isinstance(node, ast.match_case):
            claim(node.pattern.lineno, node.body[-1].end_lineno, node.pattern.lineno)
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(ast.parse(source))
    found = set()
    for n in lines:
        if 0 < n <= len(text) and text[n - 1].strip() and not text[n - 1].strip().startswith("#"):
            first = owner.get(n)
            if first is not None:
                found.add(first)
    return found


def uncovered(
    changes: list[FileChange],
    base_src: Callable[[str], str],
    head_src: Callable[[str], str],
    base_run: dict[str, set[int]] | None,
    head_run: dict[str, set[int]] | None,
) -> tuple[dict[str, list[str]], list[str]]:
    missed: dict[str, list[str]] = {}
    unmeasured: list[str] = []
    for change in changes:
        if change.binary or not change.path.endswith(".py"):
            unmeasured.append(change.path)
            continue
        entries: list[str] = []
        for side, lines, source, run in (
            ("base", change.removed, base_src, base_run),
            ("head", change.added, head_src, head_run),
        ):
            if not lines:
                continue
            try:
                text = source(change.path)
                needed = statement_lines(text, lines)
                ran = statement_lines(text, (run or {}).get(change.path, set()))
            except (SyntaxError, ValueError):
                unmeasured.append(change.path)
                break
            if needed and run is None:
                unmeasured.append(change.path)
                break
            entries += [f"{side}:{n}" for n in sorted(needed - ran)]
        else:
            if entries:
                missed[change.path] = entries
    return missed, unmeasured
