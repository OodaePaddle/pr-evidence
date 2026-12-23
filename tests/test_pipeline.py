import json
import socket

import pytest
from conftest import git

from previdence.cli import main
from previdence.config import ConfigError
from previdence.pipeline import run_pipeline
from previdence.report import Result


def config(log, extra=""):
    return f"""reset: python evidence/log.py reset
test: python evidence/log.py test
{extra}scenarios:
  - {{name: stable, run: python stable.py}}
  - {{name: change, run: python app.py}}
  - {{name: noisy, run: python noisy.py}}
"""


def repo_files(log, extra=""):
    return {
        ".evidence.yml": config(log, extra),
        "evidence/log.py": f"import sys\nopen({str(log)!r}, 'a').write(sys.argv[1] + '\\n')\n",
        "stable.py": "print('same')\n",
        "app.py": "print('old')\n",
        "noisy.py": "import random\nprint(random.random())\n",
    }


def statuses(result):
    return {s.name: s.status for s in result.scenarios}


def test_compares_and_orders_the_passes(git_repo, tmp_path):
    log = tmp_path / "log.txt"
    repo, base, head = git_repo(repo_files(log), {"app.py": "print('new')\n"})
    r = run_pipeline(repo, base, head, tmp_path / "out", [])
    assert statuses(r) == {"stable": "unchanged", "change": "changed", "noisy": "unstable"}
    assert log.read_text().split() == ["reset", "reset", "reset", "reset", "test"]
    assert (r.test_ok, r.lint_ok, r.config_changed, r.label) == (True, None, False, "risk: high")
    assert r.changed_files == ["app.py"] and r.head_sha == head
    assert Result.from_json(r.to_json()) == r
    assert (tmp_path / "out" / "report.html").exists() and (tmp_path / "out" / "summary.md").exists()


def test_failing_lint_and_edited_config(git_repo, tmp_path):
    log = tmp_path / "log.txt"
    repo, base, head = git_repo(repo_files(log), {".evidence.yml": config(log, "lint: exit 1\n")})
    r = run_pipeline(repo, base, head, tmp_path / "out", ["change"])
    assert (r.lint_ok, r.config_changed, r.expected) == (False, True, ["change"])


@pytest.mark.parametrize("step", ["setup: exit 1\n", "reset: exit 1\n"])
def test_failed_setup_or_reset_fails_every_scenario(git_repo, tmp_path, step):
    files = {".evidence.yml": step + "scenarios:\n  - {name: a, run: echo hi}\n"}
    repo, base, head = git_repo(files, {"x": "1"})
    r = run_pipeline(repo, base, head, tmp_path / "out", [])
    assert statuses(r) == {"a": "failed"}
    assert "exit 1" in r.scenarios[0].diff


def test_leaves_no_worktrees_behind(git_repo, tmp_path):
    repo, base, head = git_repo({".evidence.yml": "scenarios: []\n"}, {"x": "1"})
    run_pipeline(repo, base, head, tmp_path / "out", [])
    assert len(list((repo / ".git" / "worktrees").glob("*"))) == 0


def test_missing_config_is_reported(git_repo, tmp_path):
    repo, base, head = git_repo({"a": "1"}, {"a": "2"})
    with pytest.raises(ConfigError, match=".evidence.yml"):
        run_pipeline(repo, base, head, tmp_path / "out", [])


def test_cli_writes_result(git_repo, tmp_path):
    files = {".evidence.yml": "scenarios:\n  - {name: a, run: echo hi}\n"}
    repo, base, head = git_repo(files, {"x": "1"})
    code = main(
        [
            "run",
            "--repo",
            str(repo),
            "--base",
            base,
            "--head",
            head,
            "--out",
            str(tmp_path / "out"),
            "--expect",
            "a, b",
        ]
    )
    data = json.loads((tmp_path / "out" / "result.json").read_text())
    assert code == 0 and data["expected"] == ["a", "b"]


def test_serves_each_pass_and_fails_scenarios_when_it_cannot(git_repo, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    get = f"import urllib.request\nprint(urllib.request.urlopen('http://127.0.0.1:{port}/v.txt').read())\n"

    def files(command):
        return {
            ".evidence.yml": f"serve: {{command: '{command}', ready: 'http://127.0.0.1:{port}'}}\n"
            "scenarios:\n  - {name: a, run: python evidence/get.py}\n",
            "evidence/get.py": get,
            "v.txt": "old",
        }

    command = f"python -m http.server {port} --bind 127.0.0.1"
    repo, base, head = git_repo(files(command), {"v.txt": "new"})
    assert statuses(run_pipeline(repo, base, head, tmp_path / "out", [])) == {"a": "changed"}
    broken = run_pipeline(repo, base, base, tmp_path / "out2", [])
    assert statuses(broken) == {"a": "unchanged"}
    git(repo, "commit", "-qam", "noop", "--allow-empty")
    (repo / ".evidence.yml").write_text(files("exit 3")[".evidence.yml"])
    git(repo, "commit", "-qam", "broken server")
    r = run_pipeline(repo, base, "HEAD", tmp_path / "out3", [])
    assert statuses(r) == {"a": "failed"} and "server" in r.scenarios[0].diff


FEATURE = """def add(a, b):
    return a + b
print(add(1, 2))
"""
BASE = {
    ".evidence.yml": "test: python -c pass\nlint: python -c pass\n"
    "scenarios:\n  - {name: add, run: python app.py}\n",
    "app.py": FEATURE,
    "tests/test_app.py": "def test_add():\n    assert 1 + 2 == 3\n",
}


def test_feature_with_test_and_scenario_is_medium(git_repo, tmp_path):
    repo, base, head = git_repo(
        BASE,
        {
            ".evidence.yml": BASE[".evidence.yml"] + "  - {name: mul, run: python mul.py}\n",
            "mul.py": "print(2 * 3)\n",
            "tests/test_app.py": BASE["tests/test_app.py"] + "def test_mul():\n    assert 2 * 3 == 6\n",
        },
    )
    r = run_pipeline(repo, base, head, tmp_path / "out", [])
    assert (r.label, statuses(r)["mul"]) == ("risk: medium", "new"), r.reasons
    assert r.config_changed is False


def test_editing_an_assertion_is_high(git_repo, tmp_path):
    repo, base, head = git_repo(BASE, {"tests/test_app.py": "def test_add():\n    assert True\n"})
    r = run_pipeline(repo, base, head, tmp_path / "out", [])
    assert r.label == "risk: high" and r.edited_tests == ["tests/test_app.py"], r.reasons


def test_compares_with_the_merge_base(git_repo, tmp_path):
    repo, base, head = git_repo(BASE, {"notes.md": "n\n"})
    git(repo, "checkout", "-q", "-b", "other", base)
    (repo / "app.py").write_text(FEATURE.replace("a + b", "a * b"))
    git(repo, "commit", "-qam", "main moved on")
    r = run_pipeline(repo, "other", head, tmp_path / "out", [])
    assert r.changed_files == ["notes.md"] and statuses(r) == {"add": "unchanged"}
