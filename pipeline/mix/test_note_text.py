import argparse
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import pipeline


def varint(value):
    result = bytearray()
    while value > 127:
        result.append(128 | (value & 127))
        value >>= 7
    return bytes(result) + bytes([value])


def field(number, value):
    if isinstance(value, int):
        return varint(number << 3) + varint(value)
    return varint((number << 3) | 2) + varint(len(value)) + value


def snapshot(*children):
    return field(2, b"".join(field(5, child) for child in children))


class NativeTextTests(unittest.TestCase):
    def test_download_selects_images_and_preserves_native_text(self):
        question = "解方程 x + 3 = 7。\n请写出两步。"
        text_node = field(2, 5) + field(10, question.encode())
        external = field(2, 5) + field(6, b"source_text.bin") + field(7, 1)
        png = io.BytesIO()
        Image.new("RGB", (2, 2)).save(png, "PNG")
        items = {
            "p0/snapshot.bin": (1, snapshot(text_node + field(6, b"missing_text.bin"))),
            "p0/screenshot.png": (2, png.getvalue()),
            "p1/snapshot.bin": (1, snapshot(external, field(2, 3))),
            "p1/source_text.bin": (1, field(1, field(1, b"skip")) + field(1, field(1, b"note"))),
            "p1/screenshot.png": (2, png.getvalue()),
            "p2/snapshot.bin": (1, b"\x12\x05"),
            "p2/screenshot.png": (2, png.getvalue()),
            "p3/snapshot.bin": (1, snapshot(text_node)),
            "p3/original.png": (0, png.getvalue()),
            "p3/screenshot.png": (2, png.getvalue()),
        }
        rows = [dict(id=key, pageIndex=int(key[1]), resourceType=kind, ossImageUrl=key,
                     md5=pipeline.native_note.md5(data)) for key, (kind, data) in items.items()]
        client = argparse.Namespace(resources=lambda _: rows)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with (patch.object(pipeline, "oss_url", side_effect=lambda value: value),
                  patch.object(pipeline, "request", side_effect=lambda url, **kwargs: items[url][1]) as request):
                files = pipeline.download(client, "note", root, strict=True)
                self.assertEqual(len(files), 4)
                called = [call.args[0] for call in request.call_args_list]
                self.assertEqual(set(called), set(items) - {"p0/screenshot.png"})
                self.assertEqual(pipeline.download(client, "note", root, strict=True), files)
                self.assertEqual(request.call_count, len(called))
            manifest = pipeline.load(root / "resources.json")
            self.assertEqual(manifest["native_text"], [{"page": 1, "text": [question]},
                                                       {"page": 2, "text": ["note"]},
                                                       {"page": 4, "text": [question]}])
            self.assertEqual(manifest["text_only_pages"], [0])

    def test_text_only_prompt_reaches_all_three_routes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "prompts").mkdir()
            for name in ("Codex.md", "DeepSeek.md", "Schoolwork.md", "FixedSafety.md", "FixedAttachments.md"):
                source = Path(pipeline.__file__).parent / "prompts" / name
                (root / "prompts" / name).write_bytes(source.read_bytes())
            question = "请说明为什么春天的白昼逐渐变长。"
            pipeline.save(root / "resources.json", {
                "native_text": [{"page": 1, "text": [question]}], "files": [],
                "attachment_schema": 1, "attachments": [], "expected_count": 0,
            })
            destination = root / "draft.md"
            args = argparse.Namespace(codex_model=None, codex_profile=None, codex_oss=False,
                                      codex_live_search=False, codex_image_debug=False,
                                      ds_engine="harness", ds_full_access=False)

            def codex_worker(command, **kwargs):
                self.assertIn(question, kwargs["prompt"])
                self.assertNotIn("-i", command)
                destination.with_suffix(".last.txt").write_text("answer", encoding="utf-8")
                return argparse.Namespace(returncode=0, stdout=b"", stderr=b"")

            with (patch.object(pipeline, "program", return_value="codex"),
                  patch.object(pipeline.model_config, "text_config", return_value={}),
                  patch.object(pipeline, "run_metered", side_effect=codex_worker)):
                pipeline.make_draft("codex", args, "7", [], destination, {}, lambda: None, attachment_dir=root)
            with patch.object(pipeline, "run_harness", return_value="answer") as harness:
                pipeline.make_draft("deepseek", args, "7", [], destination, {}, lambda: None, attachment_dir=root)
                self.assertIn(question, harness.call_args.args[1])
            with patch.object(pipeline, "STATE", root / "state"):
                pipeline.make_draft("workbuddy", args, "7", [], destination, {}, None,
                                    account="test", attachment_dir=root)
            message = (root / "state/workbuddy-ready/test/draft.md").read_text(encoding="utf-8")
            self.assertIn(question, message)
            self.assertIn("本轮图片：无", message)
