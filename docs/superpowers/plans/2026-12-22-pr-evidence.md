# PR Evidence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tool that runs a repo's scenarios on a PR's base and head, reports behavior changes and unexercised lines, and labels the PR `risk: low`, `risk: medium` or `risk: high`.

**Architecture:** A Python CLI checks out both commits into separate directories with separate virtualenvs, runs scenarios, compares normalized captures, and writes `result.json` plus HTML and Markdown. A second command, run in a separate CI job that executes no PR code, posts the comment and label.

**Tech Stack:** Python 3.11+, PyYAML, coverage.py 7.10+, pytest, ruff, `git` and `gh`.

**Spec:** `docs/superpowers/specs/2026-12-22-pr-evidence-design.md`

## Global Constraints

- Package `previdence` in `src/` layout; console command `pr-evidence`.
- CI target is `ubuntu-latest`. Local development on Windows must work, except server coverage, which is reported unavailable there.
- Scenario statuses, exact strings: `unchanged`, `changed`, `unstable`, `failed`, `new`.
- Labels, exact strings: `risk: low`, `risk: medium`, `risk: high`.
- Anything that cannot be measured is never reported as covered or unchanged, and leads to `risk: high`.
- No AI calls. Workflows use `pull_request`, never `pull_request_target`.

## Review Focus

1. Base and head installs leaking into each other (`pip install -e .`): each side must run its own code. Test in Task 3.
2. A server already listening on the `ready` port: fail, never test the stale server. Test in Task 6.
3. No scenarios, or no `test`/`lint` command: `risk: high`, never a vacuous `low`. Test in Task 8.
4. Binary or non-UTF-8 output: compared as bytes, no crash. Test in Task 2.
5. Checkout paths appearing in output (tracebacks): normalized, not reported as a change. Test in Task 3.

## Files

```
src/previdence/  config.py  compare.py  workspace.py  runner.py  serve.py
                 diff.py  coverage.py  label.py  report.py  pipeline.py  publish.py  cli.py
templates/evidence.yml      samples/{cli,api}/      scripts/measure.py
tests/test_<module>.py      tests/conftest.py           .github/workflows/ci.yml
```

Every task follows: write the tests, run `pytest tests/test_<module>.py -v` and see them fail, implement, see them pass, commit with `git commit -m "feat: <task name>"`.

---

### Task 1: Scaffold and config

**Files:** `pyproject.toml`, `.gitignore`, `src/previdence/__init__.py`, `config.py`, `tests/test_config.py`, `.github/workflows/ci.yml` (pytest and ruff on ubuntu-latest)

**Produces:**
- `load_config(text: str) -> Config`, raising `ConfigError(str)`
- `Config(setup, reset, test, lint: str|None; protected, docs, tests: list[str]; serve: Serve|None; scenarios: list[Scenario]; normalize: list[Rule])`
- `Serve(command: str, ready: str)`, `Scenario(name: str, run: str, outputs: list[str])`, `Rule(pattern: str, replace: str)`

- [ ] Run `git init`, then commit the spec and this plan.
- [ ] Tests:

```python
def test_defaults():
    c = load_config("scenarios:\n  - {name: a, run: echo hi}\n")
    assert (c.test, c.lint, c.docs) == (None, None, [])

@pytest.mark.parametrize("text", [
    "scenarios:\n  - {name: a}\n",                                 # no run
    "scenarios:\n  - {name: a, run: x}\n  - {name: a, run: y}\n",  # duplicate name
    "scenaros: []\n",                                              # unknown key
])
def test_rejects(text):
    with pytest.raises(ConfigError):
        load_config(text)
```

- [ ] Implement with `yaml.safe_load`. Commit.

### Task 2: Compare

**Files:** `compare.py`, `tests/test_compare.py`

**Consumes:** `Rule`
**Produces:**
- `Capture(exit_code: int, stdout: bytes, stderr: bytes, files: dict[str, bytes], error: str|None = None)`
- `normalize(data: bytes, rules: list[Rule], root: str) -> bytes`
- `classify(base1: Capture, base2: Capture, head: Capture, rules, roots: tuple[str, str, str]) -> tuple[str, str]` returning (status, diff text)

- [ ] Tests (`cap(out, **kw)` builds a Capture):

