import os
import shutil
import subprocess
import sys
import venv
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Side:
    root: Path
    venv: Path
    env: dict[str, str]


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if done.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout


def make_side(repo: Path, sha: str, work: Path, name: str, overlay_sha: str | None = None) -> Side:
    work = Path(work).resolve()
    root, env_dir = work / name / "src", work / name / "venv"
    git(repo, "worktree", "add", "--detach", "--force", str(root), sha)
    if overlay_sha:
        _overlay(root, overlay_sha)

    venv.create(env_dir, with_pip=True)
    bin_dir = env_dir / ("Scripts" if sys.platform == "win32" else "bin")
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("PYTHONPATH", "PYTHONHOME", "PATH")}
    env |= {
        "PATH": str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
        "VIRTUAL_ENV": str(env_dir),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    python = bin_dir / ("python.exe" if sys.platform == "win32" else "python")
    subprocess.run(
        [python, "-m", "pip", "install", "-q", "coverage>=7.10"], check=True, env=env, capture_output=True
    )
    return Side(root, env_dir, env)


def _overlay(root: Path, sha: str) -> None:
    """Scenarios and their scripts always come from one commit, so both sides run the same checks."""
    for path in (".evidence.yml", "evidence"):
        target = root / path
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
        if git(root, "ls-tree", "--name-only", sha, "--", path).strip():
            git(root, "checkout", sha, "--", path)


def remove_side(repo: Path, side: Side) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "remove", "--force", str(side.root)],
        check=False,
        capture_output=True,
    )
