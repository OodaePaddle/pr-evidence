import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urlsplit

from .config import Serve
from .runner import kill_tree
from .workspace import Side


class ServeError(Exception):
    pass


@dataclass
class Stop:
    clean: bool = False  # True only if the server exited by itself after being asked to


def listening(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=1):
            return True
    except OSError:
        return False


def _responds(url: str) -> bool:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=1):
            return True
    except urllib.error.HTTPError:
        return True
    except OSError:
        return False


def _group_gone(pgid: int, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.1)
    return False


def _stop(proc: subprocess.Popen) -> bool:
    if sys.platform == "win32":
        kill_tree(proc)
        return False
    # The shell may exit before the server it started, so wait for the whole group.
    try:
        os.killpg(proc.pid, signal.SIGINT)
        proc.wait(10)
        clean = _group_gone(proc.pid, 10)
    except ProcessLookupError:
        clean = False
    except subprocess.TimeoutExpired:
        clean = False
    if not clean:
        kill_tree(proc)
    return clean


@contextmanager
def serving(serve: Serve, side: Side, timeout: int = 60):
    url = urlsplit(serve.ready)
    host, port = url.hostname, url.port or (443 if url.scheme == "https" else 80)
    if listening(host, port):
        raise ServeError(f"server not started: something already listens on port {port}")
    stop = Stop()
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen(
            serve.command,
            shell=True,
            cwd=side.root,
            env=side.env,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=sys.platform != "win32",
        )

        def output() -> str:
            log.seek(0)
            return log.read().decode("utf-8", "replace")[-2000:]

        try:
            end = time.monotonic() + timeout
            while not _responds(serve.ready):
                if proc.poll() is not None:
                    raise ServeError(f"server exited with {proc.returncode}\n{output()}")
                if time.monotonic() > end:
                    raise ServeError(f"server not ready after {timeout}s\n{output()}")
                time.sleep(0.2)
            yield stop
        finally:
            stop.clean = _stop(proc) if proc.poll() is None else False