```python
@pytest.mark.parametrize("b1,b2,head,status", [
    (cap(b"1"), cap(b"1"), cap(b"1"), "unchanged"),
    (cap(b"1"), cap(b"1"), cap(b"2"), "changed"),
    (cap(b"1"), cap(b"2"), cap(b"1"), "unstable"),
    (cap(error="x"), cap(error="x"), cap(b"1"), "new"),
    (cap(b"1"), cap(b"1"), cap(error="x"), "failed"),
    (cap(error="x"), cap(error="x"), cap(error="x"), "failed"),
    (cap(error="x"), cap(b"1"), cap(b"1"), "unstable"),
    (cap(b"\xff\x00"), cap(b"\xff\x00"), cap(b"\xff\x01"), "changed"),
])
def test_classify(b1, b2, head, status):
    assert classify(b1, b2, head, [], ("/b", "/b", "/h"))[0] == status

def test_normalize_rules_and_root():
    rules = [Rule(r"\d{4}-\d{2}-\d{2}", "<date>")]
    assert normalize(b"/w/head/a.py 2026-01-01", rules, "/w/head") == b"<root>/a.py <date>"
```

Also assert that a changed exit code, and a changed, added or missing output file, each give `changed`.

- [ ] Implement. Rules apply only to data that decodes as UTF-8. Diff text uses `difflib.unified_diff`, or "binary content differs". Commit.

### Task 3: Workspaces and command runner

**Files:** `workspace.py`, `runner.py`, `tests/test_workspace.py`, `tests/test_runner.py`, `tests/conftest.py`

**Consumes:** `Config`, `Scenario`, `Capture`
**Produces:**
- `Side(root: Path, venv: Path, env: dict[str, str])`
- `make_side(repo: Path, sha: str, work: Path, name: str, overlay_sha: str|None = None) -> Side`: detached `git worktree` at `work/name/src`, venv at `work/name/venv` (outside the checkout) with coverage installed and first on `PATH`. `overlay_sha` copies `.evidence.yml` and `evidence/` from that commit.
- `sh(command: str, side: Side, timeout: int = 600) -> subprocess.CompletedProcess[bytes]`
- `run_scenario(s: Scenario, side: Side, timeout: int = 300) -> Capture`
- Fixture `git_repo(base: dict[str, str], head: dict[str, str]) -> (path, base_sha, head_sha)`

Scripts a scenario or `reset` uses must live in `evidence/`.

- [ ] Tests:

```python
def test_each_side_runs_its_own_code(git_repo, tmp_path):
    # a minimal installable package `app` that prints "old" at base and "new" at head
    repo, base, head = git_repo(PKG_OLD, PKG_NEW)
    a = make_side(repo, base, tmp_path, "base")
    b = make_side(repo, head, tmp_path, "head")
    for side in (a, b):
        assert sh("pip install -e .", side).returncode == 0
    s = Scenario("p", "python -m app", [])
    assert run_scenario(s, a).stdout.strip() == b"old"
    assert run_scenario(s, b).stdout.strip() == b"new"
```

Also: a missing listed output file sets `error`; a timeout sets `error` and kills the process tree; a nonzero exit is not an error; outputs left by an earlier run are deleted before each run; an output path escaping the root (`../x`) sets `error`; an end-to-end `classify` of a traceback printed from both roots is `unchanged`.

- [ ] Implement. Commit.

### Task 4: Pipeline, report and CLI (first usable milestone)

**Files:** `pipeline.py`, `report.py`, `cli.py`, `tests/test_pipeline.py`, `tests/test_report.py`

**Consumes:** everything above
**Produces:**
- `ScenarioResult(name: str, status: str, diff: str)`
- `Result(base_sha, head_sha: str; scenarios: list[ScenarioResult]; test_ok, lint_ok: bool|None; changed_files: list[str]; uncovered: dict[str, list[str]]; unmeasured: list[str]; config_changed: bool; expected: list[str]; label: str; reasons: list[str]; rules_version: int)`, with `to_json()` / `from_json()`
- `run_pipeline(repo: Path, base: str, head: str, out: Path, expected: list[str]) -> Result`
- `render_markdown(r: Result) -> str`, `render_html(r: Result) -> str`
- CLI: `pr-evidence run --repo . --base SHA --head SHA --out DIR [--expect a,b]` writes `result.json`, `report.html`, `summary.md`

