import json

import yaml

from previdence.publish import publish
from previdence.report import MARKER, Result, ScenarioResult


def result(**kw):
    base = {
        "base_sha": "a" * 40,
        "head_sha": "b" * 40,
        "scenarios": [],
        "test_ok": True,
        "lint_ok": True,
        "changed_files": [],
        "uncovered": {},
        "unmeasured": [],
        "config_changed": False,
        "expected": [],
        "label": "risk: high",
        "reasons": [],
    }
    return Result(**(base | kw))


class FakeGh:
    def __init__(
        self, comments=(), head="b" * 40, files=(), body="", config="scenarios:\n  - {name: a, run: x}\n"
    ):
        self.comments, self.head, self.writes = list(comments), head, []
        self.files, self.body, self.config = list(files), body, config

    def __call__(self, args):
        if any(a.startswith(("body=", "labels[]=")) for a in args) or "DELETE" in args:
            self.writes.append(args)
            return ""
        joined = " ".join(args)
        if "/contents/" in joined:
            return self.config
        if joined.endswith(".head.sha"):
            return self.head + "\n"
        if joined.endswith(".base.sha"):
            return "a" * 40
        if joined.endswith(".body"):
            return self.body
        rows = self.files if "/pulls/7/files" in joined else self.comments
        return "".join(json.dumps(r) + "\n" for r in rows)

    def comment_writes(self):
        return [w for w in self.writes if any(a.startswith("body=") for a in w)]


def comment(id, user, body=MARKER + " old"):
    return {"id": id, "user": user, "body": body}


def test_creates_a_comment_when_there_is_none():
    gh = FakeGh()
    publish(result(), "o/r", 7, gh)
    [write] = gh.comment_writes()
    assert "repos/o/r/issues/7/comments" in write and "PATCH" not in write


def test_updates_its_own_comment():
    gh = FakeGh([comment(5, "github-actions[bot]")])
    publish(result(), "o/r", 7, gh)
    [write] = gh.comment_writes()
    assert "PATCH" in write and "repos/o/r/issues/comments/5" in write


def test_ignores_a_marker_comment_by_someone_else():
    gh = FakeGh([comment(5, "mallory")])
    publish(result(), "o/r", 7, gh)
    assert "PATCH" not in gh.comment_writes()[0]


def test_posts_nothing_when_the_head_moved():
    gh = FakeGh(head="c" * 40)
    publish(result(), "o/r", 7, gh)
    assert gh.writes == []


def test_long_reports_fit_in_a_comment():
    gh = FakeGh()
    publish(result(unmeasured=[f"file{i}.js" for i in range(5000)]), "o/r", 7, gh)
    body = next(a for a in gh.comment_writes()[0] if a.startswith("body="))
    assert len(body) <= 65_536 and "truncated" in body


def test_workflow_keeps_write_access_away_from_pr_code():
    text = open("templates/evidence.yml", encoding="utf-8").read()
    flow = yaml.safe_load(text)
    run, post = flow["jobs"]["run"], flow["jobs"]["publish"]
    assert "pull_request_target" not in text
    assert run["permissions"] == {"contents": "read"}
    assert post["permissions"]["pull-requests"] == "write"
    assert post["permissions"]["contents"] == "read"  # publish reads both configs through the API
    assert not any("checkout" in step.get("uses", "") for step in post["steps"])
    assert "head.repo.full_name == github.repository" in post["if"]
    assert not any("${{ github.event.pull_request.body" in step.get("run", "") for step in run["steps"])


def forged(**kw):
    return result(label="risk: low", scenarios=[ScenarioResult("a", "unchanged", "")], **kw)


def label_of(gh):
    return next(a for w in gh.writes for a in w if a.startswith("labels[]="))


def test_a_clean_result_is_labelled_low():
    gh = FakeGh(files=[{"filename": "app.py", "status": "modified"}])
    publish(forged(), "o/r", 7, gh)
    assert label_of(gh) == "labels[]=risk: low"


def test_a_forged_label_is_raised_for_a_protected_path():
    gh = FakeGh(files=[{"filename": "poetry.lock", "status": "modified"}])
    publish(forged(), "o/r", 7, gh)
    assert label_of(gh) == "labels[]=risk: high"


def test_expected_comes_from_the_live_pr_body():
    gh = FakeGh(files=[{"filename": "app.py", "status": "modified"}], body="no line here")
    publish(
        result(label="risk: medium", expected=["a"], scenarios=[ScenarioResult("a", "changed", "")]),
        "o/r",
        7,
        gh,
    )
    assert label_of(gh) == "labels[]=risk: high"
