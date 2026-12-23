import json

import yaml

from previdence.publish import publish
from previdence.report import MARKER, Result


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
    def __init__(self, comments=(), head="b" * 40):
        self.comments, self.head, self.writes = list(comments), head, []

    def __call__(self, args):
        if any(a.startswith(("body=", "labels[]=")) for a in args) or "DELETE" in args:
            self.writes.append(args)
            return ""
        path = next(a for a in args if a.startswith("repos/"))
        if path.endswith("/pulls/7"):
            return self.head + "\n"
        return "".join(json.dumps(c) + "\n" for c in self.comments)


def comment(id, user, body=MARKER + " old"):
    return {"id": id, "user": user, "body": body}


def test_creates_a_comment_when_there_is_none():
    gh = FakeGh()
    publish(result(), "o/r", 7, gh)
    [write] = gh.writes
    assert "repos/o/r/issues/7/comments" in write and "PATCH" not in write


def test_updates_its_own_comment():
    gh = FakeGh([comment(5, "github-actions[bot]")])
    publish(result(), "o/r", 7, gh)
    [write] = gh.writes
    assert "PATCH" in write and "repos/o/r/issues/comments/5" in write


def test_ignores_a_marker_comment_by_someone_else():
    gh = FakeGh([comment(5, "mallory")])
    publish(result(), "o/r", 7, gh)
    assert "PATCH" not in gh.writes[0]


def test_posts_nothing_when_the_head_moved():
    gh = FakeGh(head="c" * 40)
    publish(result(), "o/r", 7, gh)
    assert gh.writes == []


def test_long_reports_fit_in_a_comment():
    gh = FakeGh()
    publish(result(unmeasured=[f"file{i}.js" for i in range(5000)]), "o/r", 7, gh)
    body = next(a for a in gh.writes[0] if a.startswith("body="))
    assert len(body) <= 65_536 and "truncated" in body


def test_workflow_keeps_write_access_away_from_pr_code():
    text = open("templates/evidence.yml", encoding="utf-8").read()
    flow = yaml.safe_load(text)
    run, post = flow["jobs"]["run"], flow["jobs"]["publish"]
    assert "pull_request_target" not in text
    assert run["permissions"] == {"contents": "read"}
    assert post["permissions"]["pull-requests"] == "write"
    assert not any("checkout" in step.get("uses", "") for step in post["steps"])
    assert "head.repo.full_name == github.repository" in post["if"]
    assert not any("${{ github.event.pull_request.body" in step.get("run", "") for step in run["steps"])
