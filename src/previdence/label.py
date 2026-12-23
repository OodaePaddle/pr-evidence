import ast
import re
from collections.abc import Callable
from dataclasses import replace
from urllib.parse import quote

from .config import Config
from .report import Result

RULES_VERSION = 1  # raise on any change to the rules below
LOW, MEDIUM, HIGH = "risk: low", "risk: medium", "risk: high"
DEFAULT_PROTECTED = [
    ".evidence.yml",
    "evidence/**",
    ".github/**",
    "**/requirements*.txt",
    "**/pyproject.toml",
    "**/setup.py",
    "**/setup.cfg",
    "**/Pipfile*",
    "**/*.lock",
    "**/package.json",
    "**/package-lock.json",
    "**/migrations/**",
]
DEFAULT_TESTS = ["tests/**", "**/test_*.py", "**/*_test.py"]


def parse_expected(body: str) -> list[str]:
    found = re.search(r"^[ \t]*expect-changes:[ \t]*\[([^\]\r\n]*)\][ \t]*\r?$", body or "", re.M)
    return [n.strip() for n in found[1].split(",") if n.strip()] if found else []


def glob_match(path: str, pattern: str) -> bool:
    regex = ""
    for part in re.split(r"(\*\*/|\*\*|\*|\?)", pattern):
        regex += {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*", "?": "[^/]"}.get(part, re.escape(part))
    return re.fullmatch(regex, path) is not None


def _matches(path: str, patterns: list[str]) -> bool:
    return any(glob_match(path, p) for p in patterns)


def _bound(node: ast.stmt) -> set[str]:
    """Names a top-level statement defines. A star import binds anything, shown as '*'."""
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return {a.asname or a.name.split(".")[0] for a in node.names}
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {node.name}
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def only_adds_tests(base_src: str, head_src: str) -> bool:
    try:
        base, head = ast.parse(base_src).body, ast.parse(head_src).body
    except (SyntaxError, ValueError):
        return False
    remaining = [ast.dump(n) for n in base]
    taken = set().union(*map(_bound, base)) if base else set()
    added = []
    for node in head:
        dump = ast.dump(node)
        if dump in remaining:
            remaining.remove(dump)
        else:
            added.append(node)
    if remaining:
        return False
    for node in added:
        is_test = (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("test_")
            or isinstance(node, ast.ClassDef)
            and node.name.startswith("Test")
        )
        if not (is_test or isinstance(node, (ast.Import, ast.ImportFrom))):
            return False
        names = _bound(node)
        if "*" in names or names & taken:
            return False
        taken |= names
    return True


def only_adds_scenarios(base_cfg: Config, head_cfg: Config) -> bool:
    same_settings = replace(base_cfg, scenarios=[]) == replace(head_cfg, scenarios=[])
    return same_settings and all(s in head_cfg.scenarios for s in base_cfg.scenarios)


def assess_files(
    files: dict[str, str],
    base_cfg: Config | None,
    head_cfg: Config,
    base_src: Callable[[str], str],
    head_src: Callable[[str], str],
) -> tuple[list, list, bool]:
    """From {path: added|modified|removed}: (exempt files, edited tests, config changed)."""
    exempt, edited = [], []
    config_changed = base_cfg is None
    test_globs = head_cfg.tests or DEFAULT_TESTS
    for path, status in files.items():
        if path == ".evidence.yml":
            if status == "modified" and base_cfg and only_adds_scenarios(base_cfg, head_cfg):
                exempt.append(path)
            else:
                config_changed = True
        elif path.startswith("evidence/"):
            if status == "added":
                exempt.append(path)
            else:
                config_changed = True
        elif path.rsplit("/", 1)[-1] == "conftest.py":
            edited.append(path)
        elif path.endswith(".py") and _matches(path, test_globs):
            if status == "added" or status == "modified" and only_adds_tests(base_src(path), head_src(path)):
                exempt.append(path)
            else:
                edited.append(path)
    return exempt, edited, config_changed


def decide(r: Result, cfg: Config) -> tuple[str, list[str]]:
    reasons = []
    expected_change = False
    if not r.scenarios:
        reasons.append("there are no scenarios")
    statuses = {s.name: s.status for s in r.scenarios}
    for name, status in statuses.items():
        added = status == "new" and name not in r.broken_on_base
        if status in ("unstable", "failed"):
            reasons.append(f"scenario {name} is {status}")
        elif status in ("changed", "new"):
            if added or name in r.expected:
                expected_change = True
            else:
                reasons.append(f"scenario {name} is {status} and was not expected")
    for name in r.expected:
        if name not in statuses:
            reasons.append(f"expected scenario {name} does not exist")
        elif statuses[name] == "unchanged":
            reasons.append(f"expected scenario {name} did not change")
    for what, ok in (("tests", r.test_ok), ("lint", r.lint_ok)):
        if ok is not True:
            reasons.append(f"{what} {'are not configured' if ok is None else 'failed'}")

    protected = DEFAULT_PROTECTED + cfg.protected

    def counts(path: str) -> bool:
        if path in r.exempt:
            return False
        return _matches(path, protected) or not _matches(path, cfg.docs)

    reasons += [f"{p} has changed lines no scenario ran" for p in r.uncovered if counts(p)]
    reasons += [f"coverage is unavailable for {p}" for p in r.unmeasured if counts(p)]
    if r.config_changed:
        reasons.append("the scenarios or config were edited")
    reasons += [f"existing test {p} was edited or deleted" for p in r.edited_tests]
    reasons += [
        f"protected path {p} changed" for p in r.changed_files if p not in r.exempt and _matches(p, protected)
    ]
    if reasons:
        return HIGH, reasons
    return (MEDIUM, ["only the expected scenarios changed"]) if expected_change else (LOW, [])


def _remove(label: str, repo: str, pr: int, gh) -> None:
    try:
        gh(["api", "-X", "DELETE", f"repos/{repo}/issues/{pr}/labels/{quote(label)}"])
    except RuntimeError as e:
        if "404" not in str(e):
            raise


def revoke(repo: str, pr: int, gh) -> None:
    for label in (LOW, MEDIUM, HIGH):
        _remove(label, repo, pr, gh)


def apply_label(label: str, repo: str, pr: int, gh) -> None:
    for other in (LOW, MEDIUM, HIGH):
        if other != label:
            _remove(other, repo, pr, gh)
    gh(["api", f"repos/{repo}/issues/{pr}/labels", "-f", f"labels[]={label}"])