Order per side: `setup` once. Then passes base, base, head, each `reset` then scenarios. Then on head `reset`, `test`, `lint`. A failed `setup` or `reset` marks every scenario `failed`. Until Task 8, `label` is always `risk: high`.

- [ ] Tests: a two-commit repo with one stable, one changed and one random-output scenario yields `unchanged`, `changed`, `unstable`; `reset` runs exactly once before each of the three passes and once before `test`; failing `lint` gives `lint_ok is False`; a missing command gives `None`; editing `.evidence.yml` sets `config_changed`; `Result.from_json(r.to_json()) == r`.
- [ ] Test: `render_html` escapes a diff containing `<script>`; `render_markdown` puts names and paths in code spans with backticks and newlines stripped, so `@someone` cannot mention, and includes no diff text.
- [ ] Implement. Commit.

### Task 5: CI workflow and PR comment

**Files:** `publish.py`, `cli.py`, `templates/evidence.yml`, `tests/test_publish.py`

**Produces:**
- `Gh = Callable[[list[str]], str]` (runs `gh`; faked in tests)
- `publish(result: Result, repo: str, pr: int, gh: Gh) -> None`
- CLI: `pr-evidence publish --result PATH --repo OWNER/NAME --pr N`

The comment is found by the marker `<!-- pr-evidence -->` authored by `github-actions[bot]`, then updated; otherwise created. If the PR head no longer equals `result.head_sha`, post nothing.

Workflow jobs: `run` has `permissions: contents: read`, checkout with `fetch-depth: 0` and `persist-credentials: false`, no secrets, uploads the output directory. `publish` has `pull-requests: write`, never checks out PR code, installs the tool from a pinned ref, and is skipped for forks. Use `concurrency` per PR with `cancel-in-progress: true`.

The install line is `pip install git+https://github.com/OWNER/pr-evidence@v1`; `OWNER` is filled in when the repo is published.

- [ ] Tests with a fake `gh`: creates when no marker comment; updates when one exists; ignores a marker comment by another user; does nothing when the head moved.
- [ ] Implement. Commit. Running the workflow on a real PR needs the user to create the GitHub repo and approve the push: ask first.

### Task 6: Servers

**Files:** `serve.py`, `pipeline.py`, `tests/test_serve.py`

**Produces:** `serving(serve: Serve, side: Side, timeout: int = 60)`, a context manager raising `ServeError`; it yields `Stop(clean: bool)`, set on exit.

Each pass is `reset`, start, scenarios, stop. Before starting, refuse if the `ready` port already accepts connections. Ready means any HTTP response. Stop with SIGINT to the process group, wait 10s, then kill and set `clean=False`. On Windows, terminate the tree and set `clean=False`.

- [ ] Tests: a stdlib server becomes ready and the port is free after exit; an occupied port raises `ServeError`; a server that exits early raises with its stderr; a never-ready server raises after `timeout=2`; a SIGINT-ignoring server gives `clean is False` (skip on Windows).
- [ ] Implement, and mark scenarios `failed` on `ServeError`. Commit.

### Task 7: Changed lines and Python coverage

**Files:** `diff.py`, `coverage.py`, `workspace.py`, `pipeline.py`, `tests/test_diff.py`, `tests/test_coverage.py`

**Produces:**
- `FileChange(path: str, removed: set[int], added: set[int], binary: bool)`; `changes(repo: Path, base: str, head: str) -> list[FileChange]` from `git diff --no-renames`, listing mode-only and binary changes too
- `enable(side: Side, data_dir: Path) -> dict[str, str]`: env that starts coverage in every Python process of the side
- `collect(side, data_dir) -> dict[str, set[int]]`
- `statement_lines(source: str, lines: set[int]) -> set[int]`
- `uncovered(changes, base_src, head_src: Callable[[str], str], base_run, head_run: dict[str, set[int]]) -> tuple[dict[str, list[str]], list[str]]` returning (uncovered, unmeasured)

