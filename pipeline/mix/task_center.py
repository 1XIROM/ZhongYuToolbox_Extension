"""Local task summaries and idempotent cloud-note status snapshots."""
import datetime as dt
import hashlib
import html
import json
import re
import time
from pathlib import Path

from model_config import ROUTE as CUSTOM_ROUTE

FOLDER_NAME = "任务中心"
ROUTES = {"codex": "Codex", "deepseek": "DeepSeek Harness", "workbuddy": "WorkBuddy",
          "screenshot": "截屏", "task-center": "状态报告"}
STAGES = {"discover": "发现笔记", "model": "生成答案", "workbuddy_dispatch": "发送给 WorkBuddy",
          "workbuddy_repair_queued": "等待发送改稿", "workbuddy_repair_dispatch": "发送改稿给 WorkBuddy",
          "workbuddy_repair_receipt": "等待 WorkBuddy 修订稿", "workbuddy_repair_exhausted": "改稿次数用尽",
          "html_render": "渲染 HTML", "lint": "检查答案", "pdf": "转换 PDF",
          "pdf_queue": "PDF 排队", "cloud_upload": "上传云笔记", "resources_register": "登记图片资源",
          "note_register": "登记笔记", "cloud_readback": "云端回读", "capture": "截屏",
          "cloud_scan": "扫描云笔记", "task": "处理任务", "preflight": "启动检查",
          "oss_credentials": "准备上传凭证", "oss_put": "上传图片资源"}


def valid_route(route):
    return isinstance(route, str) and (route in ROUTES or bool(CUSTOM_ROUTE.fullmatch(route)))


def _flag(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value or "").strip().casefold() in ("1", "true", "yes")


def _private(note):
    return not any(_flag(note.get(key)) for key in ("isRecycleBin", "shared"))


def _file_id(note):
    return str(note.get("fileId") or "")


def command_folder(notes):
    matches = [note for note in notes if str(note.get("parentId")) == "0" and str(note.get("type")) == "0"
               and str(note.get("fileName") or "").casefold() == FOLDER_NAME.casefold()
               and _private(note) and _file_id(note)]
    return _file_id(matches[0]) if len(matches) == 1 else None


def _events(root, route, task_id):
    if not re.fullmatch(r"[a-f0-9]{12,32}", task_id, re.I) or not valid_route(route):
        return []
    directories = ("capture", "screenshot") if route == "screenshot" else (route,)
    rows = []
    for directory in directories:
        path = root / "logs" / directory / (task_id + ".jsonl")
        try:
            lines = path.read_text(encoding="utf-8-sig").splitlines()[-500:]
        except OSError:
            continue
        for line in lines:
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                rows.append(item)
    rows.sort(key=lambda item: str(item.get("time") or ""))
    return rows[-500:]


def image_uploaded(entry):
    results = entry.get("image_results", {})
    version = entry.get("image_version")
    if version:
        return results.get(version, {}).get("uploaded") is True
    return bool(results) and all(result.get("uploaded") is True for result in results.values())


def manually_failed(root, route, task_id):
    if not valid_route(route) or not re.fullmatch(r"[a-f0-9]{12,32}", task_id, re.I):
        return False
    return (Path(root) / "state" / "manual-failures" / f"{route}-{task_id.lower()}").is_file()


def visible_report_tasks(root, tasks):
    return [task for task in tasks if not manually_failed(root, task["route"], task["id"])]


def report_counts(tasks):
    counts = dict(total=len(tasks), processing=0, waiting=0, failed=0, uploaded=0, queued=0, skipped=0)
    for task in tasks:
        counts[{"处理中": "processing", "等待重试": "waiting", "失败": "failed",
                "已回传": "uploaded", "待处理": "queued", "已跳过（超时）": "skipped"}[task["status"]]] += 1
    return counts


