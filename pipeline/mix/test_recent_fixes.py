import argparse
import io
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

    def test_codex_manifest_accounts_for_all_images_and_blocks_missing_arguments(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            png = io.BytesIO()
            Image.new("RGB", (12, 12), "red").save(png, "PNG")
            data = png.getvalue()
            rows = [dict(id=str(i), pageIndex=page, resourceType=kind, ossImageUrl="secret",
                         md5=hashlib.md5(data).hexdigest())
                    for i, (kind, page) in enumerate((("2", 0), ("0", 1), ("1", 1), ("0", 0)))]
            client = type("Client", (), {"resources": lambda self, fid: rows})()
            # A legacy cache is not evidence that all cloud images were fetched.
            path = folder / "resources.json"
            pipeline.save(path, {"signature": "legacy", "files": []})
            with (patch.object(pipeline, "request", return_value=data) as fetch,
                  patch.object(pipeline, "oss_url", return_value="fixture")):
                files = pipeline.download(client, "source", folder, strict=True)
                self.assertEqual(fetch.call_count, 3)
                self.assertEqual(pipeline.download(client, "source", folder, strict=True), files)
                self.assertEqual(fetch.call_count, 3)
            manifest = pipeline.load(path)
            self.assertEqual(manifest["expected_count"], 3)
            self.assertEqual([(row["page"], row["kind"]) for row in manifest["attachments"]],
                             [(0, "2"), (0, "0"), (1, "0")])
            self.assertNotIn("secret", path.read_text(encoding="utf8"))
            args = argparse.Namespace(codex_model=None, codex_profile=None, codex_oss=False, codex_live_search=False)
            destination = folder / "draft.md"
            with patch.object(pipeline, "run_metered") as launched:
                with self.assertRaisesRegex(CloudError, "Page 2, cloud resource #3"):
                    pipeline.run_codex(args, "fixture", files[:-1], destination, folder, {}, lambda: None,
                                       attachment_dir=folder)
                files[0].write_bytes(b"0" * len(data))
                with self.assertRaisesRegex(CloudError, "changed contents"):
                    pipeline.run_codex(args, "fixture", files, destination, folder, {}, lambda: None,
                                       attachment_dir=folder)
                launched.assert_not_called()
            files[0].write_bytes(data)

            def run(cmd, **kw):
                self.assertEqual([cmd[i + 1] for i, arg in enumerate(cmd) if arg == "-i"], [str(p) for p in files])
                self.assertIn("read-only", cmd)
                self.assertIn("3 image(s)", kw["prompt"])
                self.assertIn("Page 2, original", kw["prompt"])
                self.assertIn("Do not list directories", kw["prompt"])
                destination.with_suffix(".last.txt").write_text("answer", encoding="utf8")
                return argparse.Namespace(returncode=0, stdout=b"", stderr=b"")

            with (patch.object(pipeline, "program", return_value="codex"),
                  patch.object(pipeline.model_config, "text_config", return_value={}),
                  patch.object(pipeline, "run_metered", side_effect=run)):
                self.assertEqual(pipeline.run_codex(args, "fixture", files, destination, folder, {}, lambda: None,
                                                    attachment_dir=folder), "answer")

    def test_codex_download_missing_or_invalid_images_fails_closed(self):
        for url, data, code in ((None, b"", "attachment_missing_url"),
                                ("fixture", b"broken", "unsupported_image_format"),
                                ("fixture", b"\x89PNG\r\n\x1a\nbroken", "attachment_decode_failed")):
            with self.subTest(code=code), tempfile.TemporaryDirectory() as td:
                folder = Path(td)
                rows = [dict(id="noisy", pageIndex=2, resourceType="0", ossImageUrl=url)]
                client = type("Client", (), {"resources": lambda self, fid: rows})()
                with (patch.object(pipeline, "request", return_value=data),
                      patch.object(pipeline, "oss_url", return_value="fixture"),
                      self.assertRaisesRegex(CloudError, "Page 3, cloud resource #1") as caught):
                    pipeline.download(client, "source", folder, strict=True)
                self.assertEqual(caught.exception.diagnostic, code)
                self.assertFalse((folder / "resources.json").exists())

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
