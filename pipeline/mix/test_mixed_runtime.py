import argparse
import contextlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from PIL import Image

import debug_image
import model_config
import pipeline
from render_service import PdfJobs
import task_log
import workbuddy
from cloudnotes import CloudError


class MixedRuntimeTests(unittest.TestCase):
    def test_workbuddy_updated_versioned_executable_is_owned_by_launcher(self):
        install = Path("E:/Program Files/WorkBuddy")
        launcher = install / "WorkBuddy.exe"
        current = install / "versions/5.13.2/WorkBuddy-app.exe"
        older = install / "versions/5.12.3/WorkBuddyAI-app.exe"
        unrelated = install / "RepairApp.exe"
        outside = Path("E:/Other/versions/5.13.2/WorkBuddy-app.exe")

        self.assertTrue(workbuddy.matches_window_executable(current, launcher))
        self.assertTrue(workbuddy.matches_window_executable(older, launcher))
        self.assertTrue(workbuddy.matches_window_executable(launcher, launcher))
        self.assertFalse(workbuddy.matches_window_executable(unrelated, launcher))
        self.assertFalse(workbuddy.matches_window_executable(outside, launcher))

    def test_keys_are_independent_and_overlay_contains_only_environment_reference(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with (patch.object(model_config, "ROOT", root), patch.object(pipeline, "STATE", root),
                  patch.dict("os.environ", {"MIX_KEDAYA_IMAGE_API_KEY": "legacy-image-key"})):
                self.assertEqual(debug_image.credential()[0], "legacy-image-key")
                (root / "model-keys.local.toml").write_text('[codex]\napi_key="text-fixture"\n')
                (root / "image-api.local.toml").write_text('[image]\napi_key="image-fixture"\n')
                self.assertEqual(model_config.text_config("codex")["api_key"], "text-fixture")
                self.assertFalse(model_config.text_config("deepseek").get("api_key"))
                self.assertEqual(debug_image.credential()[0], "image-fixture")
                overlay = pipeline.dsh_local_patch("mix-local", "fixture-model", "https://test.invalid/v1")
                self.assertNotIn("text-fixture", overlay.read_text())
                self.assertIn("MIX_JOB_DSH_KEY", overlay.read_text())
                with self.assertRaises(CloudError):
                    model_config.endpoint("https://user:secret@test.invalid/v1")

    def test_codex_empty_output_has_exit_and_stage_in_log(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            args = argparse.Namespace(codex_model=None, codex_profile=None, codex_live_search=False, codex_oss=False)
            draft = root / "draft.md"
            draft.with_suffix(".last.txt").touch()

            def empty_result(*a, **k):
                draft.with_suffix(".last.txt").touch()
                return argparse.Namespace(returncode=0, stdout=b"", stderr=b"")

            log = root / "codex" / "test.jsonl"
            with (patch.object(pipeline, "program", return_value="codex.cmd"),
                  patch.object(pipeline, "run_metered", side_effect=empty_result),
                  patch.object(model_config, "text_config", return_value={}),
                  contextlib.redirect_stdout(io.StringIO())):
                with self.assertRaises(CloudError), task_log.task_log(log, "test", 1):
                    pipeline.run_codex(args, "fixture", [], draft, root, {}, lambda: None)
            records = [json.loads(x) for x in log.read_text().splitlines()]
            self.assertTrue(any(r.get("exit") == 0 and r.get("diagnostic") == "empty_final_message" for r in records))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                task_log.recent_failures(root)
            self.assertIn("empty_final_message", out.getvalue())

    def test_workbuddy_restarted_app_requires_verified_conversation(self):
        binding = {"exe": "WorkBuddyAI.exe", "title": "WorkBuddy AI", "generic_hwnd": 42,
                   "generic_process": [10, 0, 1]}
        window = (43, "WorkBuddy AI", None)
        with (patch.object(workbuddy, "process_identity", return_value=[11, 0, 2]),
              patch.object(workbuddy, "conversation_matches") as verify,
              patch.object(workbuddy, "desktop_adapter") as make_adapter):
            adapter = make_adapter.return_value
            adapter.find_window.return_value = window
            self.assertIsNone(workbuddy.bound_window(adapter, binding))
            verify.assert_not_called()
            binding["conversation_title"] = "专用测试会话"
            verify.return_value = True
            self.assertEqual(workbuddy.bound_window(adapter, binding), window)
            verify.return_value = False
            self.assertIsNone(workbuddy.bound_window(adapter, binding))
            adapter.find_window.return_value = None
            verify.reset_mock()
            self.assertIsNone(workbuddy.bound_window(adapter, binding))
            verify.assert_not_called()

    def test_workbuddy_classic_menu_binds_the_pinned_conversation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            exe = root / "WorkBuddy.exe"
            exe.touch()
            path = root / "binding.json"
            with (patch.object(workbuddy, "desktop_adapter") as make_adapter,
                  patch.object(workbuddy, "executable", return_value=str(exe)),
                  patch.object(workbuddy, "process_identity", return_value=[3, 0, 1]),
                  patch.object(workbuddy, "conversation_matches", return_value=True) as verify,
                  patch("builtins.input", side_effect=["", "", "y", "云笔记哨兵"])):
                make_adapter.return_value.find_window.return_value = (43, "WorkBuddy", None)
                workbuddy.bind(root, path, pipeline.save)
                binding = pipeline.load(path)
                self.assertEqual(binding["conversation_title"], "云笔记哨兵")
                verify.assert_called_once_with(make_adapter.return_value, 43, "云笔记哨兵")

    def test_workbuddy_header_change_invalidates_ocr_proof(self):
        with (patch.object(workbuddy, "desktop_adapter") as make_adapter,
              patch.object(workbuddy.subprocess, "run") as ocr):
            adapter = make_adapter.return_value
            adapter.u.GetDpiForWindow.return_value = 96
            adapter.grab_window.return_value = (Image.new("RGB", (1000, 600), "white"), None)
            ocr.return_value = argparse.Namespace(returncode=0, stdout="专 用 测 试\n".encode("utf-8"))
            proof = {}
            title = "专用测试"
            self.assertTrue(workbuddy.conversation_matches(adapter, 5, title, proof))
            self.assertTrue(workbuddy.conversation_matches(adapter, 5, title, proof))
            ocr.assert_called_once()
            adapter.grab_window.return_value = (Image.new("RGB", (1000, 600), "black"), None)
            ocr.return_value = argparse.Namespace(returncode=0, stdout=b"New Task\n")
            self.assertFalse(workbuddy.conversation_matches(adapter, 5, title, proof))
            self.assertEqual(ocr.call_count, 2)
            self.assertFalse(workbuddy.conversation_matches(adapter, 5, "New Task", proof))
            self.assertEqual(ocr.call_count, 2)

    def test_workbuddy_sends_only_current_task_with_no_shared_prompt_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state = root / "state"
            task = "a" * 20
            draft = root / "drafts" / "workbuddy" / f"{task}.md"
            prompts = root / "prompts"
            prompts.mkdir()
            for name in ("WorkBuddy.md", "FixedSafety.md", "FixedAttachments.md"):
                (prompts / name).write_bytes((pipeline.ROOT / "prompts" / name).read_bytes())
            with patch.object(pipeline, "STATE", state), patch.object(pipeline, "ROOT", root):
                pipeline.make_draft("workbuddy", None, "当前题目", [], draft, {}, None,
                                    account="acct", context="DO_NOT_SEND_HISTORY")
            queued = state / "workbuddy-ready" / "acct" / draft.name
            message = workbuddy.task_message(queued)
            self.assertIn("## 固定安全限制", message)
            self.assertIn("## 固定附件读取要求", message)
            self.assertIn('检测到新笔记素材："当前题目"', message)
            self.assertIn(f'素材目录：{root / "input" / "workbuddy" / task}', message)
            self.assertIn("本轮图片：无", message)
            self.assertIn(f"草稿路径：{draft}", message)
            self.assertNotIn("DO_NOT_SEND_HISTORY", message)

    def test_workbuddy_legacy_queue_dispatch_omits_standing_rules(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state = root / "state"
            queue = state / "workbuddy-ready" / "acct"
            queue.mkdir(parents=True)
            queued = queue / ("a" * 20 + ".md")
            task_line = ('检测到新笔记素材："历史题目"。请读取素材目录 /input 中的题图、整页预览和资源清单，'
                         '处理这条笔记。请把 Markdown 草稿写到 /draft.md，'
                         '先写同目录临时文件，完成写入后再改名为指定的草稿文件。上传由混合版负责。')
            old_message = task_line + "\n\n排版规则\n\n### JSXGraph 静态二维图\n"
            queued.write_text(old_message, encoding="utf-8")
            pipeline.save(state / "acct-workbuddy.json", {"exe": "stub", "title": "stub"})
            with (patch.object(workbuddy.windows_integrity, "current", return_value=None),
                  patch.object(workbuddy, "desktop_adapter") as adapter,
                  patch.object(workbuddy, "find_bound", return_value=(1, "stub", None))):
                adapter.return_value.send_message.return_value = True, "submitted"
                workbuddy.dispatcher(root, state, "acct", pipeline.load, pipeline.save)()
                self.assertEqual(adapter.return_value.send_message.call_args.args[0], task_line)
            self.assertEqual(queued.read_text(encoding="utf-8"), old_message)

    def test_workbuddy_serial_and_restarts_do_not_repeat_delivery(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state = root / "state"
            queue = state / "workbuddy-ready" / "acct"
            queue.mkdir(parents=True)
            first, second = "a" * 20, "b" * 20
            (queue / f"{first}.md").write_text("first")
            (queue / f"{second}.md").write_text("second")
            pipeline.save(state / "acct-workbuddy.json", {"exe": "stub", "title": "stub"})
            with (patch.object(workbuddy.windows_integrity, "current", return_value=None),
                  patch.object(workbuddy, "desktop_adapter") as adapter, patch.object(workbuddy, "find_bound") as bound):
                bound.return_value = None
                adapter.return_value.launch_workbuddy.return_value = (False, "no matching window")
                with self.assertRaises(CloudError):
                    workbuddy.dispatcher(root, state, "acct", pipeline.load, pipeline.save)()
                adapter.return_value.send_message.assert_not_called()
                bound.return_value = (1, "stub", None)
                adapter.return_value.send_message.return_value = True, "submitted"
                workbuddy.dispatcher(root, state, "acct", pipeline.load, pipeline.save)()
                workbuddy.dispatcher(root, state, "acct", pipeline.load, pipeline.save)()
                adapter.return_value.send_message.assert_called_once()
                draft = root / "drafts" / "workbuddy" / f"{first}.md"
                draft.parent.mkdir(parents=True)
                draft.write_text("answer")
                workbuddy.dispatcher(root, state, "acct", pipeline.load, pipeline.save)()
                self.assertEqual(adapter.return_value.send_message.call_count, 2)
                self.assertEqual(adapter.return_value.send_message.call_args.args[0], "second")

    def test_workbuddy_waits_for_bound_conversation_without_waking_launcher(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state = root / "state"
            queue = state / "workbuddy-ready" / "acct"
            queue.mkdir(parents=True)
            task = "c" * 20
            (queue / f"{task}.md").write_text("task", encoding="utf-8")
            pipeline.save(state / "acct-workbuddy.json", {
                "exe": "E:/Program Files/WorkBuddy/WorkBuddy.exe",
                "title": "WorkBuddy",
                "conversation_title": "云笔记哨兵",
            })
            window = (43, "WorkBuddy", None)
            with (patch.object(workbuddy.windows_integrity, "current", return_value=None),
                  patch.object(workbuddy, "desktop_adapter") as adapter,
                  patch.object(workbuddy, "find_bound", side_effect=[None, window]) as bound):
                adapter.return_value.launch_workbuddy.return_value = (True, "restored")
                adapter.return_value.send_message.return_value = (True, "submitted")
                with self.assertRaises(CloudError):
                    workbuddy.dispatcher(root, state, "acct", pipeline.load, pipeline.save)()
                adapter.return_value.send_message.assert_not_called()
                workbuddy.dispatcher(root, state, "acct", pipeline.load, pipeline.save)()
                adapter.return_value.launch_workbuddy.assert_not_called()
                self.assertEqual(bound.call_count, 2)
                adapter.return_value.send_message.assert_called_once()

    def test_workbuddy_expiry_survives_restart_and_releases_next_task(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state = root / "state"
            first, second = "a" * 20, "b" * 20
            queue = state / "workbuddy-ready" / "acct"
            queue.mkdir(parents=True)
            for task in (first, second):
                (queue / f"{task}.md").write_text(task)
            delivery = queue / "delivery.json"
            book = state / "acct.json"
            pipeline.save(book, {task: {"task_id": task, "route": "workbuddy"} for task in (first, second)})
            pipeline.save(state / "acct-workbuddy.json", {"exe": "stub"})
            pipeline.save(delivery, {first: {"status": "waiting_draft", "attempt": 1}})
            old_log = root / "logs" / "workbuddy" / f"{first}.jsonl"
            old_log.parent.mkdir(parents=True)
            old_log.write_text(json.dumps({"stage": "task", "event": "start", "attempt": 1}) + "\n" +
                               json.dumps({"stage": "workbuddy_receipt", "event": "start",
                                           "time": "1970-01-01T00:01:40+00:00"}) + "\n", encoding="utf8")
            with (patch.object(pipeline, "ROOT", root), patch.object(pipeline, "STATE", state),
                  patch.object(workbuddy.windows_integrity, "current", return_value=None),
                  patch.object(workbuddy, "desktop_adapter") as adapter,
                  patch.object(workbuddy, "find_bound", return_value=(1, "stub", None)),
                  patch.object(workbuddy.time, "time", return_value=109) as now,
                  contextlib.redirect_stdout(io.StringIO())):
                adapter.return_value.send_message.return_value = True, "submitted"
                pipeline.workbuddy_scan("acct", timeout=10)()
                self.assertEqual(pipeline.load(delivery)[first]["submitted_at"], 100)
                adapter.return_value.send_message.assert_not_called()
                now.return_value = 110
                # A previously submitted note can disappear from the latest cloud listing.
                pipeline.workbuddy_scan("acct", eligible=lambda: {second}, timeout=10)()
                self.assertEqual(pipeline.load(book)[first]["timed_out"]["stage"], "workbuddy_receipt")
                self.assertEqual(pipeline.load(delivery)[first]["status"], "expired")
                self.assertEqual(adapter.return_value.send_message.call_args.args[0], second)
                pipeline.workbuddy_scan("acct", timeout=10)()
                adapter.return_value.send_message.assert_called_once()
                self.assertEqual(old_log.read_text(encoding="utf8").count('"stage": "task_timeout"'), 1)
                # Simulate the next task completing before an explicit retry of the first.
                draft = root / "drafts" / "workbuddy" / f"{second}.md"
                draft.parent.mkdir(parents=True)
                draft.write_text("answer")
                pipeline.workbuddy_scan("acct", retry=True, selected={first}, timeout=10)()
                self.assertEqual(adapter.return_value.send_message.call_args.args[0], first)
                self.assertNotIn("timed_out", pipeline.load(book)[first])
                self.assertEqual(pipeline.load(delivery)[first]["status"], "waiting_draft")

    def test_workbuddy_recovery_targets_only_the_chosen_task(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state = root / "state"
            queue = state / "workbuddy-ready" / "acct"
            queue.mkdir(parents=True)
            first = pipeline.digest("acct", "first")[:20]
            second = pipeline.digest("acct", "second")[:20]
            for task in (first, second):
                (queue / f"{task}.md").write_text(task)
            pipeline.save(state / "acct.json", {
                source: {"route": "workbuddy"} for source in ("first", "second")
            })
            pipeline.save(state / "acct-workbuddy.json", {"exe": "stub", "title": "stub"})
            pipeline.save(queue / "delivery.json", {first: {"status": "sending", "attempt": 1}})
            with (patch.object(pipeline, "ROOT", root), patch.object(pipeline, "STATE", state),
                  contextlib.redirect_stdout(io.StringIO())):
                with patch("builtins.input", side_effect=[first, ""]):
                    self.assertIsNone(pipeline.select_recovery("acct"))
                with patch("builtins.input", side_effect=[first, "RETRY"]):
                    self.assertEqual(pipeline.select_recovery("acct"), ("first", "workbuddy", True, False, first))
                with patch("builtins.input", return_value=second):
                    self.assertEqual(pipeline.select_recovery("acct"), ("second", "workbuddy", False, False, second))
            with (patch.object(workbuddy.windows_integrity, "current", return_value=None),
                  patch.object(workbuddy, "desktop_adapter") as adapter,
                  patch.object(workbuddy, "find_bound", return_value=(1, "stub", None))):
                adapter.return_value.send_message.return_value = True, "submitted"
                blocked = workbuddy.dispatcher(root, state, "acct", pipeline.load, pipeline.save,
                                               retry=True, selected={second})
                with self.assertRaisesRegex(CloudError, "另一条 WorkBuddy 任务"):
                    blocked()
                adapter.return_value.send_message.assert_not_called()
                workbuddy.dispatcher(root, state, "acct", pipeline.load, pipeline.save,
                                     retry=True, selected={first})()
                adapter.return_value.send_message.assert_called_once()
                self.assertEqual(adapter.return_value.send_message.call_args.args[0], first)

    def test_recovery_excludes_uploaded_images_and_requires_consent_for_pending_images(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pipeline.save(root / "acct.json", {
                "done": {"route": "codex", "title": "已回传生图", "image_results": {"1": {"uploaded": True}}},
                "next": {"route": "codex", "title": "[生图调试] 待处理", "image_results": {"1": {"uploaded": False}}},
            })
            suffix = pipeline.digest("acct", "next")[:20]
            with (patch.object(pipeline, "ROOT", root), patch.object(pipeline, "STATE", root),
                  contextlib.redirect_stdout(io.StringIO()) as out):
                with patch("builtins.input", side_effect=[suffix, ""]):
                    self.assertIsNone(pipeline.select_recovery("acct"))
                with patch("builtins.input", side_effect=[suffix, "y"]):
                    self.assertEqual(pipeline.select_recovery("acct"), ("next", "codex", False, True, suffix))
            self.assertNotIn("已回传生图", out.getvalue())

    def test_dual_route_checks_both_models_with_saved_workbuddy_only(self):
        client = argparse.Namespace(secret={"routes": ["workbuddy"], "dsEngine": "api"})
        with (patch.object(pipeline, "locked", side_effect=contextlib.nullcontext),
              patch.object(pipeline, "CloudNotes", return_value=client),
              patch.object(pipeline, "check_local") as check,
              patch.object(pipeline, "cycle", return_value=0) as cycle):
            self.assertEqual(pipeline.main(["--route", "dual", "--ds-engine", "harness", "--check"]), 0)
            args, routes = check.call_args.args
            self.assertEqual(routes, ["deepseek", "codex"])
            self.assertEqual(args.ds_engine, "harness")
            self.assertEqual(cycle.call_args.args[2], routes)
            self.assertEqual(client.secret, {"routes": ["workbuddy"], "dsEngine": "api"})

    def test_mix_menu_six_starts_all_routes_with_features(self):
        import launcher

        client = argparse.Namespace(secret={"routes": ["deepseek"], "dsEngine": "api"})
        with (patch.object(pipeline, "locked", side_effect=contextlib.nullcontext),
              patch.object(pipeline, "CloudNotes", return_value=client),
              patch.object(pipeline.shutil, "which", return_value="node"),
              patch("answer_pipeline.latex.find_chrome", return_value="chrome"),
              patch.object(pipeline, "deepseek_api_key") as key,
              patch.object(pipeline, "run_worker", return_value=argparse.Namespace(returncode=0)),
              patch.object(pipeline, "program", side_effect=lambda name: name),
              patch.object(pipeline, "watch", return_value=130) as watch,
              patch.object(launcher.sys.stdin, "isatty", return_value=False),
              patch.object(launcher, "read_choice", return_value="6"),
                patch.object(pipeline.model_config, "configured_routes", return_value=({}, [])),
              patch.object(launcher, "prepare", return_value="python"),
              patch.object(launcher, "run", side_effect=lambda _python, route, options:
                           pipeline.main(["--route", route, *options]))):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(launcher.main([]), 130)
            key.assert_not_called()
            _, args, routes = watch.call_args.args
            self.assertEqual(routes, ["deepseek", "codex", "workbuddy"])
            self.assertEqual((args.ds_engine, args.watch), ("harness", 10))
            self.assertTrue(args.run and args.upload)
            self.assertTrue(args.ds_full_access and args.screenshot and args.codex_image_debug)
            self.assertEqual(client.secret, {"routes": ["deepseek"], "dsEngine": "api"})

    def test_mix_routes_migrate_saved_workbuddy_without_affecting_standalone(self):
        self.assertEqual(pipeline.configured_routes("mix", {"routes": ["workbuddy", "codex"]}), ["codex"])
        self.assertEqual(pipeline.configured_routes("mix", {"routes": ["workbuddy"]}), ["deepseek", "codex"])
        self.assertEqual(pipeline.configured_routes("workbuddy", {"routes": ["codex"]}), ["workbuddy"])

    def test_standalone_recovery_only_offers_workbuddy_tasks(self):
        client = argparse.Namespace(secret={"routes": ["codex"]}, origin="fixture", uid="user")
        with (patch.object(pipeline, "locked", side_effect=contextlib.nullcontext),
              patch.object(pipeline, "CloudNotes", return_value=client),
              patch.object(pipeline, "select_recovery", return_value=None) as recover):
            self.assertEqual(pipeline.main(["--route", "workbuddy", "--recover", "--upload"]), 0)
            self.assertEqual(recover.call_args.kwargs["routes"], ["workbuddy"])

    def test_recovered_image_uses_configured_model_and_honors_explicit_override(self):
        client = argparse.Namespace(secret={}, origin="fixture", uid="user")
        with (patch.object(pipeline, "locked", side_effect=contextlib.nullcontext),
              patch.object(pipeline, "CloudNotes", return_value=client),
              patch.object(pipeline, "select_recovery", return_value=("note", "codex", False, True, "a" * 20)),
              patch.object(pipeline, "check_local"),
              patch.object(model_config, "image_config", return_value={"model": "gpt-image-fixture"}),
              patch.object(pipeline, "cycle", return_value=0) as cycle):
            for options, model in (([], "gpt-image-fixture"),
                                   (["--image-model", "gpt-image-override"], "gpt-image-override")):
                with self.subTest(model=model):
                    self.assertEqual(pipeline.main(["--recover", "--upload", *options]), 0)
                    args = cycle.call_args.args[1]
                    self.assertTrue(args.codex_image_debug)
                    self.assertEqual(args.image_model, model)

    def test_numbered_result_title_and_explicit_fa_marker(self):
        draft = "<!-- format: general -->\n<!-- summary: 解一元一次方程 -->\n# 计算\n"
        self.assertEqual(pipeline.question_context.result_title("04.10 原题", draft), "04.10 解一元一次方程")
        summary, body = pipeline.question_context.draft_metadata(draft)
        self.assertEqual(summary, "解一元一次方程")
        self.assertTrue(pipeline.general_draft(body))
        self.assertNotIn("summary:", body)
        choice = "# 物理 · 速度和位移\n## 选择\n**答案**：AC\n"
        self.assertEqual(pipeline.question_context.result_title("4 原题", choice), "4 速度和位移")
        args = argparse.Namespace(ds_full_access=True)
        self.assertTrue(pipeline.full_access(args, "4.1 计算 [fA]"))
        self.assertTrue(pipeline.full_access(args, " FA 2 查询"))
        self.assertTrue(pipeline.full_access(args, "fa 查询"))
        self.assertFalse(pipeline.full_access(args, "FASTER 查询"))
        self.assertFalse(pipeline.full_access(args, "4.1 surface"))
        args.ds_full_access = False
        self.assertFalse(pipeline.full_access(args, "4.1 [FA]"))
        self.assertFalse(pipeline.full_access(args, "FA 2 查询"))

    def test_image_and_caption_reused_after_upload_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            location = root / "input"
            location.mkdir()
            pipeline.save(location / "resources.json", {"signature": "fixture"})
            args = argparse.Namespace(run=True, upload=True, image_model="gpt-image-2.5-flare")
            note = {"fileId": "src", "fileName": "fixture"}
            entry = {}

            def renderer(route, location, markdown, html):
                self.assertIn("Caption fixture", markdown.read_text(encoding="utf-8"))
                html.write_bytes(b"fake html")

            with (patch.object(pipeline, "ROOT", root), patch.object(pipeline, "download", return_value=[]),
                  patch.object(debug_image, "api", return_value={"data": [{"id": args.image_model}]}),
                  patch.object(debug_image, "generate", return_value=(Image.new("RGB", (50, 50)), {})) as gen,
                  patch.object(pipeline, "render", side_effect=renderer),
                  patch.object(pipeline, "render_pdf", side_effect=lambda h, pdf: pdf.write_bytes(b"%PDF-fixture")) as pdf,
                  patch.object(pipeline, "publish_image", side_effect=[CloudError("HTTP 500", 500), None]) as upload):
                def invoke():
                    pipeline.image_debug(None, args, note, "acct", "parent", location, "test", entry, lambda: None,
                                         requested=("photo fixture", "Caption fixture"))
                with self.assertRaises(CloudError):
                    invoke()
                invoke()
                gen.assert_called_once()
                pdf.assert_called_once()
                with Image.open(upload.call_args.args[5]) as image:
                    self.assertEqual(image.size, (50, 50))
                self.assertEqual(upload.call_args_list[0].kwargs["text_pdf"], upload.call_args.kwargs["text_pdf"])

    def test_pdf_failure_is_returned_to_watcher_for_retry(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            started = threading.Event()
            finished = threading.Event()

            def convert(html, pdf):
                started.set()
                if not finished.wait(2):
                    raise AssertionError("background fixture timed out")
                raise CloudError("PDF queue timeout")

            jobs = PdfJobs(convert)
            html, pdf = root / "draft.html", root / "draft.pdf"
            try:
                self.assertFalse(jobs.ready(html, pdf))
                self.assertTrue(started.wait(2))
                self.assertFalse(jobs.ready(html, pdf))
                finished.set()
                jobs.close()
                with self.assertRaisesRegex(CloudError, "PDF queue timeout"):
                    jobs.ready(html, pdf)
            finally:
                finished.set()
                jobs.close()
