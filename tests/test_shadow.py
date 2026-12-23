import json
from datetime import UTC, datetime, timedelta

from previdence.cli import main
from previdence.label import RULES_VERSION
from previdence.publish import describe, shadow
from previdence.report import MARKER

NOW = datetime(2026, 12, 1, tzinfo=UTC)


def pr(
    number, label, age=60, merged=True, version=RULES_VERSION, problem=False, author="github-actions[bot]"
):
    labels = [{"name": label}] + ([{"name": "evidence: problem-found"}] if problem else [])
    body = f"{MARKER}\n## PR Evidence\nRisk rules version {version}. `low` means ..."
    return (
        {
            "number": number,
            "labels": labels,
            "mergedAt": (NOW - timedelta(days=age)).isoformat() if merged else None,
        },
        {"id": number, "user": author, "body": body},
    )


def gh_for(*prs):
    def gh(args):
        if args[:2] == ["pr", "list"]:
            return json.dumps([p for p, _ in prs])
        path = next(a for a in args if a.startswith("repos/"))
        number = int(path.split("/")[4])
        return "".join(json.dumps(c) + "\n" for p, c in prs if p["number"] == number)

    return gh


def test_counts_each_label_and_skips_what_does_not_count():
    got = shadow(
        "o/r",
        gh_for(
            pr(1, "risk: low"),
            pr(2, "risk: medium"),
            pr(3, "risk: high"),
            pr(4, "bug"),
            pr(5, "risk: low", merged=False),
            pr(6, "risk: low", version=RULES_VERSION - 1),
            pr(7, "risk: low", age=5),
            pr(8, "risk: low", problem=True),
            pr(9, "risk: low", author="mallory"),
        ),
        now=NOW,
    )
    assert got == {"low": 3, "medium": 1, "high": 1, "low_with_problem": 1, "low_clean": 1}


def test_bound_is_printed_only_without_misses():
    clean = {"low": 100, "medium": 0, "high": 0, "low_with_problem": 0, "low_clean": 100}
    assert "3%" in describe(clean) and "cannot be detected" in describe(clean)
    assert "%" not in describe(clean | {"low_with_problem": 1})
    assert "%" not in describe(clean | {"low_clean": 0})


def test_cli(monkeypatch, capsys):
    monkeypatch.setattr("previdence.cli.run_gh", gh_for(pr(1, "risk: high", age=400)))
    assert main(["shadow", "--repo", "o/r"]) == 0
    assert "high: 1" in capsys.readouterr().out
