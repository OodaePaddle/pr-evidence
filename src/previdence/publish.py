import json
import subprocess
from collections.abc import Callable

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


def publish(result: Result, repo: str, pr: int, gh: Gh) -> None:
    head = gh(["api", f"repos/{repo}/pulls/{pr}", "--jq", ".head.sha"]).strip()
    if head != result.head_sha:
        return  # a newer push owns the comment now
    body = render_markdown(result)
    if len(body) > LIMIT:
        body = body[:LIMIT] + "\n\n(truncated; see the HTML report on the workflow run)\n"
    existing = _own_comment(repo, pr, gh)
    # -f, not -F: a value starting with @ must never be read as a file.
    if existing is None:
        gh(["api", f"repos/{repo}/issues/{pr}/comments", "-f", f"body={body}"])
    else:
        gh(["api", "-X", "PATCH", f"repos/{repo}/issues/comments/{existing}", "-f", f"body={body}"])
