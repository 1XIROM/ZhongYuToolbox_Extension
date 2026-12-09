import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from concurrent.futures import Future
from unittest.mock import patch

from PIL import Image

import pipeline
import task_log
from cloudnotes import CloudError


class RecentFixTests(unittest.TestCase):
    def test_fa_candidate_gate_uses_live_result_ids(self):
        account = "account"
        source = {"fileId": "source-1", "parentId": "folder-1", "type": "12",
                  "fileName": "FA 2 test", "isPrivate": True}
        result_id = pipeline.answer_id(account, "source-1")
        output = {"fileId": result_id, "parentId": "folder-1", "type": "12",
                  "fileName": "already an answer", "isPrivate": True}
        known = pipeline.result_ids(account, [source, output], {})
        # The source is not mistaken for its own result, but the existing output is excluded.
        self.assertIn(result_id, known)
        self.assertEqual(list(pipeline.candidates([source], {"deepseek": "folder-1"}, known)),
                         [("deepseek", source)])
        self.assertEqual(list(pipeline.candidates([output], {"deepseek": "folder-1"}, known)), [])

    def test_resource_validation_diagnostics_are_route_independent_and_redacted(self):
        png = b"\x89PNG\r\n\x1a\nfixture"
        for route in ("workbuddy", "deepseek", "codex"):
            with self.subTest(route=route), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                note_dir = root / "input" / route
                log = root / "logs" / route / "task.jsonl"
                bad = {"id": "resource-1", "pageIndex": 3, "resourceType": "0",
                       "ossImageUrl": "https://example.aliyuncs.com/signed-secret", "md5": "0" * 32}
                client = type("Client", (), {"resources": lambda self, fid: [bad]})()
                with (patch.object(pipeline, "request", return_value=png),
                      patch.object(pipeline, "oss_url", return_value="https://example.aliyuncs.com/object"),
                      task_log.task_log(log, "task", 1)):
                    with self.assertRaisesRegex(CloudError, "checksum"):
                        pipeline.download(client, "source", note_dir)
                rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
                failed = [row for row in rows if row.get("stage") == "resource_validation" and row.get("ok") is False]
                self.assertEqual(len(failed), 1)
                self.assertEqual(failed[0]["diagnostic"], "resource_checksum_mismatch")
                self.assertEqual(failed[0]["resource_index"], 0)
                self.assertNotIn("signed-secret", log.read_text(encoding="utf-8"))

    def test_unsupported_resource_format_is_reported_without_logging_content(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            data = b"not-an-image-secret-payload"
            row = {"id": "resource", "pageIndex": 1, "resourceType": "0",
                   "ossImageUrl": "https://example.aliyuncs.com/private", "md5": hashlib.md5(data).hexdigest()}
            client = type("Client", (), {"resources": lambda self, fid: [row]})()
            log = root / "task.jsonl"
            with (patch.object(pipeline, "request", return_value=data),
                  patch.object(pipeline, "oss_url", return_value="https://example.aliyuncs.com/object"),
                  task_log.task_log(log, "task", 1)):
                self.assertEqual(pipeline.download(client, "source", root / "input"), [])
            text = log.read_text(encoding="utf-8")
            self.assertIn("unsupported_image_format", text)
            self.assertNotIn(data.decode(), text)
            self.assertNotIn("private", text)

    def test_unexpected_worker_error_isolated(self):
        future = Future()
        future.set_exception(NameError("fixture"))
        worker = pipeline.AnswerWorkers(None, type("Args", (), {"limit": None})(),
                                        ["codex"], threading.Event())
        worker.active[future] = ("codex", "source", None)
        worker.stopped.set()
        try:
            worker.start_ready([])
            self.assertTrue(worker.failed)
            self.assertNotIn(future, worker.active)
        finally:
            worker.close()

    def test_new_and_legacy_image_result_titles_use_number_and_overview(self):
        caption = "<!-- format: general -->\n<!-- summary: Motion sketch overview -->\n# Caption\n"
        self.assertEqual(pipeline.image_result_title("14.1 [image]", caption), "14.1 Motion sketch overview")
        self.assertEqual(pipeline.image_result_title("Drawing practice", caption),
                         "Drawing practice Motion sketch overview")
        legacy_prefix = "[\u751f\u56fe\u7ed3\u679c abc] 14.1"
        self.assertTrue(pipeline.image_legacy_title(legacy_prefix))
        self.assertFalse(pipeline.image_legacy_title("14.1 Motion sketch overview"))

    def test_legacy_image_title_migration_updates_only_metadata(self):
        marker = "[" + "\u751f\u56fe\u7ed3\u679c" + " abc]"
        old = {"fileId": "image-id", "parentId": "folder", "type": "12",
               "fileName": marker + " 14.1", "isPrivate": True}
        source = {"fileId": "source", "parentId": "folder", "type": "12",
                  "fileName": "14.1 " + pipeline.debug_image.MARKER, "isPrivate": True}

        class Client:
            def __init__(self):
                self.note = dict(old)
                self.updated = []
            def notes(self):
                return [source, self.note]
            def notes_api(self, path, payload):
                self.updated.append((path, payload))
                self.note = dict(payload)

        client = Client()
        result = {"answer": "image-id", "title": "14.1 Motion sketch overview", "checksums": {}}
        with (patch.object(pipeline, "folder_ids", return_value={"codex": "folder"}),
              patch.object(pipeline, "private", return_value=True),
              patch.object(pipeline.native_note, "verify") as verify,
              patch.object(pipeline.native_note, "upload_image") as upload):
            pipeline.publish_image(client, "codex", "source", "folder", result,
                                   Path("image.png"), lambda: None, allow_title_update=True)
        self.assertEqual(client.updated[0][0], "Notes/AddOrUpdate")
        self.assertEqual(client.note["fileName"], result["title"])
        upload.assert_not_called()
        verify.assert_called_once()
        self.assertTrue(result["uploaded"])


if __name__ == "__main__":
    unittest.main()