`enable` puts a `sitecustomize.py` calling `coverage.process_startup()` on `PYTHONPATH` and sets `COVERAGE_PROCESS_START` to the tool's own rc file (`parallel = true`, `sigterm = true`, `patch = _exit`, `source` = checkout root), so the repo's coverage settings are ignored. Coverage is collected only from scenario passes, never from `test`.

`statement_lines` maps each changed line to the first line of the innermost `ast.stmt` containing it; blank and comment-only lines map to nothing. Entries in `uncovered` are `"head:12"` or `"base:7"`. A file is unmeasured if it is not `.py`, is binary, does not parse, or any server pass for its side had `clean=False`.

- [ ] Tests:

```python
def test_multiline_statement_and_comments():
    src = "x = f(\n    1,\n    2)\n# note\n\ny = 2\n"
    assert statement_lines(src, {2, 4, 5, 6}) == {1, 6}

def test_removed_line_must_run_on_base():
    ch = [FileChange("a.py", removed={2}, added=set(), binary=False)]
    unc, _ = uncovered(ch, lambda p: "x = 1\ny = 2\n", lambda p: "x = 1\n", {}, {})
    assert unc == {"a.py": ["base:2"]}
```

Also end to end: a changed branch no scenario takes is listed; one a scenario takes is not; a line run only by `test` is listed; a server's handler line is recorded (skip on Windows); a scenario that ends with `os._exit` still records its lines; a side with no coverage data makes its changed files unmeasured, not uncovered.

- [ ] Implement. Commit.

### Task 8: Expected changes and risk label

**Files:** `label.py`, `pipeline.py`, `publish.py`, `cli.py`, `templates/evidence.yml`, `tests/test_label.py`

**Produces:**
- `parse_expected(body: str) -> list[str]`: the first line matching `expect-changes: [a, b]`, else `[]`
- `glob_match(path: str, pattern: str) -> bool` (`**` spans zero or more directories, `*` stays within one)
- `DEFAULT_PROTECTED: list[str]` = `.evidence.yml`, `evidence/**`, `.github/**`, `**/requirements*.txt`, `**/pyproject.toml`, `**/setup.py`, `**/setup.cfg`, `**/Pipfile*`, `**/*.lock`, `**/package.json`, `**/package-lock.json`, `**/migrations/**`
- `decide(r: Result, cfg: Config) -> tuple[str, list[str]]`
- `RULES_VERSION: int = 1`, raised on any change to the rules; `run_pipeline` stores it in `Result` and `publish` writes it in the comment
- `apply_label(label: str, repo: str, pr: int, gh: Gh) -> None`
- `only_adds_tests(base_src: str, head_src: str) -> bool`: every top-level node of base is in head with an identical `ast.dump`, and every new node is an import, a `test_*` function or a `Test*` class
- `only_adds_scenarios(base_cfg: Config, head_cfg: Config) -> bool`: every setting and every base scenario is unchanged
- CLI: `pr-evidence revoke --repo OWNER/NAME --pr N` removes all three labels

Repo `protected` entries add to the defaults. Docs files skip the coverage rule; protected wins over docs. The workflow gains a first job `revoke` (`pull-requests: write`, no checkout) that `run` needs, triggers on `opened, synchronize, reopened, edited`, and passes the PR body to `run` through an environment variable, never by interpolating it into a script.

`run_pipeline` also reads the base config. A scenario absent from it has status `new` when it runs on head, whatever base did, and counts as expected. `config_changed` is false when `only_adds_scenarios` holds and `evidence/` files were only added. Those additions, and test files that are new or pass `only_adds_tests`, are left out of the protected, uncovered and unmeasured rules. A new or changed `conftest.py` is always `high`. `publish` applies the same exceptions, reading file statuses and both configs through the API.

- [ ] Tests:

