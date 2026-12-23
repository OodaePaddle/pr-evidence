import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
from replay import main  # noqa: E402

CONFIG = "test: python -c pass\nlint: python -c pass\nscenarios:\n  - {name: a, run: python app.py}\n"


def rows(out):
    with open(out, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def replay(tmp_path, repo, pairs, *extra):
    (tmp_path / "pairs.csv").write_text("".join(f"{b},{h},{e}\n" for b, h, e in pairs))
    out = tmp_path / "out.csv"
    assert main(["--repo", str(repo), "--pairs", str(tmp_path / "pairs.csv"), "--out", str(out), *extra]) == 0
    return rows(out)


def test_two_pairs_give_two_labelled_rows(git_repo, tmp_path):
    repo, base, head = git_repo({".evidence.yml": CONFIG, "app.py": "print(1)\n"}, {"app.py": "print(2)\n"})
    got = replay(tmp_path, repo, [(base, head, ""), (base, base, "")])
    assert [r["label"] for r in got] == ["risk: high", "risk: low"]
    assert got[0]["head"] == head and "changed" in got[0]["reasons"]
    assert (tmp_path / "out" / f"0-{head[:12]}" / "result.json").exists()


def test_overlay_adds_a_config_the_repo_does_not_have(git_repo, tmp_path):
    repo, base, head = git_repo({"app.py": "print(1)\n"}, {"app.py": "print(2)\n"})
    overlay = tmp_path / "overlay"
    (overlay / "evidence").mkdir(parents=True)
    (overlay / ".evidence.yml").write_text(CONFIG.replace("app.py", "evidence/s.py"))
    (overlay / "evidence" / "s.py").write_text("import runpy; runpy.run_path('app.py')\n")
    [row] = replay(tmp_path, repo, [(base, head, "a")], "--overlay", str(overlay))
    assert (row["head"], row["label"]) == (head, "risk: medium"), row["reasons"]


def test_a_pair_that_cannot_run_is_reported_and_does_not_stop_the_rest(git_repo, tmp_path):
    repo, base, head = git_repo({".evidence.yml": CONFIG, "app.py": "print(1)\n"}, {"app.py": "print(1) \n"})
    got = replay(tmp_path, repo, [("0" * 40, head, ""), (base, head, "")])
    assert got[0]["label"] == "error" and got[0]["reasons"]
    assert got[1]["label"].startswith("risk:")
