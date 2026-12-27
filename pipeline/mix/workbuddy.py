"""One persistent WorkBuddy conversation for the mixed queue."""
import base64
import ctypes
from datetime import datetime
from ctypes import wintypes
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import unicodedata

from cloudnotes import CloudError
import task_log
import windows_integrity
from task_center import manually_failed


def desktop_adapter(root):
    spec = importlib.util.spec_from_file_location("mix_workbuddy_desktop", root.parent / "scripts" / "wake_workbuddy.py")
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    adapter.set_thread_dpi_aware()
    return adapter


INSTALLATIONS = (("WorkBuddyAI", "WorkBuddy AI"), ("WorkBuddy", "WorkBuddy"))
APP_TITLES = {title.casefold() for _, title in INSTALLATIONS} | {stem.casefold() for stem, _ in INSTALLATIONS}
NON_CONVERSATION_TITLES = APP_TITLES | {"新建任务", "新任务", "new task", "new conversation"}


def valid_executable(candidate):
    return candidate.name.casefold() in {f"{stem.lower()}.exe" for stem, _ in INSTALLATIONS} and candidate.is_file()


def unquote(value):
    value = value.strip()
    if (value[:1], value[-1:]) in {('"', '"'), ("\u201c", "\u201d")}:
        return value[1:-1]
    return value


def executable():
    explicit = unquote(os.environ.get("ZY_WORKBUDDY_EXE", ""))
    if explicit and valid_executable(Path(explicit)):
        return explicit
    script = r"""
    $ws = New-Object -ComObject WScript.Shell
    foreach ($scope in 'DesktopDirectory','CommonDesktopDirectory','Programs','CommonPrograms') {
      $folder = [Environment]::GetFolderPath($scope)
      if (-not $folder) { continue }
      Get-ChildItem -LiteralPath $folder -Filter 'WorkBuddy*.lnk' -Recurse -ErrorAction SilentlyContinue |
        ForEach-Object { $ws.CreateShortcut($_.FullName).TargetPath }
    }
    """
    shortcuts = []
    try:
        result = subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script],
                                capture_output=True, encoding="utf-8", errors="replace", timeout=12,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        shortcuts = [Path(candidate) for candidate in result.stdout.splitlines()]
    except (OSError, subprocess.TimeoutExpired):
        pass
    for stem, _ in INSTALLATIONS:
        filename = f"{stem}.exe"
        found = shutil.which(filename)
        if found:
            return found
        for candidate in shortcuts:
            if candidate.name.casefold() == filename.casefold() and candidate.is_file():
                return str(candidate)
        for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if os.environ.get(key):
                root = Path(os.environ[key])
                if key == "LOCALAPPDATA":
                    root /= "Programs"
                candidate = root / stem / filename
                if candidate.is_file():
                    return str(candidate)
    return ""


def matches_window_executable(image_path, executable_path):
    image = Path(image_path).resolve()
    launcher = Path(executable_path).resolve()
    if image == launcher:
        return True
    if launcher.name.casefold() not in {"workbuddy.exe", "workbuddyai.exe"}:
        return False
    # WorkBuddy's current launcher runs a versioned WorkBuddy-app.exe. Older
    # WorkBuddy AI builds used WorkBuddyAI-app.exe. Both are legitimate child
    # windows of the installed launcher; other executables remain rejected.
    try:
        relative = image.relative_to(launcher.parent)
    except ValueError:
        return False
    parts = relative.parts
    return (len(parts) == 3 and parts[0].casefold() == "versions"
            and parts[2].casefold() in {"workbuddy-app.exe", "workbuddyai-app.exe"})


def owned_by(window, exe):
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(window, ctypes.byref(pid))
    process = kernel.OpenProcess(0x1000, False, pid.value)
    if not process:
        return False
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        return bool(kernel.QueryFullProcessImageNameW(process, 0, buffer, ctypes.byref(size))
                    and matches_window_executable(buffer.value, exe))
    finally:
        kernel.CloseHandle(process)


