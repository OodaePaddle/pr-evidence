import os
import time

import pytest

from previdence.compare import classify
from previdence.config import Scenario
from previdence.runner import run_scenario
from previdence.workspace import Side


def side(root):
    root.mkdir(exist_ok=True)
    return Side(root, root / "venv", dict(os.environ))


def script(s, body):
    (s.root / "s.py").write_text(body)
    return "python s.py"


def test_captures_output_exit_code_and_files(tmp_path):
    s = side(tmp_path / "r")
    run = script(s, "import sys\nprint('hi')\nopen('o.txt','w').write('data')\nsys.exit(3)\n")
    c = run_scenario(Scenario("a", run, ["o.txt"]), s)
    assert (c.exit_code, c.stdout.strip(), c.files, c.error) == (3, b"hi", {"o.txt": b"data"}, None)


def test_missing_output_is_an_error(tmp_path):
    s = side(tmp_path / "r")
    assert "o.txt" in run_scenario(Scenario("a", script(s, ""), ["o.txt"]), s).error


def test_stale_output_is_removed_first(tmp_path):
    s = side(tmp_path / "r")
    (s.root / "o.txt").write_text("stale")
    assert run_scenario(Scenario("a", script(s, ""), ["o.txt"]), s).error


@pytest.mark.parametrize("name", ["../x", "."])
def test_output_outside_the_checkout_is_refused(tmp_path, name):
    s = side(tmp_path / "r")
    (tmp_path / "x").write_text("keep")
    assert run_scenario(Scenario("a", script(s, ""), [name]), s).error
    assert (tmp_path / "x").read_text() == "keep"


def test_timeout_kills_the_process_tree(tmp_path):
    s = side(tmp_path / "r")
    child = "import time; time.sleep(3); open('late.txt','w').write('x')"
    run = script(s, f"import subprocess, sys\nsubprocess.run([sys.executable, '-c', {child!r}])\n")
    assert "timed out" in run_scenario(Scenario("a", run), s, timeout=1).error
    time.sleep(4)
    assert not (s.root / "late.txt").exists()


def test_traceback_from_two_roots_is_unchanged(tmp_path):
    captures, roots = [], []
    for name in ("base", "head"):
        s = side(tmp_path / name)
        captures.append(run_scenario(Scenario("a", script(s, "raise ValueError('x')\n")), s))
        roots.append(str(s.root))
    status, diff = classify(captures[0], captures[0], captures[1], [], (roots[0], roots[0], roots[1]))
    assert status == "unchanged", diff
