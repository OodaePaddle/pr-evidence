import os
import signal
import subprocess
import sys
import tempfile
import time

from .compare import Capture
from .config import Scenario
from .workspace import Side


def group_gone(pgid: int, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


def kill_tree(proc: subprocess.Popen) -> None:
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], check=False, capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.wait()
    if sys.platform != "win32":
        group_gone(proc.pid, 5)  # SIGKILL is asynchronous, and the shell can die before what it started


def sh(command: str, side: Side, timeout: int = 600) -> subprocess.CompletedProcess[bytes]:
    # Files, not pipes: a background child holding a pipe open would hang the read.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(
            command,
            shell=True,
            cwd=side.root,
            env=side.env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=err,
            start_new_session=sys.platform != "win32",
        )
        try:
            proc.wait(timeout)
        except subprocess.TimeoutExpired:
            kill_tree(proc)
            raise
        out.seek(0)
        err.seek(0)
        return subprocess.CompletedProcess(command, proc.returncode, out.read(), err.read())


def run_scenario(s: Scenario, side: Side, timeout: int = 300) -> Capture:
    root = side.root.resolve()
    paths = {name: (root / name).resolve() for name in s.outputs}
    for name, path in paths.items():
        if path == root or not path.is_relative_to(root):
            return Capture(-1, b"", b"", {}, f"output path leaves the checkout: {name}")
        if path.is_file():
            path.unlink()
    try:
        done = sh(s.run, side, timeout)
    except subprocess.TimeoutExpired:
        return Capture(-1, b"", b"", {}, f"timed out after {timeout}s")
    missing = [name for name, path in paths.items() if not path.is_file()]
    if missing:
        detail = done.stderr.decode("utf-8", "replace")[-2000:]
        return Capture(
            done.returncode,
            done.stdout,
            done.stderr,
            {},
            f"missing output: {', '.join(missing)} (exit {done.returncode})\n{detail}",
        )
    files = {name: path.read_bytes() for name, path in paths.items()}
    return Capture(done.returncode, done.stdout, done.stderr, files)