def snapshot(root, account, now=None):
    root = Path(root)
    now = time.time() if now is None else float(now)
    ledger_path = root / "state" / (account + ".json")
    try:
        ledger = json.loads(ledger_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        ledger = {}
    if not isinstance(ledger, dict):
        ledger = {}
    tasks = []
    for key, entry in ledger.items():
        if not isinstance(entry, dict):
            continue
        route = entry.get("route")
        if not valid_route(route):
            continue
        source = entry.get("source_id", key)
        task_id = entry.get("task_id") or hashlib.sha256(
            json.dumps([account, source], ensure_ascii=False).encode("utf-8")).hexdigest()[:20]
        events = _events(root, route, task_id)
        pending = {}
        error = ""
        retry_at = 0
        updated = ""
        for event in events:
            if isinstance(event.get("time"), str):
                updated = event["time"]
            stage_name = str(event.get("stage") or "")
            if event.get("event") == "start":
                if stage_name == "task":
                    pending.clear()
                    error = ""
                    retry_at = 0
                pending[stage_name] = event
            if event.get("ok") is True:
                pending.pop(stage_name, None)
                if not (stage_name == "task" and not event.get("outcome") and retry_at):
                    error = ""
                    if stage_name == "task":
                        retry_at = 0
            if event.get("ok") is False:
                pending.pop(stage_name, None)
                error = str(event.get("error") or "任务失败")[:48]
            if isinstance(event.get("retry_at"), (int, float)):
                retry_at = int(event["retry_at"])
        stage = next((name for name in reversed(list(pending)) if name != "task"), "")
        if not stage and "task" in pending:
            stage = "task"
        uploaded = entry.get("uploaded") is True or image_uploaded(entry)
        timeout = entry.get("timed_out")
        if uploaded:
            status = "已回传"
        elif timeout:
            status = "已跳过（超时）"
            stage = timeout.get("stage", "")
            error, retry_at = "TaskTimeout", 0
        elif retry_at > now:
            status = "等待重试"
        elif stage:
            status = "处理中"
        elif error:
            status = "失败"
        else:
            status = "待处理"
        title = re.sub(r"[\r\n\x00-\x1f]", " ", str(entry.get("title") or task_id))[:100]
        name = ROUTES.get(route) or re.sub(r"[\x00-\x1f\x7f]", " ", str(entry.get("route_name") or route))[:100]
        tasks.append({"id": task_id[:20], "route": route, "route_name": name, "title": title,
                      "status": status, "stage": STAGES.get(stage, stage[:32]) if stage else "",
                      "updated_at": updated, "retry_at": retry_at if retry_at > now else None,
                      "error": error})
    screenshot_path = root / "state" / (account + "-screenshots.json")
    try:
        screenshot_state = json.loads(screenshot_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        screenshot_state = {}
    if isinstance(screenshot_state, dict):
        for folder in screenshot_state.values():
            for entry in (folder.get("seen", {}) if isinstance(folder, dict) else {}).values():
                if not isinstance(entry, dict):
                    continue
                task_id = str(entry.get("answer") or "")[1:13]
                if not re.fullmatch(r"[a-f0-9]{12}", task_id, re.I):
                    continue
                events = _events(root, "screenshot", task_id)
                pending = {}
                error = ""
                retry_at = 0
                updated = ""
                for event in events:
                    if isinstance(event.get("time"), str): updated = event["time"]
                    stage_name = str(event.get("stage") or "")
                    if event.get("event") == "start":
                        if stage_name == "task":
                            pending.clear(); error = ""; retry_at = 0
                        pending[stage_name] = event
                    if event.get("ok") is True:
                        pending.pop(stage_name, None)
                        if not (stage_name == "task" and not event.get("outcome") and retry_at):
                            error = ""
                            if stage_name == "task":
                                retry_at = 0
                    if event.get("ok") is False: pending.pop(stage_name, None); error = str(event.get("error") or "任务失败")[:48]
                    if isinstance(event.get("retry_at"), (int, float)): retry_at = int(event["retry_at"])
                stage = next((name for name in reversed(list(pending)) if name != "task"), "")
                if not stage and "task" in pending: stage = "task"
                uploaded = entry.get("uploaded") is True
                status = "已回传" if uploaded else "等待重试" if retry_at > now else "处理中" if stage else "失败" if error else "待处理"
                if not uploaded and entry.get("timed_out"):
                    status, error, retry_at = "已跳过（超时）", "TaskTimeout", 0
                    stage = entry["timed_out"].get("stage", "")
                tasks.append({"id": task_id, "route": "screenshot", "route_name": ROUTES["screenshot"],
                              "title": str(entry.get("title") or "截屏")[:100], "status": status,
                              "stage": STAGES.get(stage, stage[:32]) if stage else "", "updated_at": updated,
                              "retry_at": retry_at if retry_at > now else None, "error": error})
    status_path = root / "state" / (account + "-task-center.json")
    try:
        status_entries = json.loads(status_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        status_entries = {}
    if isinstance(status_entries, dict):
        for entry in status_entries.values():
            if not isinstance(entry, dict): continue
            task_id = str(entry.get("answer") or "")[1:13]
            if not re.fullmatch(r"[a-f0-9]{12}", task_id, re.I): continue
            events = _events(root, "task-center", task_id)
            retry_at = int(entry.get("retry_at") or 0)
            uploaded = entry.get("uploaded") is True
            status = "已回传" if uploaded else "等待重试" if retry_at > now else "待处理"
            tasks.append({"id": task_id, "route": "task-center", "route_name": ROUTES["task-center"],
                          "title": str(entry.get("title") or "任务状态")[:100], "status": status,
                          "stage": "云端状态报告", "updated_at": "", "retry_at": retry_at if retry_at > now else None,
                          "error": ""})
    tasks.sort(key=lambda row: row["updated_at"], reverse=True)
    tasks = visible_report_tasks(root, tasks)[:20]
    counts = report_counts(tasks)
    stamp = dt.datetime.fromtimestamp(now).astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    return {"generated_at": stamp, "counts": counts, "tasks": tasks}


def report_html(data):
    counts = data["counts"]
    summary = (f"任务 {counts['total']} 条；处理中 {counts['processing']} 条；等待重试 {counts['waiting']} 条；"
               f"失败 {counts['failed']} 条；已跳过 {counts.get('skipped', 0)} 条；已回传 {counts['uploaded']} 条；排队 {counts['queued']} 条。")
    rows = []
    for item in data["tasks"]:
        title = html.escape(item["title"])
        route = html.escape(item["route_name"])
        status = html.escape(item["status"])
        stage = html.escape(item["stage"] or "—")
        retry = (dt.datetime.fromtimestamp(item["retry_at"]).astimezone().strftime("%H:%M:%S")
                 if item["retry_at"] else "—")
        error = html.escape(item["error"] or "")
        rows.append(f"<tr><td>{route}</td><td>{title}</td><td>{status}</td><td>{stage}</td>"
                    f"<td>{retry}</td><td>{error}</td></tr>")
    if not rows:
        rows.append('<tr><td colspan="6">当前没有可显示的本地任务记录。</td></tr>')
    return ("<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width'><title>任务状态</title>"
            "<style>body{font-family:'Microsoft YaHei',sans-serif;color:#172033;margin:32px;font-size:14px}"
            "h1{font-size:24px;margin:0 0 8px}p{color:#475569}table{width:100%;border-collapse:collapse;margin-top:18px}"
            "th,td{border:1px solid #cbd5e1;padding:8px;text-align:left;vertical-align:top}th{background:#eaf0f8}"
            "td:nth-child(2){max-width:280px;overflow-wrap:anywhere}</style></head><body><h1>任务状态</h1>"
            f"<p>生成时间：{html.escape(data['generated_at'])}</p><p>{html.escape(summary)}</p>"
            "<table><thead><tr><th>线路</th><th>任务</th><th>状态</th><th>阶段</th><th>下次重试</th><th>错误类型</th></tr></thead>"
            "<tbody>" + "".join(rows) + "</tbody></table></body></html>")


def _save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".pending")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def _load_state(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict):
        raise ValueError("invalid task-center state")
    return value


def _result_id(account, source):
    return "h" + hashlib.sha256(
        json.dumps(["mix-task-center-v1", account, source], ensure_ascii=False).encode("utf-8")
    ).hexdigest()[:32]


def process_requests(client, notes, account, root, *, render_pdf, upload_pdf, verify, task_log,
                     task_log_write=None, now=None):
    """Publish one status snapshot for each new private note in the task center."""
    root = Path(root)
    parent = command_folder(notes)
    if not parent:
        duplicates = [n for n in notes if str(n.get("parentId")) == "0" and str(n.get("type")) == "0"
                      and str(n.get("fileName") or "").casefold() == FOLDER_NAME.casefold() and _private(n)]
        if len(duplicates) > 1:
            print("[任务中心] 根目录存在重名文件夹，状态请求已跳过。", flush=True)
        return 0
    sources = dict.fromkeys(
        _file_id(note) for note in notes
        if str(note.get("parentId")) == parent and str(note.get("type")) in ("1", "12")
        and _private(note) and _file_id(note)
    )
    book_path = root / "state" / (account + "-task-center.json")
    baseline_path = root / "state" / (account + "-task-center-baseline.json")
    try:
        book = _load_state(book_path)
        baselines = _load_state(baseline_path)
        if parent not in baselines:
            baselines[parent] = list(sources)
            _save(baseline_path, baselines)
        recorded = baselines[parent]
        if not isinstance(recorded, list) or not all(isinstance(source, str) for source in recorded):
            raise ValueError("invalid task-center baseline")
        baseline = set(recorded)
    except (OSError, ValueError, TypeError) as exc:
        print(f"[任务中心] 读取或保存去重记录失败（{type(exc).__name__}）", flush=True)
        return 1

    # Include visible sources and earlier sources so their reports cannot trigger new reports.
    known_reports = {_result_id(account, source) for source in baseline | set(book)}
    known_reports.update(_result_id(account, _file_id(note)) for note in notes if _file_id(note))
    stamp = time.time() if now is None else float(now)
    failed = 0
    current_notes = notes
    for source in sources:
        # Keep pending reports from the previous implementation eligible after upgrading.
        if source in known_reports or (source in baseline and source not in book):
            continue
        result_id = _result_id(account, source)
        entry = book.setdefault(source, {"answer": result_id, "created": int(stamp),
                                         "title": time.strftime("（%m-%d %H:%M:%S）任务状态", time.localtime(stamp)),
                                         "attempts": 0})
        if entry.get("uploaded"):
            continue
        if float(entry.get("retry_at") or 0) > stamp:
            continue
        if entry.get("answer") != result_id:
            raise ValueError("task-center result ID mismatch")
        if "snapshot" not in entry:
            entry["snapshot"] = snapshot(root, account, stamp)
        fid = entry["answer"]
        suffix = fid[1:13]
        if manually_failed(root, "task-center", suffix):
            continue
        html_path = root / "output" / "task-center" / (fid + ".html")
        pdf_path = html_path.with_suffix(".pdf")
        html_path.parent.mkdir(parents=True, exist_ok=True)
        entry["attempts"] = int(entry.get("attempts", 0)) + 1
        _save(book_path, book)
        failure_recorded = False
        delay = 60
        try:
            with task_log(root / "logs" / "task-center" / (suffix + ".jsonl"), suffix, entry["attempts"]):
                stage = "cloud_verify"
                try:
                    result_hits = [n for n in current_notes if _file_id(n) == fid]
                    if result_hits:
                        if len(result_hits) != 1 or str(result_hits[0].get("parentId")) != parent or not _private(result_hits[0]):
                            raise ValueError("task-center result exists outside the expected folder")
                        verify(client, fid, read_bytes=True)
                    else:
                        data = entry["snapshot"]
                        visible = visible_report_tasks(root, data["tasks"])
                        if len(visible) != len(data["tasks"]):
                            pdf_path.unlink(missing_ok=True)
                            data.update(tasks=visible, counts=report_counts(visible))
                            _save(book_path, book)
                        if not pdf_path.is_file():
                            stage = "report_html"
                            # A failed attempt may have cached HTML from an older report template.
                            html_path.write_text(report_html(entry["snapshot"]), encoding="utf-8")
                            stage = "pdf_render"
                            render_pdf(html_path, pdf_path)

                        def checkpoint(checksums):
                            entry["checksums"] = checksums
                            _save(book_path, book)

                        stage = "report_upload"
                        upload_pdf(client, pdf_path, fid, entry["title"], parent, entry["created"], checkpoint)
                    stage = "cloud_verify"
                    current_notes = client.notes()
                    hits = [n for n in current_notes if _file_id(n) == fid]
                    if len(hits) != 1 or str(hits[0].get("parentId")) != parent or not _private(hits[0]):
                        raise ValueError("task-center cloud read-back could not confirm its destination")
                    verify(client, fid, entry.get("checksums"), read_bytes=True)
                    entry["uploaded"] = True
                    entry.pop("retry_at", None)
                    _save(book_path, book)
                except Exception as exc:
                    previous = int(entry.get("retry_seconds") or 0)
                    delay = min(900, previous * 2) if previous else 60
                    entry["uploaded"] = False
                    entry["retry_seconds"] = delay
                    entry["retry_at"] = int(stamp) + delay
                    _save(book_path, book)
                    failure_recorded = True
                    if task_log_write is not None:
                        try:
                            task_log_write("attempt", ok=False, error=type(exc).__name__, failed_stage=stage,
                                           retry_seconds=delay, retry_at=entry["retry_at"])
                        except Exception:
                            pass
                    raise
            print(f"[任务中心] 已回传状态报告 {suffix}", flush=True)
        except Exception as exc:
            failed += 1
            if not failure_recorded:
                previous = int(entry.get("retry_seconds") or 0)
                delay = min(900, previous * 2) if previous else 60
                entry["uploaded"] = False
                entry["retry_seconds"] = delay
                entry["retry_at"] = int(stamp) + delay
                _save(book_path, book)
            print(f"[任务中心] {suffix}: 状态报告未确认，{delay} 秒后重试（{type(exc).__name__}）", flush=True)
    return failed