```python
def test_only_adds_tests():
    old = "def test_a():\n    assert f() == 1\n"
    assert only_adds_tests(old, old + "def test_b():\n    assert f()\n")
    assert not only_adds_tests(old, old.replace("== 1", "== 2"))
    assert not only_adds_tests(old, old + "pytestmark = skip\n")

def test_all_good_is_low():
    assert decide(good(), cfg()) == ("risk: low", [])

@pytest.mark.parametrize("status,expected", [("changed", ["a"]), ("new", [])])
def test_expected_change_is_medium(status, expected):
    r = replace(good(), expected=expected, scenarios=[ScenarioResult("a", status, "")])
    assert decide(r, cfg())[0] == "risk: medium"

@pytest.mark.parametrize("change", [
    {"scenarios": []},
    {"scenarios": [ScenarioResult("a", "unstable", "")]},
    {"scenarios": [ScenarioResult("a", "changed", "")]},   # unexpected
    {"expected": ["a"]},                                   # expected, unchanged
    {"expected": ["nope"]},                                # unknown name
    {"test_ok": None}, {"lint_ok": False},
    {"uncovered": {"a.py": ["base:2"]}},
    {"unmeasured": ["q.sql"]},
    {"config_changed": True},
    {"changed_files": ["pyproject.toml"]},
])
def test_each_rule_is_high(change):
    label, reasons = decide(replace(good(), **change), cfg())
    assert label == "risk: high" and len(reasons) == 1

def test_parse_expected():
    assert parse_expected("Fix.\nexpect-changes: [export, api]\n") == ["export", "api"]
    assert parse_expected("no line") == []
```

Also end to end: a PR that adds a feature, its test and its scenario is `risk: medium`; one that edits an existing assertion is `risk: high`.

Also: a docs-only change listed in `unmeasured` is `low`; `glob_match("pyproject.toml", "**/pyproject.toml")` is true; `publish` re-checks protected paths against `gh pr view --json files` and `expected` against the live PR body, and raises a forged label to `risk: high`.

- [ ] Implement. Commit.

### Task 9: Replay checkpoint

**Files:** `scripts/replay.py`, `tests/test_replay.py`

**Produces:** `replay.py --repo PATH --pairs FILE --out CSV`, where `FILE` has `base,head,expected` rows; writes `head,label,reasons`.

- [ ] Ask the user for a real Python repo with 20 merged PRs and permission to run its code locally.
- [ ] Test: two pairs from the `git_repo` fixture give two rows with the right labels.
- [ ] Implement, write scenarios for that repo, fill `expected` from each PR's description, and run it. Do not commit that repo's code or output here.
- [ ] Report the label counts and the most common reasons. **Stop and ask the user** before continuing if nearly all are `high`.

### Task 10: Shadow log

**Files:** `publish.py`, `cli.py`, `tests/test_shadow.py`

**Produces:** `shadow(repo: str, gh: Gh) -> dict[str, int]` with keys `low`, `medium`, `high`, `low_with_problem`; CLI `pr-evidence shadow --repo OWNER/NAME`

Counts merged PRs by their risk label, only those labelled by the current `RULES_VERSION`. A `low` PR counts as clean only 30 days after merge. A miss (reverted or bug-fixed within 30 days) is a `risk: low` PR also labeled `evidence: problem-found`, which `revoke` never removes. With zero misses among n `low` PRs, print the approximate 95% upper bound on the miss rate, `3/n`. Say that unreviewed PRs cannot be detected.

- [ ] Test with a fake `gh`: counts each label, ignores unmerged PRs, ignores older rule versions, leaves a PR merged 5 days ago out of the clean count, counts a miss, prints `3%` for 100 clean `low` PRs.
- [ ] Implement. Commit.

### Task 11: Samples, measurement, README

**Files:** `samples/cli/`, `samples/api/` (stdlib only, each with `.evidence.yml`), `scripts/measure.py`, `tests/test_samples.py`, `README.md`

- [ ] Tests: each sample with no change gives all `unchanged` and `risk: low`.
- [ ] Read the cosmic-ray docs for generating single mutants. `scripts/measure.py` applies each mutant as a commit, runs the pipeline and writes `results.csv` with `sample, mutant, outcome` (`changed`, `uncovered_only`, `missed`) and `label`. Count injected bugs labeled `risk: low`.
- [ ] Add at least five behavior-neutral commits per sample and count `changed` and `unstable`.
- [ ] README: setup, config reference, limits from the spec, and measured results including the number of bugs rated low. Publish only numbers from real runs.
- [ ] User's own part: time reviews with and without the report, and record a demo of the report. Describe a one-person timing as anecdotal.
- [ ] Commit.

## Version two, not in this plan

Web adapter and auto-merge. Each gets its own plan.
