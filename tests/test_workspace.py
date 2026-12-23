from previdence.config import Scenario
from previdence.runner import run_scenario, sh
from previdence.workspace import make_side

PYPROJECT = """[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"
[project]
name = "app"
version = "0"
[tool.setuptools]
packages = ["app"]
"""


def package(word):
    return {"pyproject.toml": PYPROJECT, "app/__init__.py": "", "app/__main__.py": f"print('{word}')\n"}


def test_each_side_runs_its_own_code(git_repo, tmp_path):
    repo, base, head = git_repo(package("old"), package("new"))
    a = make_side(repo, base, tmp_path / "w", "base")
    b = make_side(repo, head, tmp_path / "w", "head")
    for side in (a, b):
        r = sh("pip install -e .", side)
        assert r.returncode == 0, r.stderr
    s = Scenario("p", "python -m app", [])
    assert run_scenario(s, a).stdout.strip() == b"old"
    assert run_scenario(s, b).stdout.strip() == b"new"


def test_overlay_takes_config_and_evidence_from_the_other_commit(git_repo, tmp_path):
    repo, base, head = git_repo(
        {".evidence.yml": "a", "evidence/old.sh": "x", "code.py": "1"},
        {".evidence.yml": "b", "evidence/old.sh": None, "evidence/new.sh": "y", "code.py": "2"},
    )
    side = make_side(repo, base, tmp_path / "w", "base", overlay_sha=head)
    assert (side.root / ".evidence.yml").read_text() == "b"
    assert sorted(p.name for p in (side.root / "evidence").iterdir()) == ["new.sh"]
    assert (side.root / "code.py").read_text() == "1"
