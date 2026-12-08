"""Persisted task budgets and bounded subprocesses/HTTP reads."""
import contextlib
import contextvars
import os
import signal
import subprocess
import time
from pathlib import Path

current = contextvars.ContextVar("mix_task_deadline", default=None)


class Expired(Exception):
    stage = ""


def budget(entry, seconds):
    if "deadline_at" not in entry:
        entry["deadline_at"] = time.time() + seconds
    return entry["deadline_at"]


@contextlib.contextmanager
def scope(deadline):
    token = current.set(None if deadline is None else time.monotonic() + deadline - time.time())
    try:
        yield
    finally:
        current.reset(token)


def remaining(limit=None):
    end = current.get()
    if end is None:
        return limit
    left = end - time.monotonic()
    if left <= 0:
        raise Expired()
    return left if limit is None else min(left, limit)


def read(response, limit):
    if current.get() is None:
        return response.read(limit)
    # read1 yields between socket reads even when the server drips bytes.
    socket = getattr(getattr(getattr(response, "fp", None), "raw", None), "_sock", None)
    original = socket.gettimeout() if socket else None
    data = bytearray()
    while len(data) < limit and not response.isclosed():
        timeout = remaining(original)
        if socket:
            socket.settimeout(timeout)
        chunk = getattr(response, "read1", response.read)(min(65536, limit - len(data)))
        if not chunk:
            break
        data.extend(chunk)
    remaining()
    return bytes(data)


def run(command, *, timeout, input=None, **kwargs):
    if current.get() is None:
        return subprocess.run(command, timeout=timeout, input=input, capture_output=True, **kwargs)
    remaining()
    options = {"start_new_session": True} if os.name != "nt" else {}
    with subprocess.Popen(command, stdin=subprocess.PIPE if input is not None else None,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options, **kwargs) as proc:
        try:
            stdout, stderr = proc.communicate(input, timeout=remaining(timeout))
            remaining()
        except (Expired, subprocess.TimeoutExpired):
            if os.name == "nt":
                # Limit termination to this worker and its descendants, including .cmd wrappers.
                taskkill = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "taskkill.exe"
                with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                    subprocess.run([str(taskkill), "/PID", str(proc.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
                proc.kill()
            else:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGKILL)
            remaining()
            raise
        return subprocess.CompletedProcess(command, proc.returncode, stdout, stderr)
