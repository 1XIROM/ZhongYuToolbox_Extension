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
        self.assertIn("![函数图 1", first)
        self.assertEqual(sum(checksums.values()), 1)
        with patch.object(plot_render, "draw") as draw:
            self.assertEqual(plot_render.prepare(text, self.root), (first, checksums))
            draw.assert_not_called()
        with self.assertRaisesRegex(ValueError, "草稿第 1 行"):
            plot_render.prepare(text.replace("x^2", "__import__('os').getcwd()"), self.root)
