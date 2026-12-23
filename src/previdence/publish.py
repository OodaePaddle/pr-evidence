import json
import subprocess
from collections.abc import Callable
from dataclasses import replace
from urllib.parse import quote

from .config import load_config
from .label import HIGH, RULES_VERSION, apply_label, assess_files, decide, parse_expected
from .report import MARKER, Result, render_markdown

Gh = Callable[[list[str]], str]
BOT = "github-actions[bot]"
LIMIT = 65_000  # GitHub rejects comments over 65,536 characters


def run_gh(args: list[str]) -> str:
    done = subprocess.run(["gh", *args], check=False, capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise RuntimeError(f"gh {' '.join(args[:3])}: {done.stderr.strip()}")
    return done.stdout


def _own_comment(repo: str, pr: int, gh: Gh) -> int | None:
    lines = gh(
        [
            "api",
            "--paginate",
            f"repos/{repo}/issues/{pr}/comments",
            "--jq",
            ".[] | {id, user: .user.login, body}",
        ]
    )
    for line in lines.splitlines():
        c = json.loads(line)
        if c["user"] == BOT and c["body"].startswith(MARKER):
            return int(c["id"])
    return None


def recheck(result: Result, repo: str, pr: int, gh: Gh) -> Result:
    """Recompute the label. result.json came from a job that ran PR code, so nothing it says is taken
    for files, configs, the expected list or the label."""
    pull = f"repos/{repo}/pulls/{pr}"
    base = gh(["api", pull, "--jq", ".base.sha"]).strip()
    body = gh(["api", pull, "--jq", ".body"])
    listing = gh(
        ["api", "--paginate", f"{pull}/files", "--jq", ".[] | {filename, status, previous_filename}"]
    )
    files = {}
    for line in listing.splitlines():
        f = json.loads(line)
        if f["status"] == "renamed":
            files[f["previous_filename"]] = "removed"
        files[f["filename"]] = {"added": "added", "renamed": "added", "removed": "removed"}.get(
            f["status"], "modified"
        )

    def source(path: str, ref: str) -> str:
        url = f"repos/{repo}/contents/{quote(path)}?ref={ref}"
        return gh(["api", url, "-H", "Accept: application/vnd.github.raw+json"])

    cfg = load_config(source(".evidence.yml", result.head_sha))
    try:
        base_cfg = load_config(source(".evidence.yml", base))
    except RuntimeError:
        base_cfg = None
    exempt, edited, config_changed = assess_files(
        files, base_cfg, cfg, lambda p: source(p, base), lambda p: source(p, result.head_sha)
    )
    checked = replace(
        result,
        changed_files=list(files),
        exempt=exempt,
        edited_tests=edited,
        config_changed=config_changed,
        expected=parse_expected(body),
        rules_version=RULES_VERSION,
    )
    checked.label, checked.reasons = decide(checked, cfg)
    # GitHub lists at most 3000 files, so beyond that some were never looked at.
    if len(files) >= 3000:
        checked.label, checked.reasons = HIGH, checked.reasons + ["too many files to check"]
    return checked


def publish(result: Result, repo: str, pr: int, gh: Gh) -> None:
    head = gh(["api", f"repos/{repo}/pulls/{pr}", "--jq", ".head.sha"]).strip()
    if head != result.head_sha:
        return  # a newer push owns the comment now
    result = recheck(result, repo, pr, gh)
    body = render_markdown(result)
    if len(body) > LIMIT:
        body = body[:LIMIT] + "\n\n(truncated; see the HTML report on the workflow run)\n"
    existing = _own_comment(repo, pr, gh)
    # -f, not -F: a value starting with @ must never be read as a file.
    if existing is None:
        gh(["api", f"repos/{repo}/issues/{pr}/comments", "-f", f"body={body}"])
    else:
        gh(["api", "-X", "PATCH", f"repos/{repo}/issues/comments/{existing}", "-f", f"body={body}"])
    apply_label(result.label, repo, pr, gh)