def process_identity(hwnd):
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = kernel.OpenProcess(0x1000, False, pid.value)
    if not process:
        return None
    try:
        kernel.GetProcessTimes.argtypes = [wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4]
        fields = [wintypes.FILETIME() for _ in range(4)]
        if kernel.GetProcessTimes(process, *(ctypes.byref(value) for value in fields)):
            created = fields[0]
            return [pid.value, created.dwHighDateTime, created.dwLowDateTime]
        return None
    finally:
        kernel.CloseHandle(process)


def normalized_title(title):
    title = unicodedata.normalize("NFC", title)
    # Windows OCR inserts spaces between Chinese characters.
    title = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", title)
    return " ".join(title.split())


def header_candidates(header):
    """Keep the complete title. Never use a substring match for a pinned chat."""
    from PIL import ImageOps, ImageStat

    # WorkBuddy's conversation body can scroll under the old 112-DIP crop.
    # OCR sometimes drops leading glyphs in a wide strip on maximized windows.
    yield header
    gray = header.convert("L")
    if ImageStat.Stat(gray).median[0] < 128:
        gray = ImageOps.invert(gray)
    ink = gray.point(lambda value: 255 if value < 128 else 0).getbbox()
    if ink and ink[2] < gray.width and ink[0] > 0:
        yield ImageOps.expand(gray.crop(ink), border=16, fill=255)


