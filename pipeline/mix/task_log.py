"""Structured diagnostics for a single cloud-note task."""
import contextlib
import contextvars
import datetime as dt
import json
import re
import time

active = contextvars.ContextVar("cloud_task_log", default=None)


def identifier(value):
    return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", value) else None


def request_id(headers):
    return next((value for key in ("x-request-id", "x-oss-request-id", "request-id", "x-correlation-id")
                 if (value := identifier(headers.get(key)))), None)


def write(stage, **fields):
    current = active.get()
    if current is None:
        return
    path, task = current
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"time": dt.datetime.now(dt.UTC).isoformat(), "task": task, "stage": stage, **fields}
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(data, ensure_ascii=False) + "\n")


@contextlib.contextmanager
def task_log(path, task, attempt):
    token = active.set((path, task))
    try:
        with step("task", attempt=attempt):
            yield
    finally:
        active.reset(token)


@contextlib.contextmanager
def step(stage, **fields):
    if active.get() is None:
        yield fields
        return
    start = time.monotonic()
    try:
        yield fields
    except Exception as exc:
        fields.update(error=type(exc).__name__)
        for name in ("status", "request_id", "error_code"):
            value = getattr(exc, name, None)
            if value is not None:
                fields[name] = value
        write(stage, ok=False, elapsed_ms=round((time.monotonic() - start) * 1000), **fields)
        raise
    else:
        write(stage, ok=True, elapsed_ms=round((time.monotonic() - start) * 1000), **fields)
