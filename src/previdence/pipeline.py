import subprocess
import tempfile
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path

from . import coverage
from .compare import Capture, classify
from .config import Config, ConfigError, load_config
from .diff import changes
from .label import RULES_VERSION, assess_files, decide
from .report import Result, ScenarioResult, render_html, render_markdown
from .runner import run_scenario, sh
from .serve import ServeError, serving
from .workspace import Side, git, make_side, remove_side


def read_config(repo: Path, sha: str) -> Config:
    try:
        return load_config(git(repo, "show", f"{sha}:.evidence.yml"))
    except RuntimeError as e:
        raise ConfigError(f"no .evidence.yml in {sha[:12]}") from e


def _step(name: str, command: str | None, side: Side) -> str | None:
    """Run setup or reset. Returns why it failed, or None."""
    if not command:
        return None
    try:
        done = sh(command, side)
    except subprocess.TimeoutExpired:
        return f"{name} timed out"
    if done.returncode:
        return f"{name} failed: exit {done.returncode}\n{done.stderr.decode('utf-8', 'replace')[-2000:]}"
    return None


def _check(command: str | None, side: Side, broken: str | None) -> bool | None:
    if not command:
        return None
    return not broken and _step("check", command, side) is None


def _pass(cfg: Config, side: Side, broken: str | None, data: Path) -> tuple[list[Capture], str | None, bool]:
    """One pass over the scenarios: captures, why it failed, whether the server stopped cleanly."""
    broken = broken or _step("reset", cfg.reset, side)
    stop = None
    if not broken:
        side = replace(side, env=coverage.enable(side, data))  # not for reset, only what scenarios run
        try:
            with serving(cfg.serve, side) if cfg.serve else nullcontext() as stop:
                captures = [run_scenario(s, side) for s in cfg.scenarios]
        except ServeError as e:
            broken = str(e)
    if broken:
        return [Capture(-1, b"", b"", {}, broken) for _ in cfg.scenarios], broken, True
    return captures, None, stop is None or stop.clean


def _source(repo: Path, sha: str, path: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), "show", f"{sha}:{path}"], check=True, capture_output=True)
    return done.stdout.decode("utf-8-sig")


def run_pipeline(repo: Path, base: str, head: str, out: Path, expected: list[str]) -> Result:
    repo, out = Path(repo).resolve(), Path(out).resolve()
    base, head = (git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}").strip() for ref in (base, head))
    base = git(repo, "merge-base", base, head).strip()  # what the PR changed, not what base gained since
    cfg = read_config(repo, head)
    try:
        base_cfg = read_config(repo, base)
    except ConfigError:
        base_cfg = None
    entries = git(repo, "diff", "--name-status", "--no-renames", "-z", base, head).split("\0")
    kinds = {"A": "added", "D": "removed"}
    files = {
        path: kinds.get(code, "modified") for code, path in zip(entries[::2], entries[1::2], strict=False)
    }
    old_names = {s.name for s in base_cfg.scenarios} if base_cfg else set()

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        sides = []
        try:
            for name, sha, overlay in (("base", base, head), ("head", head, None)):
                sides.append(make_side(repo, sha, Path(tmp), name, overlay))
            base_side, head_side = sides
            base_data, head_data = Path(tmp).resolve() / "base-cov", Path(tmp).resolve() / "head-cov"
            base_broken = _step("setup", cfg.setup, base_side)
            head_broken = _step("setup", cfg.setup, head_side)
            first, first_broken, first_clean = _pass(cfg, base_side, base_broken, base_data)
            second, second_broken, second_clean = _pass(cfg, base_side, base_broken, base_data)
            new, new_broken, new_clean = _pass(cfg, head_side, head_broken, head_data)
            broken = first_broken or second_broken or new_broken

            roots = (str(base_side.root), str(base_side.root), str(head_side.root))
            scenarios = []
            for s, b1, b2, h in zip(cfg.scenarios, first, second, new, strict=False):
                status, diff = ("failed", broken) if broken else classify(b1, b2, h, cfg.normalize, roots)
                if s.name not in old_names and status in ("changed", "unchanged", "unstable", "new"):
                    status, diff = "new", diff
                scenarios.append(ScenarioResult(s.name, status, diff))

            check_broken = head_broken or _step("reset", cfg.reset, head_side)
            test_ok = _check(cfg.test, head_side, check_broken)
            lint_ok = _check(cfg.lint, head_side, check_broken)

            # An unclean server stop may have lost data, so that side counts as unmeasured.
            base_run = coverage.collect(base_side, base_data) if first_clean and second_clean else None
            head_run = coverage.collect(head_side, head_data) if new_clean else None
            missed, unmeasured = coverage.uncovered(
                changes(repo, base, head),
                lambda path: _source(repo, base, path),
                lambda path: _source(repo, head, path),
                base_run,
                head_run,
            )
        finally:
            for side in sides:
                remove_side(repo, side)

    exempt, edited_tests, config_changed = assess_files(
        files, base_cfg, cfg, lambda path: _source(repo, base, path), lambda path: _source(repo, head, path)
    )
    result = Result(
        base_sha=base,
        head_sha=head,
        scenarios=scenarios,
        test_ok=test_ok,
        lint_ok=lint_ok,
        changed_files=list(files),
        uncovered=missed,
        unmeasured=unmeasured,
        config_changed=config_changed,
        expected=expected,
        label="",
        rules_version=RULES_VERSION,
        exempt=exempt,
        edited_tests=edited_tests,
        broken_on_base=[s.name for s in scenarios if s.status == "new" and s.name in old_names],
    )
    result.label, result.reasons = decide(result, cfg)
    write(result, out)
    return result


def write(result: Result, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(result.to_json(), encoding="utf-8")
    (out / "report.html").write_text(render_html(result), encoding="utf-8")
    (out / "summary.md").write_text(render_markdown(result), encoding="utf-8")
