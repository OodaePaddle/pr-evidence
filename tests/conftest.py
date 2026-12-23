import subprocess

import pytest


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def git_repo(tmp_path):
    """Two commits. `head` is laid over `base`; a value of None deletes the file."""

    def make(base: dict, head: dict):
        repo = tmp_path / "repo"
        repo.mkdir()
        git(repo, "init", "-q")
        for key, value in (("user.name", "t"), ("user.email", "t@example.com"), ("core.autocrlf", "false")):
            git(repo, "config", key, value)
        shas = []
        for files in (base, head):
            for name, content in files.items():
                path = repo / name
                if content is None:
                    path.unlink()
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content.encode() if isinstance(content, str) else content)
            git(repo, "add", "-A")
            git(repo, "commit", "-qm", "c", "--allow-empty")
            shas.append(git(repo, "rev-parse", "HEAD"))
        return repo, *shas

    return make
