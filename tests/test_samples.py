import shutil
import sys
from pathlib import Path

import pytest
from conftest import git

from previdence.pipeline import run_pipeline

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import measure  # noqa: E402


@pytest.mark.parametrize("name", ["cli", "api"])
def test_a_sample_with_no_change_is_low(name, tmp_path):
    repo = measure.sample_repo(ROOT / "samples" / name, tmp_path / "repo")
    head = git(repo, "rev-parse", "HEAD")
    r = run_pipeline(repo, head, head, tmp_path / "out", [])
    assert {s.status for s in r.scenarios} == {"unchanged"}, [s.diff for s in r.scenarios]
    assert (r.label, r.reasons) == ("risk: low", [])


def test_mutants_are_generated_compile_and_differ():
    source = "def f(a):\n    return a + 1 if a > 2 else 0\n"
    found = measure.mutants(source)
    assert found and all(code != source and compile(code, "m", "exec") for _, code in found)
    assert len({code for _, code in found}) == len(found)


def test_choosing_is_seeded():
    items = list(range(50))
    assert measure.choose(items, 5) == measure.choose(items, 5) and len(measure.choose(items, 5)) == 5
    assert measure.choose(items, 500) == items


def test_each_neutral_edit_applies_to_its_sample():
    for name, edits in measure.NEUTRAL.items():
        assert len(edits) >= 5
        for old, new in edits:
            source = (ROOT / "samples" / name / measure.SOURCE[name]).read_text(encoding="utf-8")
            assert source.count(old) == 1, (name, old)
            compile(source.replace(old, new), name, "exec")


def test_outcome_of_a_result(tmp_path):
    shutil.copytree(ROOT / "samples" / "cli", tmp_path / "s")
    repo = measure.sample_repo(tmp_path / "s", tmp_path / "repo")
    source = (repo / "invoice.py").read_text(encoding="utf-8")
    row = measure.run_change(repo, "invoice.py", source.replace("total *= 0.9\n", "total *= 0.8\n"), tmp_path)
    assert (row["outcome"], row["label"]) == ("changed", "risk: high")


def test_the_output_folder_is_created(tmp_path, monkeypatch):
    row = {"outcome": "missed", "label": "risk: low", "tests_passed": True}
    monkeypatch.setattr(measure, "run_change", lambda *args: row)
    out = tmp_path / "new" / "results.csv"
    assert measure.main(["--only", "cli", "--count", "1", "--out", str(out)]) == 0
    assert out.read_text().count("risk: low") == 1 + len(measure.NEUTRAL["cli"])
