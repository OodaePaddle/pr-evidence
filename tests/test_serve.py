import os
import socket
import sys

import pytest

from previdence.config import Serve
from previdence.serve import ServeError, listening, serving
from previdence.workspace import Side

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="no SIGINT to a process group on Windows")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def side(tmp_path, body=""):
    (tmp_path / "s.py").write_text(body)
    return Side(tmp_path, tmp_path / "venv", dict(os.environ))


def web(port):
    return Serve(f"python -m http.server {port} --bind 127.0.0.1", f"http://127.0.0.1:{port}")


def test_ready_then_port_is_free_after_exit(tmp_path):
    port = free_port()
    with serving(web(port), side(tmp_path)) as stop:
        assert listening("127.0.0.1", port)
    assert not listening("127.0.0.1", port)
    assert stop.clean is (sys.platform != "win32")


def test_refuses_a_port_already_in_use(tmp_path):
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        with pytest.raises(ServeError, match="already"):
            with serving(web(other.getsockname()[1]), side(tmp_path)):
                pass


def test_early_exit_reports_stderr(tmp_path):
    s = side(tmp_path, "import sys\nsys.exit('boom')\n")
    with pytest.raises(ServeError, match="boom"):
        with serving(Serve("python s.py", f"http://127.0.0.1:{free_port()}"), s):
            pass


def test_never_ready_times_out(tmp_path):
    s = side(tmp_path, "import time\ntime.sleep(30)\n")
    with pytest.raises(ServeError, match="not ready"):
        with serving(Serve("python s.py", f"http://127.0.0.1:{free_port()}"), s, timeout=2):
            pass


@posix_only
def test_ignoring_sigint_is_not_a_clean_stop(tmp_path):
    port = free_port()
    s = side(
        tmp_path,
        "import signal, http.server\nsignal.signal(signal.SIGINT, signal.SIG_IGN)\n"
        f"http.server.test(http.server.SimpleHTTPRequestHandler, port={port}, bind='127.0.0.1')\n",
    )
    with serving(Serve("python s.py", f"http://127.0.0.1:{port}"), s) as stop:
        pass
    assert stop.clean is False and not listening("127.0.0.1", port)
