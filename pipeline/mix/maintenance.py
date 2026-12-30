"""Offline tests and read-only, redacted task diagnostics."""
import argparse
from datetime import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TASK = re.compile(r"[a-f0-9]{12,32}")
ROUTE = re.compile(r"(?:codex|codex-image|deepseek|workbuddy|screenshot|capture|task-center|upload|model-[a-z0-9-]+)")
MACHINE_CODE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,79}")


def rows(path):
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row


def safe(value):
    return value if isinstance(value, str) and MACHINE_CODE.fullmatch(value) else None


def timestamp(value):
    try:
        date = datetime.fromisoformat(value) if isinstance(value, str) else datetime.fromtimestamp(value)
        return date.astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except (ValueError, TypeError, OSError, OverflowError):
        return "—"


def log_summary(records, task):
    last_ok = failure = pending = None
    for row in records:
        stage = safe(row.get("stage"))
        if row.get("task") != task or not stage or stage == "cloud_http":
            continue
        if stage == "task" and row.get("event") == "start":
            pending = None
        elif stage == "task" and row.get("outcome") == "handled":
            failure = pending = None
        elif stage == "task" and (last_ok or failure or pending):
            continue
        elif row.get("event") == "start":
            pending = row
        elif row.get("ok") is False:
            if (failure and safe(row.get("failed_stage")) == failure["stage"] and
                    failure.get("diagnostic") and not row.get("diagnostic")):
                row = {**row, "diagnostic": failure["diagnostic"]}
            failure = row
            pending = None
        elif row.get("ok") is True:
            last_ok = row
            if failure and (stage == failure["stage"] or stage == "cloud_readback"):
                failure = None
            if pending and stage == pending["stage"]:
                pending = None
    return last_ok, failure, pending


def inspect_task(root, task):
    task = task.lower()
    if not TASK.fullmatch(task):
        print("请输入完整的十六进制本地任务号（12–32 字符）。", file=sys.stderr)
        return 2
    found = False
    for log in sorted((root / "logs").glob("*/" + task + ".jsonl")):
        route = log.parent.name
        if not ROUTE.fullmatch(route) or not log.resolve().is_relative_to(root.resolve()):
            continue
        try:
            last_ok, failure, pending = log_summary(rows(log), task)
        except OSError:
            continue
        found = True
        route = "screenshot" if route == "capture" else route
        print(f"{route} / {task}  日志：{log.relative_to(root)}")
        if last_ok:
            print(f"  最近成功：{last_ok['stage']}（{timestamp(last_ok.get('time'))}）")
        if pending:
            print(f"  未结束阶段：{pending['stage']}（{timestamp(pending.get('time'))}）")
        if failure:
            reason = next((code for key in ("diagnostic", "waiting", "error", "failed_stage")
                           if (code := safe(failure.get(key)))), "无可显示的错误码")
            stage = safe(failure.get("failed_stage")) or failure["stage"]
            status = " ".join(f"{key}={failure[key]}" for key in ("status", "exit")
                              if type(failure.get(key)) is int)
            print(f"  最近失败：{stage} / {reason} {status}".rstrip())
            when = failure.get("retry_at")
            if (root / "state" / "manual-failures" / f"{route}-{task}").is_file():
                print("  已手动标记失败，不自动重试。")
            elif type(when) in (float, int):
                print(f"  记录的最早重试时间：{timestamp(when)}（是否执行取决于监测是否在运行）")
            elif failure.get("terminal") is True or failure.get("error") == "TaskTimeout":
                print("  任务记录为终止，不自动重试。")
            else:
                print("  未记录下次重试时间。")
        for artifact in (root / "input" / route / task,
                         root / "drafts" / route / (task + ".md"),
                         root / "output" / route / (task + ".html"),
                         root / "output" / route / (task + ".pdf")):
            if artifact.exists() and artifact.resolve().is_relative_to(root.resolve()):
                print(f"  本地产物：{artifact.relative_to(root)}")
    if not found:
        print("未找到此任务号的本地日志。")
        return 1
    return 0


def local_test(mode):
    print(f"离线自检 {mode} / Python {sys.version.split()[0]} / {sys.executable}", flush=True)
    if sys.version_info < (3, 10):
        print("需要 Python 3.10 或更新版本。", file=sys.stderr)
        return 2
    try:
        from PIL import Image  # noqa: F401
        import pipeline  # noqa: F401
    except ImportError as exc:
        print(f"无法载入现有流水线 Python 环境：{exc.name or type(exc).__name__}；请检查项目虚拟环境和依赖。", file=sys.stderr)
        return 2
    import unittest

    sys.path.insert(0, str(ROOT.parent / "tools" / "answer-pipeline" / "src"))
    loader = unittest.TestLoader()
    suite = (loader.discover(str(ROOT)) if mode == "full" else
             loader.loadTestsFromNames(["test_maintenance", "test_mixed_runtime", "test_learning",
                                        "test_rich_learning_workbuddy_repair"]))
    return 0 if unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful() else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--local-test", choices=("fast", "full"))
    group.add_argument("--task-info", metavar="ID")
    args = parser.parse_args(argv)
    return local_test(args.local_test) if args.local_test else inspect_task(ROOT, args.task_info)


if __name__ == "__main__":
    raise SystemExit(main())
