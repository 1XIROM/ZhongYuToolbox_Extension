import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

import bootstrap
import maintenance
import pipeline
import workbuddy


class MaintenanceTests(unittest.TestCase):
    def test_bootstrap_moves_low_integrity_python_to_user_environment(self):
        root = Path("fixture")
        with (patch.dict("os.environ", {"LOCALAPPDATA": "fixture-profile"}),
              patch.object(bootstrap, "low_integrity_python", side_effect=[True, False]),
              patch.object(bootstrap.windows_integrity, "current", return_value=0x2000),
              patch.object(bootstrap, "usable", return_value=True),
              patch.object(bootstrap.subprocess, "run") as process,
              contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(bootstrap.prepare(root),
                             bootstrap.desktop_env(root, "fixture-profile") / "Scripts" / "python.exe")
            process.assert_not_called()

    def test_workbuddy_iconic_foreground_is_not_a_visible_conversation(self):
        with patch.object(workbuddy, "desktop_adapter") as make_adapter:
            adapter = make_adapter.return_value
            adapter.find_window.return_value = (5, "WorkBuddy", None)
            adapter.u.GetForegroundWindow.return_value = 5
            adapter.u.IsIconic.return_value = True
            proof = {}
            self.assertIsNone(workbuddy.find_bound(adapter, {"title": "WorkBuddy", "exe": "WorkBuddy.exe"}, proof))
            self.assertEqual(proof["reason"], "workbuddy_window_minimized")
            adapter.grab_foreground.assert_not_called()

    def test_workbuddy_blocks_low_integrity_before_any_desktop_operation(self):
        task = "a" * 20
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state = root / "state"
            queue = state / "workbuddy-ready" / "acct"
            queue.mkdir(parents=True)
            (queue / (task + ".md")).write_text("fixture", encoding="utf-8")
            pipeline.save(state / "acct-workbuddy.json", {"title": "WorkBuddy", "exe": "WorkBuddy.exe"})
            with (patch.object(workbuddy.windows_integrity, "current", return_value=0x1000),
                  patch.object(workbuddy, "desktop_adapter") as adapter):
                with self.assertRaisesRegex(workbuddy.CloudError, "低完整性"):
                    workbuddy.dispatcher(root, state, "acct", pipeline.load, pipeline.save)()
                adapter.assert_not_called()
            self.assertFalse((queue / "delivery.json").exists())

    def test_prompt_contract_and_examples(self):
        chapters = {"Codex": ("答题与问答", "有机化学结构式", "网页搜索", "实时搜索", "自动生图", "显式生图"),
                    "DeepSeek": ("答题与问答", "有机化学结构式", "Harness 读图", "显式生图")}
        for model, names in chapters.items():
            for name in names:
                self.assertTrue(pipeline.prompt_section(model, name))
        import re

        for path in (pipeline.ROOT / "prompts").glob("*.md"):
            text = path.read_text(encoding="utf-8-sig")
            for sample in re.findall(r"^\x60{3}(?:chem|crystal|diagram|plot)\s*\n(.*?)^\x60{3}\s*$", text, re.M | re.S):
                self.assertIsInstance(json.loads(sample), dict, path.name)
        schoolwork = (pipeline.ROOT / "prompts" / "Schoolwork.md").read_text(encoding="utf-8-sig")
        self.assertLess(schoolwork.index("【化学题的写法】"), schoolwork.index("【物理题】"))

    def test_task_info_redacts_details_and_handles_recovered_failures(self):
        task = "a" * 20
        logs = [
            {"stage": "download", "ok": True},
            {"stage": "workbuddy_dispatch", "ok": False, "waiting": "workbuddy_waiting_foreground",
             "retry_at": 1800000000, "detail": "api_key=secret-value"},
        ]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "logs" / "workbuddy" / f"{task}.jsonl"
            path.parent.mkdir(parents=True)
            path.write_text("\n".join(json.dumps(dict(row, task=task)) for row in logs) + "\n{partial",
                            encoding="utf-8")
            pdf = root / "output" / "workbuddy" / (task + ".pdf")
            pdf.parent.mkdir(parents=True)
            pdf.touch()
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(maintenance.inspect_task(root, task), 0)
            self.assertIn("workbuddy_waiting_foreground", out.getvalue())
            self.assertIn("重试时间", out.getvalue())
            self.assertIn(str(pdf.relative_to(root)), out.getvalue())
            self.assertNotIn("secret-value", out.getvalue())
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(maintenance.inspect_task(root, "../other"), 2)
        self.assertIsNone(maintenance.log_summary([dict(row, task=task) for row in logs]
                          + [dict(task=task, stage="workbuddy_dispatch", ok=True)], task)[1])

    def test_maximized_header_retries_complete_title_without_chat_body(self):
        image = Image.new("RGB", (2582, 1390), "#141414")
        draw = ImageDraw.Draw(image)
        draw.rectangle((468, 90, 608, 117), fill="white")
        draw.rectangle((760, 155, 1030, 167), fill="white")
        with (patch.object(workbuddy, "desktop_adapter") as make,
              patch.object(workbuddy.subprocess, "run") as ocr):
            adapter = make.return_value
            adapter.u.GetDpiForWindow.return_value = 144
            adapter.u.GetForegroundWindow.return_value = 5
            adapter.grab_foreground.return_value = (image, (-11, -11, 2571, 1379))
            def reply(*args, **kwargs):
                frame = Image.open(io.BytesIO(workbuddy.base64.b64decode(kwargs["input"])))
                title = "记 哨 兵" if frame.width > 500 else "云 笔 记 哨 兵"
                return workbuddy.subprocess.CompletedProcess([], 0, title.encode())
            ocr.side_effect = reply
            proof = {}
            self.assertTrue(workbuddy.conversation_matches(
                adapter, 5, "云笔记哨兵", proof, foreground_only=True))
            self.assertEqual(ocr.call_count, 2)
            draw.rectangle((760, 155, 1030, 167), fill="black")
            self.assertTrue(workbuddy.conversation_matches(adapter, 5, "云笔记哨兵", proof))
            self.assertEqual(ocr.call_count, 2)
            self.assertFalse(workbuddy.conversation_matches(adapter, 5, "另一会话", proof))

    @unittest.skipUnless(__import__("os").name == "nt", "Windows adapter")
    def test_enter_requires_composer_reset(self):
        adapter = workbuddy.desktop_adapter(pipeline.ROOT)
        empty = Image.new("L", (200, 80), 20)
        pasted = empty.copy()
        ImageDraw.Draw(pasted).rectangle((20, 10, 180, 40), fill=240)
        self.assertFalse(adapter.composer_reset(empty, pasted, None))
        self.assertFalse(adapter.composer_reset(empty, pasted, pasted))
        self.assertTrue(adapter.composer_reset(empty, pasted, empty))

    def test_unconfirmed_enter_keeps_receipt_without_resending(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state = root / "state"
            queue = state / "workbuddy-ready" / "acct"
            queue.mkdir(parents=True)
            task = "e" * 20
            (queue / (task + ".md")).write_text("test")
            pipeline.save(state / "acct-workbuddy.json", {"title": "test"})
            def submit(text, **options):
                options["before_submit"]()
                return None, "uncertain"
            with (patch.object(workbuddy, "desktop_adapter") as make,
                  patch.object(workbuddy, "find_bound", return_value=(1, "test", None)),
                  patch.object(workbuddy.windows_integrity, "current", return_value=8192)):
                make.return_value.send_message.side_effect = submit
                with self.assertRaisesRegex(workbuddy.CloudError, "uncertain"):
                    workbuddy.dispatcher(root, state, "acct", pipeline.load, pipeline.save)()
                workbuddy.dispatcher(root, state, "acct", pipeline.load, pipeline.save)()
                make.return_value.send_message.assert_called_once()
                self.assertEqual(pipeline.load(queue / "delivery.json")[task]["status"], "sending")

    def test_workbuddy_uses_foreground_capture_for_conversation_proof(self):
        with (patch.object(workbuddy, "desktop_adapter") as make_adapter,
              patch.object(workbuddy.subprocess, "run") as ocr):
            adapter = make_adapter.return_value
            adapter.u.GetDpiForWindow.return_value = 144
            adapter.u.GetForegroundWindow.return_value = 5
            adapter.grab_window.return_value = (None, None)
            adapter.grab_foreground.return_value = (Image.new("RGB", (1600, 900), "white"), (-8, -8, 1592, 892))
            ocr.return_value.returncode = 0
            ocr.return_value.stdout = "云 笔 记 专 用".encode("utf-8")
            proof = {}
            self.assertTrue(workbuddy.conversation_matches(adapter, 5, "云笔记专用", proof, foreground_only=True))
            adapter.grab_window.assert_not_called()
            adapter.u.GetForegroundWindow.return_value = 6
            self.assertFalse(workbuddy.conversation_matches(adapter, 5, "云笔记专用", proof, foreground_only=True))
            self.assertEqual(proof["reason"], "workbuddy_waiting_foreground")
            adapter.grab_foreground.assert_called_once_with(5)

    @unittest.skipUnless(__import__("os").name == "nt", "Windows adapter")
    def test_bound_send_never_activates_and_reads_visible_input(self):
        adapter = workbuddy.desktop_adapter(pipeline.ROOT)
        image = Image.new("RGB", (1200, 800), "#141414")
        ImageDraw.Draw(image).rounded_rectangle((395, 665, 1000, 762), radius=20, fill="#212121")
        with (patch.object(adapter, "u") as user, patch.object(adapter, "activate") as activate,
              patch.object(adapter, "grab_foreground", return_value=(image, (0, 0, 1200, 800))),
              patch.object(adapter, "grab_window") as print_window,
              patch.object(adapter, "owns_screen_point", return_value=False), patch.object(adapter, "click") as click,
              patch.object(adapter, "combo") as keys, patch.object(adapter.time, "sleep"),
              patch.object(adapter, "find_input_box",
                           side_effect=lambda hwnd, **options: adapter._find_input_box_once(hwnd, **options))):
            user.GetForegroundWindow.return_value = 6
            self.assertFalse(adapter.send_message("fixture", bound=lambda: (5, "WorkBuddy", None))[0])
            user.GetForegroundWindow.return_value = 5
            user.IsIconic.return_value = False
            result = adapter.send_message("fixture", ai_layout=True, bound=lambda: (5, "WorkBuddy", None))
            self.assertIn("covered", result[1])
            activate.assert_not_called()
            print_window.assert_not_called()
            click.assert_not_called()
            keys.assert_not_called()

    @unittest.skipUnless(__import__("os").name == "nt", "Windows adapter")
    def test_bound_send_does_not_press_enter_if_paste_is_not_observed(self):
        adapter = workbuddy.desktop_adapter(pipeline.ROOT)
        frame = Image.new("L", (200, 80), "black")
        with (patch.object(adapter, "u") as user, patch.object(adapter.time, "sleep"),
              patch.object(adapter, "find_input_box", return_value=(200, 500, 800, 700)),
              patch.object(adapter, "owns_screen_point", return_value=True),
              patch.object(adapter, "click", return_value=True),
              patch.object(adapter, "set_clipboard", return_value=7),
              patch.object(adapter, "composer_frame", return_value=frame),
              patch.object(adapter, "combo"), patch.object(adapter, "key") as key):
            user.GetForegroundWindow.return_value = 5
            user.IsIconic.return_value = False
            user.GetClipboardSequenceNumber.return_value = 7
            ok, detail = adapter.send_message("fixture text", bound=lambda: (5, "WorkBuddy", None))
        self.assertFalse(ok)
        self.assertIn("未按回车", detail)
        self.assertNotIn(0x0D, [call.args[0] for call in key.call_args_list])