def conversation_matches(adapter, hwnd, title, proof=None, *, foreground_only=False):
    def failed(reason):
        if proof is not None:
            proof["reason"] = reason
        return False

    expected = normalized_title(title)
    if not expected or expected.casefold() in NON_CONVERSATION_TITLES:
        return failed("conversation_name_required")
    foreground = adapter.u.GetForegroundWindow() == hwnd
    if foreground_only and not foreground:
        return failed("workbuddy_waiting_foreground")
    image, rect = adapter.grab_foreground(hwnd) if foreground else adapter.grab_window(hwnd)
    if image is None:
        return failed("workbuddy_header_capture_failed")
    # WorkBuddy draws its active conversation title in the header to the right
    # of the sidebar. Restrict OCR to that header, above the conversation body.
    scale = (adapter.u.GetDpiForWindow(hwnd) or 96) / 96
    left, top, bottom = (round(value * scale) for value in (285, 42, 96))
    right = min(image.width, left + round(740 * scale))
    if right <= left or image.height < bottom:
        return failed("workbuddy_header_out_of_bounds")
    if foreground and (not rect or not all(
        adapter.owns_screen_point(hwnd, rect[0] + x, rect[1] + y)
        for x in (left + 1, (left + right) // 2, right - 1) for y in (top, (top + bottom) // 2, bottom - 1)
    )):
        return failed("workbuddy_header_obscured")
    header = image.crop((left, top, right, bottom))
    fingerprint = hashlib.sha256(header.tobytes()).digest()
    if proof is not None and proof.get("header") == (hwnd, fingerprint, title):
        proof.pop("reason", None)
        return True
    matched = False
    for candidate in header_candidates(header):
        with io.BytesIO() as buffer:
            candidate.save(buffer, format="PNG")
            picture = base64.b64encode(buffer.getvalue())
        language = "zh-Hans-CN" if re.search(r"[\u3400-\u9fff]", title) else "en-US"
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-File", str(Path(__file__).with_name("workbuddy-ocr.ps1")), language],
                input=picture, capture_output=True, timeout=8,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            return failed("workbuddy_ocr_timeout")
        except OSError:
            return failed("workbuddy_ocr_unavailable")
        if foreground and adapter.u.GetForegroundWindow() != hwnd:
            return failed("workbuddy_waiting_foreground")
        if result.returncode:
            return failed("workbuddy_ocr_language_unavailable" if result.returncode == 2 else "workbuddy_ocr_error")
        lines = result.stdout.decode("utf-8", errors="replace").splitlines()
        matched = any(normalized_title(line) == expected for line in lines)
        if matched:
            break
    if matched and proof is not None:
        proof["header"] = (hwnd, fingerprint, title)
        proof.pop("reason", None)
    return matched or failed("workbuddy_conversation_mismatch")


def bound_window(adapter, binding, proof=None, *, foreground_only=False):
    window = adapter.find_window(binding["title"], exact=True, owner=lambda hwnd: owned_by(hwnd, binding["exe"]))
    if window is None:
        if proof is not None:
            proof["reason"] = "bound_window_unavailable"
        return None
    if foreground_only and adapter.u.GetForegroundWindow() != window[0]:
        if proof is not None:
            proof["reason"] = "workbuddy_waiting_foreground"
        return None
    if foreground_only and adapter.u.IsIconic(window[0]):
        if proof is not None:
            proof["reason"] = "workbuddy_window_minimized"
        return None
    if binding["title"].casefold() not in APP_TITLES:
        return window
    hwnd = window[0]
    if binding.get("conversation_title"):
        return window if conversation_matches(adapter, hwnd, binding["conversation_title"], proof,
                                              foreground_only=foreground_only) else None
    # Old bindings stored only the window/process identity. Never adopt a new
    # process on the strength of the generic application title alone.
    identity = process_identity(hwnd)
    if not foreground_only and identity and hwnd == binding.get("generic_hwnd") and identity == binding.get("generic_process"):
        return window
    if proof is not None:
        proof["reason"] = "conversation_name_required"
    return None


def find_bound(adapter, binding, proof=None):
    return bound_window(adapter, binding, proof, foreground_only=True)


def bind(root, path, save):
    adapter = desktop_adapter(root)
    suggested = executable()
    exe = Path(unquote(input(f"WorkBuddy 程序路径 [{suggested}]：")) or suggested).resolve()
    if not valid_executable(exe):
        raise CloudError("请选择已安装的 WorkBuddyAI.exe 或 WorkBuddy.exe")
    if not adapter.find_window("WorkBuddy", owner=lambda window: owned_by(window, exe)):
        if input("现在打开 WorkBuddy？[y/N] ").strip().lower() == "y":
            subprocess.Popen([str(exe)], cwd=exe.parent, close_fds=True)
    print("请切到左侧置顶的专用会话。首次配置时，请先在 WorkBuddy memory 中保存长期任务规范。")
    default_title = next(title for stem, title in INSTALLATIONS if f"{stem}.exe".casefold() == exe.name.casefold())
    title = input(f"WorkBuddy 窗口的完整标题 [{default_title}]：").strip() or default_title
    binding = {"exe": str(exe), "title": title}
    generic = title.casefold() in APP_TITLES
    if generic:
        print("窗口标题只显示应用名。请让该窗口保持在置顶专用会话。")
        if input("允许在该专用会话处于前台时投递任务？[y/N] ").strip().lower() != "y":
            return
    window = adapter.find_window(title, exact=True, owner=lambda hwnd: owned_by(hwnd, exe))
    if not window:
        raise CloudError("找不到符合条件的唯一会话窗口")
    if generic:
        identity = process_identity(window[0])
        if not identity:
            raise CloudError("无法核实 WorkBuddy 窗口所属进程")
        binding.update(generic_hwnd=window[0], generic_process=identity)
        previous = ""
        if path.is_file():
            try:
                previous = json.loads(path.read_text(encoding="utf-8-sig")).get("conversation_title", "")
            except (OSError, ValueError, AttributeError):
                pass
        label = input(f"置顶专用会话的完整名称 [{previous}]：").strip() or previous
        if not label or normalized_title(label).casefold() in NON_CONVERSATION_TITLES or len(label) > 150:
            raise CloudError("请输入置顶专用会话的名称")
        if not conversation_matches(adapter, window[0], label):
            print("请在 20 秒内手动切到置顶专用会话；程序不会切换窗口。", flush=True)
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                if conversation_matches(adapter, window[0], label, foreground_only=True):
                    break
                time.sleep(0.5)
            else:
                raise CloudError("无法核对会话名称。请确认前台显示完整会话名，且安装了对应的 Windows OCR 语言包。")
        binding["conversation_title"] = label
    save(path, binding)
    print("已绑定 WorkBuddy 会话")


DEFAULT_RECEIPT_TIMEOUT = 25 * 60


def receipt_started(path, log_path, receipt):
    if isinstance(receipt.get("submitted_at"), (int, float)):
        return receipt["submitted_at"]
    # Old versions didn't store submission time. Prefer actual receipt logs to queue mtime.
    try:
        with log_path.open(encoding="utf-8") as log:
            received = []
            started = []
            attempt = None
            for line in log:
                try:
                    row = json.loads(line)
                    if row.get("stage") == "task" and row.get("event") == "start":
                        attempt = row.get("attempt")
                    if row.get("event") != "start" or attempt != receipt.get("attempt"):
                        continue
                    if row.get("stage") == "workbuddy_receipt":
                        received.append(datetime.fromisoformat(row["time"]).timestamp())
                    elif row.get("stage") == "workbuddy_dispatch":
                        started.append(datetime.fromisoformat(row["time"]).timestamp())
                except (ValueError, TypeError, KeyError, AttributeError):
                    continue
            if received or started:
                return min(received or started)
    except FileNotFoundError:
        pass
    return path.stat().st_mtime


def task_message(path):
    message = path.read_text(encoding="utf-8")
    first_line = message.partition("\n")[0]
    # Older queue entries put the entire task contract before the appended standing rules.
    if (first_line.startswith("检测到新笔记素材：")
            and first_line.endswith("先写同目录临时文件，完成写入后再改名为指定的草稿文件。上传由混合版负责。")):
        return first_line
    return message


def dispatcher(root, state, account, load, save, *, retry=False, selected=None, eligible=None,
               timeout=DEFAULT_RECEIPT_TIMEOUT, on_expired=None, on_resumed=None):
    queue = state / "workbuddy-ready" / account
    binding_file = state / (account + "-workbuddy.json")
    delivery_file = queue / "delivery.json"
    next_notice = 0

    def scan():
        nonlocal next_notice
        ready = [p for p in queue.glob("*.md") if re.fullmatch(r"[a-f0-9]{20}", p.stem)]
        if not ready:
            return
        entries = load(delivery_file, {})
        for path in ready:
            draft = root / "drafts" / "workbuddy" / path.name
            if draft.is_file() and draft.stat().st_size > 0:
                receipt = entries.pop(path.stem, None)
                if receipt:
                    with task_log.task_log(root / "logs" / "workbuddy" / (path.stem + ".jsonl"), path.stem, receipt["attempt"]):
                        task_log.write("workbuddy_receipt", ok=True)
                save(delivery_file, entries)
                next_notice = 0
                path.unlink(missing_ok=True)
        ready = [path for path in ready if path.exists() and not manually_failed(root, "workbuddy", path.stem)]
        # Existing receipts expire locally even if the cloud listing no longer contains the note.
        for path in ready:
            receipt = entries.get(path.stem)
            if not receipt or receipt.get("status") == "expired":
                continue
            log_path = root / "logs" / "workbuddy" / (path.stem + ".jsonl")
            started = receipt_started(path, log_path, receipt)
            if "submitted_at" not in receipt:
                receipt["submitted_at"] = started
                save(delivery_file, entries)
            if time.time() >= started + timeout:
                if on_expired:
                    on_expired(path.stem)
                receipt["status"] = "expired"
                save(delivery_file, entries)
                next_notice = 0
        active = next((path for path in ready if path.stem in entries
                       and entries[path.stem].get("status") != "expired"), None)
        if active and not retry:
            item = entries[active.stem]
            if time.monotonic() >= next_notice:
                task_path = root / "logs" / "workbuddy" / (active.stem + ".jsonl")
                with task_log.task_log(task_path, active.stem, item["attempt"]):
                    task_log.write("workbuddy_receipt", ok=False, diagnostic="draft_pending_or_delivery_uncertain")
                remaining = max(0, int(item["submitted_at"] + timeout - time.time()))
                print(f"[workbuddy] 等待任务 {active.stem} 的草稿，剩余约 {remaining} 秒。"
                      "为避免重复投递，后续任务暂时排队。", flush=True)
                next_notice = time.monotonic() + 60
            return
        if eligible is not None:
            current = eligible()
            ready = [path for path in ready if path.stem in current]
        ready = [path for path in ready if (selected is None or path.stem in selected)
                 and (entries.get(path.stem, {}).get("status") != "expired"
                      or (retry and selected is not None))]
        if not ready:
            return
        if active and active not in ready:
            raise CloudError("另一条 WorkBuddy 任务正在等待草稿或投递确认")
        path = active or min(ready, key=lambda item: (item.stat().st_mtime_ns, item.name))
        binding = load(binding_file)
        attempt = entries.get(path.stem, {}).get("attempt", 0) + 1
        if time.monotonic() < next_notice:
            return
        with task_log.task_log(root / "logs" / "workbuddy" / (path.stem + ".jsonl"), path.stem, attempt):
            with task_log.step("workbuddy_dispatch") as event:
                if not binding:
                    event.update(waiting="binding_required")
                    next_notice = time.monotonic() + 30
                    raise CloudError("准备好 WorkBuddy 长期任务规范后，请用菜单 9 绑定会话")
                level = windows_integrity.current()
                if level is not None and level < windows_integrity.MEDIUM:
                    event.update(waiting="workbuddy_low_integrity")
                    next_notice = time.monotonic() + 30
                    raise CloudError("Python 处于 Windows 低完整性，无法投递。请用更新后的批处理从普通桌面启动。")
                adapter = desktop_adapter(root)
                proof = {}

                def bound():
                    return find_bound(adapter, binding, proof)

                window = bound()
                if not window:
                    next_notice = time.monotonic() + 10
                    reason = proof.get("reason", "bound_window_unavailable")
                    event.update(waiting=reason, retry_seconds=10, retry_at=int(time.time()) + 10)
                    if reason == "conversation_name_required":
                        raise CloudError("旧绑定已失效。请打开置顶会话，用菜单 9 录入会话名称。")
                    if reason in {"bound_window_unavailable", "workbuddy_waiting_foreground"}:
                        raise CloudError("等待 WorkBuddy 已绑定的专用会话到前台；程序不会抢占窗口。")
                    if reason == "workbuddy_window_minimized":
                        raise CloudError("WorkBuddy 窗口仍处于最小化，请从任务栏还原专用会话。")
                    raise CloudError(f"WorkBuddy 会话未通过校验（{reason}），未投递。")

                previous_receipt = entries.get(path.stem)

                def before_submit():
                    entries[path.stem] = {"status": "sending", "attempt": attempt, "submitted_at": time.time()}
                    save(delivery_file, entries)

                ok, detail = adapter.send_message(task_message(path), wait=30, bound=bound,
                                                  ai_layout=True, before_submit=before_submit)
                if ok is None:
                    event.update(diagnostic="workbuddy_submit_unconfirmed", detail=detail)
                    next_notice = time.monotonic() + 30
                    raise CloudError(detail)
                if not ok:
                    event.update(diagnostic=proof.get("reason", "workbuddy_not_submitted"), detail=detail,
                                 retry_seconds=30, retry_at=int(time.time()) + 30)
                    next_notice = time.monotonic() + 30
                    # The adapter returned before pressing Enter. Keep any older receipt during explicit retries.
                    if previous_receipt is not None:
                        entries[path.stem] = previous_receipt
                    else:
                        entries.pop(path.stem, None)
                    save(delivery_file, entries)
                    raise CloudError(f"WorkBuddy 未提交消息： {detail}")
                if entries.get(path.stem, {}).get("attempt") != attempt:
                    before_submit()
                entries[path.stem]["status"] = "waiting_draft"
                save(delivery_file, entries)
                if previous_receipt and previous_receipt.get("status") == "expired" and on_resumed:
                    on_resumed(path.stem)
                task_log.write("workbuddy_receipt", event="start",
                               deadline_at=entries[path.stem]["submitted_at"] + timeout)
                next_notice = time.monotonic() + 180

    return scan
