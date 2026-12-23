import socket
import sys

import pytest

from previdence.coverage import statement_lines, uncovered
from previdence.diff import FileChange
from previdence.pipeline import run_pipeline


def test_multiline_statement_and_comments():
    src = "x = f(\n    1,\n    2)\n# note\n\ny = 2\n"
    assert statement_lines(src, {2, 4, 5, 6}) == {1, 6}


def test_except_decorator_docstring_and_global():
    src = 'try:\n    a()\nexcept E:\n    pass\n@dec(\n    1)\ndef f():\n    """Doc."""\n    global x\n'
    assert statement_lines(src, {3}) == {3}
    assert statement_lines(src, {6}) == {5}
    assert statement_lines(src, {8, 9}) == set()


def test_removed_line_must_run_on_base():
    ch = [FileChange("a.py", removed={2}, added=set(), binary=False)]
    unc, _ = uncovered(ch, lambda p: "x = 1\ny = 2\n", lambda p: "x = 1\n", {}, {})
    assert unc == {"a.py": ["base:2"]}


def test_unmeasurable_files():
    ch = [
        FileChange("a.js", set(), {1}, False),
        FileChange("bad.py", set(), {1}, False),
        FileChange("b.py", set(), {1}, True),
        FileChange("nodata.py", set(), {1}, False),
    ]
    unc, unm = uncovered(ch, lambda p: "", lambda p: "def (" if p == "bad.py" else "x = 1\n", {}, None)
    assert (unc, unm) == ({}, ["a.js", "bad.py", "b.py", "nodata.py"])


APP = """import sys
def pick(n):
    if n > 0:
        return "{pos}"
    return "{neg}"
print(pick(int(sys.argv[1])))
"""
CONFIG = "test: python evidence/all.py\nscenarios:\n  - {name: a, run: python app.py 1}\n"
ALL = "import sys\nsys.argv = ['', '-1']\nsys.path.insert(0, '.')\nimport app\n"


def run(git_repo, tmp_path, base, head):
    repo, a, b = git_repo(base, head)
    return run_pipeline(repo, a, b, tmp_path / "out", [])


def test_only_the_branch_a_scenario_takes_counts(git_repo, tmp_path):
    files = {".evidence.yml": CONFIG, "evidence/all.py": ALL, "app.py": APP.format(pos="a", neg="b")}
    r = run(git_repo, tmp_path, files, {"app.py": APP.format(pos="A", neg="B")})
    # line 5 runs under `test`, which does not count
    assert r.uncovered == {"app.py": ["base:5", "head:5"]} and r.unmeasured == []


def test_os_exit_still_records_lines(git_repo, tmp_path):
    def app(word):
        return f"import os\nprint('{word}', flush=True)\nos._exit(0)\n"

    files = {".evidence.yml": "scenarios:\n  - {name: a, run: python app.py}\n", "app.py": app("a")}
    r = run(git_repo, tmp_path, files, {"app.py": app("b")})
    assert (r.scenarios[0].status, r.uncovered, r.unmeasured) == ("changed", {}, [])


def test_no_python_ran_is_unmeasured_not_uncovered(git_repo, tmp_path):
    files = {".evidence.yml": "scenarios:\n  - {name: a, run: echo hi}\n", "app.py": "x = 1\n"}
    r = run(git_repo, tmp_path, files, {"app.py": "x = 2\n"})
    assert (r.uncovered, r.unmeasured) == ({}, ["app.py"])


@pytest.mark.skipif(sys.platform == "win32", reason="server coverage is unavailable on Windows")
def test_server_handler_lines_are_recorded(git_repo, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    def server(word):
        return (
            "from http.server import BaseHTTPRequestHandler, HTTPServer\n"
            "class H(BaseHTTPRequestHandler):\n"
            "    def do_GET(self):\n"
            "        self.send_response(200)\n"
            "        self.end_headers()\n"
            f"        self.wfile.write(b'{word}')\n"
            f"HTTPServer(('127.0.0.1', {port}), H).serve_forever()\n"
        )

    get = f"import urllib.request\nprint(urllib.request.urlopen('http://127.0.0.1:{port}').read())\n"
    files = {
        ".evidence.yml": f"serve: {{command: python app.py, ready: 'http://127.0.0.1:{port}'}}\n"
        "scenarios:\n  - {name: a, run: python evidence/get.py}\n",
        "evidence/get.py": get,
        "app.py": server("a"),
    }
    r = run(git_repo, tmp_path, files, {"app.py": server("b")})
    assert (r.scenarios[0].status, r.uncovered, r.unmeasured) == ("changed", {}, [])
