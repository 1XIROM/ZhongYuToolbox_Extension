import argparse
from http.client import HTTPResponse
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import pipeline
import plot_render
import task_center
import task_deadline


class Client:
    origin = "fixture"
    uid = "test-user"


def directory(route):
    return {"fileId": "folder", "fileName": pipeline.FOLDERS[route], "type": "0", "parentId": "0"}


def note(source, title):
    return {"fileId": source, "fileName": title, "type": "12", "parentId": "folder"}


def options(**overrides):
    return argparse.Namespace(**(dict(run=True, upload=False, limit=0, note_id=None, screenshot=False,
        ds_engine="harness", ds_full_access=False, codex_image_debug=False, task_timeout=None) | overrides))


class DeadlineReadTests(unittest.TestCase):
    def response(self, body):
        stream = BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode()
                         + b"\r\n\r\n" + body)

        def settimeout(value):
            if stream.closed:
                raise OSError(10038, "Socket is closed")

        stream.raw = SimpleNamespace(_sock=SimpleNamespace(gettimeout=lambda: 90, settimeout=settimeout))
        response = HTTPResponse(SimpleNamespace(makefile=lambda mode: stream))
        self.addCleanup(response.close)
        response.begin()
        return response

    def test_complete_body_closes_socket_before_next_iteration(self):
        body = b"x" * 70000
        with task_deadline.scope(time.time() + 10):
            response = self.response(body)
            self.assertEqual(task_deadline.read(response, len(body) + 1), body)
            self.assertTrue(response.isclosed())

    def test_read_respects_size_limit(self):
        with task_deadline.scope(time.time() + 10):
            self.assertEqual(task_deadline.read(self.response(b"abcdef"), 3), b"abc")

    def test_deadline_after_final_read_still_expires(self):
        response = self.response(b"abc")
        with task_deadline.scope(time.time() + 10):
            with patch.object(task_deadline, "remaining", side_effect=[1, task_deadline.Expired()]):
                with self.assertRaises(task_deadline.Expired):
                    task_deadline.read(response, 10)
        self.assertTrue(response.isclosed())


class TaskStateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state = self.root / "state"
        self.account = pipeline.digest(Client.origin, Client.uid)
        self.book = self.state / (self.account + ".json")
        for name, value in (("ROOT", self.root), ("STATE", self.state)):
            patcher = patch.object(pipeline, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_unexpected_cycle_error_keeps_retry_and_processes_next_note(self):
        first = note("fault", "1 fixture")
        second = note("next", "2 fixture")
        notes = [directory("deepseek"), first, second]
        client = Client()
        client.notes = lambda: notes
        visited = []
        def download(_client, source, *args, **kwargs):
            visited.append(source)
            if source == "fault":
                raise NameError("test failure")
            return []

        retry = {}
        with patch.object(pipeline, "download", side_effect=download), patch.object(pipeline, "make_draft"):
            self.assertEqual(pipeline.cycle(client, options(), ["deepseek"], notes=notes, retry_after=retry), 1)
        self.assertEqual(visited, ["fault", "next"])
        key, task, _ = pipeline.note_revision(self.account, "fault", first["fileName"], "deepseek", {})
        self.assertEqual(retry[key][1], 60)
        records = [json.loads(line) for line in (self.root / "logs" / "deepseek" / (task + ".jsonl")).read_text(encoding="utf-8").splitlines()]
        self.assertEqual((records[-1]["stage"], records[-1]["ok"], records[-1]["outcome"]), ("task", False, "retry_wait"))
        self.assertEqual(records[-1]["error"], "NameError")
        self.assertGreater(records[-1]["retry_at"], time.time())
        self.assertTrue(any(row["stage"] == "unexpected_error" and row["failed_stage"] == "download" for row in records))

    def test_old_task_success_does_not_hide_scheduled_retry_in_cloud_report(self):
        key, task, _ = pipeline.note_revision(self.account, "legacy-fixture", "3 fixture", "deepseek", {})
        pipeline.save(self.book, {key: {"route": "deepseek", "task_id": task}})
        target = self.root / "logs" / "deepseek" / (task + ".jsonl")
        target.parent.mkdir(parents=True)
        events = [{"stage": "task", "event": "start"},
                  {"stage": "attempt", "ok": False, "error": "CloudError", "retry_at": 1890000000},
                  {"stage": "task", "ok": True}]
        target.write_text("\n".join(json.dumps(event) for event in events), encoding="utf-8")
        row, = task_center.snapshot(self.root, self.account, now=1790000000)["tasks"]
        self.assertEqual((row["status"], row["error"], row["retry_at"]), ("等待重试", "CloudError", 1890000000))

    def test_workbuddy_uses_summary_for_numbered_and_unnumbered_uploads(self):
        summary = '利用速度时间图像分段计算位移并解释负位移的物理含义与方向'
        cases = (
            ('04.1 原题', '04.1 答·' + summary, False, False),
            ('电场线', '电场线 ' + summary, False, False),
            ('运动图像', '运动图像 ' + summary, True, False),
            ('已有结果', None, True, True),
        )
        for i, (title, expected, locked, exists) in enumerate(cases):
            with self.subTest(title=title):
                source = f'workbuddy-{i}'
                key, task, fid = pipeline.note_revision(self.account, source, title, 'workbuddy', {})
                old_title = f'[答题结果 {task[:12]}] {title}'
                draft = self.root / 'drafts' / 'workbuddy' / (task + '.md')
                html = self.root / 'output' / 'workbuddy' / (task + '.html')
                draft.parent.mkdir(parents=True, exist_ok=True)
                html.parent.mkdir(parents=True, exist_ok=True)
                draft.write_text(f'<!-- summary: {summary} -->\n# 速度图', encoding='utf-8')
                html.write_text('fixture', encoding='utf-8')
                pipeline.save(self.book, {key: dict(answer=fid, title=old_title, title_locked=locked, created=1)})
                notes = [directory('workbuddy'), note(source, title)]
                if exists:
                    notes.append(note(fid, old_title))
                client = Client()
                client.notes = lambda: notes
                with (patch.object(pipeline.native_note, 'upload') as upload,
                      patch.object(pipeline.native_note, 'verify') as verify,
                      patch.object(pipeline, 'render_pdf')):
                    self.assertEqual(pipeline.cycle(client, options(upload=True), ['workbuddy'],
                                                    notes=notes, report_status=False), 0)
                entry = pipeline.load(self.book)[key]
                self.assertEqual(entry['answer'], fid)
                self.assertTrue(entry['uploaded'])
                if exists:
                    verify.assert_called_once()
                    upload.assert_not_called()
                    self.assertEqual(entry['title'], old_title)
                else:
                    upload.assert_called_once()
                    self.assertEqual(upload.call_args.args[2:4], (fid, expected))
                    self.assertEqual(entry['title'], expected)

    def test_completed_current_image_is_migrated_without_processing_it_again(self):
        source, title = "source", "[生图调试] fixture"
        model = "gpt-image-2.5-flare"
        key, task, fid = pipeline.note_revision(self.account, source, title, "codex", {})
        pipeline.save(self.root / "input" / "codex" / task / "resources.json", {"signature": "fixture", "files": []})
        version = pipeline.image_version(title, "fixture", model, None)
        pipeline.save(self.book, {key: {"answer": fid, "title": title, "route": "codex", "task_id": task,
            "image_results": {"old": {"answer": "old", "generation_pending": True},
                              version: {"answer": "current", "uploaded": True}}}})
        with (patch.object(pipeline, "image_debug") as image, patch.object(pipeline.task_center, "process_requests", return_value=0)):
            for _ in range(2):
                pipeline.cycle(Client(), options(codex_image_debug=True, image_model=model, upload=True),
                               ["codex"], notes=[directory("codex"), note(source, title)], retry_after={})
            image.assert_not_called()
        entry = pipeline.load(self.book)[key]
        self.assertEqual(entry["image_version"], version)
        self.assertNotIn("attempts", entry)
        self.assertEqual(task_center.snapshot(self.root, self.account)["tasks"][0]["status"], "已回传")

    def test_expired_task_skips_backoff_continues_queue_and_can_be_recovered(self):
        first, second = note("one", "1 Previous"), note("two", "2 Next")
        key, task, fid = pipeline.note_revision(self.account, "one", first["fileName"], "deepseek", {})
        pipeline.save(self.book, {key: {"answer": fid, "title": first["fileName"], "route": "deepseek",
            "task_id": task, "deadline_at": time.time() - 1, "last_stage": "html_render"}})
        retries = {key: (time.monotonic() + 800, 900)}
        visited = []

        def download(client, source, path):
            visited.append(source)
            raise pipeline.CloudError("fixture ends at download")

        with patch.object(pipeline, "download", side_effect=download):
            notes = [directory("deepseek"), first, second]
            pipeline.cycle(Client(), options(), ["deepseek"], notes=notes, retry_after=retries)
            pipeline.cycle(Client(), options(), ["deepseek"], notes=notes, retry_after={})
            self.assertEqual(visited, ["two", "two"])
            snapshot = task_center.snapshot(self.root, self.account)
            timed_out = next(row for row in snapshot["tasks"] if row["id"] == task)
            self.assertEqual(timed_out["status"], "已跳过（超时）")
            self.assertEqual(timed_out["stage"], "渲染 HTML")
            pipeline.cycle(Client(), options(note_id=["one"], recovery_task_id=task), ["deepseek"], notes=notes)
            self.assertEqual(visited[-1], "one")
        self.assertNotIn("timed_out", pipeline.load(self.book)[key])

    def test_worker_lifetime_uses_remaining_task_time(self):
        start = time.monotonic()
        with task_deadline.scope(time.time() + 0.4):
            with self.assertRaises(task_deadline.Expired):
                task_deadline.run([sys.executable, "-c", "import time; time.sleep(10)"], timeout=30,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.assertLess(time.monotonic() - start, 6)

    def test_plot_is_cached_and_rejects_python_code(self):
        spec = {"x": [-4, 4], "y": [-4, 6], "curves": [{"expr": "1/(x-0.314)"},
            {"expr": "x^2", "domain": [0, 4], "ends": ["open", "closed"]}]}
        text = '```plot\n' + json.dumps(spec) + '\n```'
        first, checksums = plot_render.prepare(text, self.root)
        self.assertIn("![{figure:normal} 函数图 1", first)
        self.assertEqual(sum(checksums.values()), 1)
        with patch.object(plot_render, "draw") as draw:
            self.assertEqual(plot_render.prepare(text, self.root), (first, checksums))
            draw.assert_not_called()
        with self.assertRaisesRegex(ValueError, "草稿第 1 行"):
            plot_render.prepare(text.replace("x^2", "__import__('os').getcwd()"), self.root)
