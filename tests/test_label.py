from dataclasses import replace

import pytest

from previdence.config import load_config
from previdence.label import (
    apply_label,
    decide,
    glob_match,
    only_adds_scenarios,
    only_adds_tests,
    parse_expected,
)
from previdence.report import Result, ScenarioResult


def good():
    return Result(
        base_sha="a" * 40,
        head_sha="b" * 40,
        scenarios=[ScenarioResult("a", "unchanged", "")],
        test_ok=True,
        lint_ok=True,
        changed_files=["app.py"],
        uncovered={},
        unmeasured=[],
        config_changed=False,
        expected=[],
        label="risk: high",
        reasons=[],
    )


def cfg(text=""):
    return load_config(text)


def test_only_adds_tests():
    old = "def test_a():\n    assert f() == 1\n"
    assert only_adds_tests(old, old + "def test_b():\n    assert f()\n")
    assert only_adds_tests(old, "import os\n" + old + "class TestB:\n    pass\n")
    assert not only_adds_tests(old, old.replace("== 1", "== 2"))
    assert not only_adds_tests(old, old + "pytestmark = skip\n")
    assert not only_adds_tests(old, old + "def test_a():\n    pass\n")
    assert not only_adds_tests("from app import f\n" + old, "from app import f\nfrom fake import f\n" + old)
    assert not only_adds_tests(old, old + "from x import *\n")
    assert not only_adds_tests(old, "def (")


def test_only_adds_scenarios():
    one = cfg("scenarios:\n  - {name: a, run: x}\n")
    two = cfg("scenarios:\n  - {name: a, run: x}\n  - {name: b, run: y}\n")
    assert only_adds_scenarios(one, two)
    assert not only_adds_scenarios(two, one)
    assert not only_adds_scenarios(one, cfg("lint: l\nscenarios:\n  - {name: a, run: x}\n"))


def test_all_good_is_low():
    assert decide(good(), cfg()) == ("risk: low", [])


@pytest.mark.parametrize("status,expected", [("changed", ["a"]), ("new", [])])
def test_expected_change_is_medium(status, expected):
    r = replace(good(), expected=expected, scenarios=[ScenarioResult("a", status, "")])
    assert decide(r, cfg())[0] == "risk: medium"


@pytest.mark.parametrize(
    "change",
    [
        {"scenarios": []},
        {"scenarios": [ScenarioResult("a", "unstable", "")]},
        {"scenarios": [ScenarioResult("a", "failed", "")]},
        {"scenarios": [ScenarioResult("a", "changed", "")]},
        {"scenarios": [ScenarioResult("a", "new", "")], "broken_on_base": ["a"]},
        {"expected": ["a"]},
        {"expected": ["nope"]},
        {"test_ok": None},
        {"lint_ok": False},
        {"uncovered": {"a.py": ["base:2"]}},
        {"unmeasured": ["q.sql"]},
        {"config_changed": True},
        {"edited_tests": ["tests/test_a.py"]},
        {"changed_files": ["pyproject.toml"]},
        {"changed_files": [".github/workflows/x.yml"]},
    ],
)
def test_each_rule_is_high(change):
    label, reasons = decide(replace(good(), **change), cfg())
    assert label == "risk: high" and len(reasons) == 1, reasons


def test_docs_skip_coverage_but_protected_wins():
    c = cfg("docs: ['**/*.md']\nprotected: ['SECURITY.md']\n")
    r = replace(good(), unmeasured=["README.md"], changed_files=["README.md"])
    assert decide(r, c) == ("risk: low", [])
    r = replace(good(), unmeasured=["SECURITY.md"], changed_files=["SECURITY.md"])
    assert decide(r, c)[0] == "risk: high"


def test_exempt_files_skip_the_file_rules():
    r = replace(
        good(),
        exempt=["evidence/new.py"],
        changed_files=["evidence/new.py"],
        uncovered={"evidence/new.py": ["head:1"]},
    )
    assert decide(r, cfg()) == ("risk: low", [])


def test_glob_match():
    assert glob_match("pyproject.toml", "**/pyproject.toml")
    assert glob_match("a/b/migrations/c/d.py", "**/migrations/**")
    assert glob_match("evidence/x/y", "evidence/**")
    assert not glob_match("a/b.md", "*.md")


def test_parse_expected():
    assert parse_expected("Fix.\nexpect-changes: [export, api]\n") == ["export", "api"]
    assert parse_expected("x\r\nexpect-changes: [a]\r\n") == ["a"]
    assert parse_expected("no line") == []


def test_apply_label_replaces_the_other_risk_labels():
    calls = []

    def gh(args):
        calls.append(" ".join(args))
        if "DELETE" in args:
            raise RuntimeError("gh: Label does not exist (HTTP 404)")
        return ""

    apply_label("risk: low", "o/r", 7, gh)
    assert sum("DELETE" in c for c in calls) == 2
    assert calls[-1].endswith("labels[]=risk: low")
