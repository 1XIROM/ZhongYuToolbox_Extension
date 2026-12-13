"""Structured diagnostics for a single cloud-note task."""
import contextlib
import contextvars
import datetime as dt
import hashlib
import json
import re
import sys
import time

import task_deadline

active = contextvars.ContextVar("cloud_task_log", default=None)
run_id = None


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
    data = {"time": dt.datetime.now(dt.timezone.utc).isoformat(), "task": task, "run": run_id, "stage": stage, **fields}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(data, ensure_ascii=False) + "\n")
    except OSError as exc:
        print(f"[task-log] {type(exc).__name__}", file=sys.stderr)


@contextlib.contextmanager
def task_log(path, task, attempt):
    token = active.set((path, task))
    try:
        with step("task", attempt=attempt) as result:
            yield result
    finally:
        active.reset(token)


@contextlib.contextmanager
def step(stage, **fields):
    if active.get() is None:
        yield fields
        return
    start = time.monotonic()
    write(stage, event="start", **fields)
    try:
        yield fields
    except Exception as exc:
        if not getattr(exc, "task_stage", ""):
            exc.task_stage = stage
        if isinstance(exc, task_deadline.Expired) and not exc.stage:
            exc.stage = stage
        fields.update(error=type(exc).__name__)
        for name in ("status", "request_id", "error_code", "diagnostic"):
            value = getattr(exc, name, None)
            if value is not None:
                fields[name] = value
        write(stage, ok=False, elapsed_ms=round((time.monotonic() - start) * 1000), **fields)
        raise
    else:
        write(stage, ok=fields.pop("ok", True), elapsed_ms=round((time.monotonic() - start) * 1000), **fields)


def build_id(root):
    files = (root / "pipeline.py", root / "task_log.py", root / "chromium_render.cjs")
    return hashlib.sha256(b"".join(p.read_bytes() for p in files if p.is_file())).hexdigest()[:12]


def recent_failures(root, limit=15):
    entries = []
    if root.is_dir():
        files = sorted(root.glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        for path in files[:100]:
            pending = {}
            failed = []
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                stage = row.get("stage")
                if row.get("event") == "start":
                    pending[stage] = row
                elif "ok" in row:
                    pending.pop(stage, None)
                    if row["ok"] is False:
                        failed.append(row)
            entries.extend((row, path) for row in [*failed[-limit:], *pending.values()])
    if not entries:
        print("近期任务日志中没有失败或未结束的阶段。")
    for row, path in sorted(entries, key=lambda item: item[0].get("time", ""), reverse=True)[:limit]:
        status = row.get("diagnostic") or row.get("waiting") or row.get("error")
        if row.get("event") == "start":
            status = "缺少结束记录，可能仍在运行"
        details = " ".join(f"{key}={row[key]}" for key in ("status", "exit", "retry_at") if row.get(key) is not None)
        print(f"{row.get('time')} {path.parent.name}/{row.get('task')} {row.get('stage')} {status or '失败'} {details}")
        print(f"  {path}")
