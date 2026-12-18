import argparse, base64, io, json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import debug_image
import pipeline
import question_context as q
from cloudnotes import CloudError


class FeatureTests(unittest.TestCase):
    def test_codex_image_request_accepts_only_the_control_record(self):
        self.assertEqual(pipeline.requested_image('CODEX_IMAGE_REQUEST "white background"\n'), 'white background')
        self.assertIsNone(pipeline.requested_image('**答案**：图中是白色背景。'))
        for invalid in ('CODEX_IMAGE_REQUEST ""', 'CODEX_IMAGE_REQUEST {"model":"other"}',
                        'CODEX_IMAGE_REQUEST "white background"\nextra response'):
            with self.assertRaises(CloudError):
                pipeline.requested_image(invalid)

    def test_titles_use_bounded_overviews_without_trailing_ellipsis(self):
        summary = "甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥乾坤天地"
        draft = f"<!-- summary: {summary} -->\n## 题目"
        self.assertEqual(q.result_title("67", draft, distinguish=True), "67 答·" + summary[:14])
        self.assertEqual(q.result_title("67", draft), "67 " + summary[:24])
        for ending in ("…", "……", "..."):
            self.assertEqual(q.result_title("原题" + ending, "<!-- summary: 结论" + ending + " -->"), "原题 结论")

    def test_image_caption_keeps_content_and_math_without_draft_formatting(self):
        markdown = (
            "<!-- summary: 隐藏概述 -->\n# 示意图\n\n> **重点**和_说明_\n"
            "- [示意](https://example.invalid/p) 与 :blue[术语]\n"
            "1. 算式 $x*y=4$\n\n```text\n`A`\n```\n"
        )
        content = "示意图\n\n重点和说明\n示意 与 术语\n算式 $x*y=4$\n\nA"
        self.assertEqual(pipeline.clean_image_caption(markdown), content)
        self.assertEqual(pipeline.clean_image_caption(content), content)

    def test_context_order_and_isolation(self):
        self.assertEqual(sorted(map(q.number, ('4.10 Next', '4.2 Middle', '4 Root'))), [(4,), (4, 2), (4, 10)])
        records = {item: {} for item in ('root', 'other')}
        draft = '<!-- summary: 取 x = 7。 -->\n## 题设\n给定 x = 7。\n**答案**：取 x = 7。\n**解析**\n故 $x=7$。'
        q.remember(records['root'], 'folder1', '4 标题', draft)
        q.remember(records['other'], 'folder2', '4 其他', draft)
        ledger = json.loads(json.dumps(records))
        self.assertIn('取 x = 7', q.context(ledger, 'follow', 'folder1', '4.2 标题'))
        self.assertNotIn('其他', q.context(ledger, 'follow', 'folder1', '4.2 标题'))
        self.assertEqual(q.result_title('4 标题', draft), '4 取 x = 7。')

    def test_renamed_note_downloads_again_and_loads_general_context(self):
        class Client:
            origin = 'test'
            uid = 'user'

        folder = {'fileId': 'parent', 'fileName': 'DeepSeek Harness', 'parentId': '0', 'type': '0'}
        first = {'fileId': 'first', 'fileName': '3', 'parentId': 'parent', 'type': '12'}
        follow = dict(first, fileId='follow', fileName='FA 3.3 续问')
        options = argparse.Namespace(note_id=None, run=True, upload=False, limit=None,
                                     screenshot=False, ds_engine='harness', ds_full_access=False,
                                     codex_image_debug=False)

        def answer(route, args, title, images, draft, record, persist, *, account, context, attachment_dir):
            draft.parent.mkdir(parents=True, exist_ok=True)
            draft.write_text('<!-- format: general -->\n# 历史\n## 记录\n此前答案是四十二。', encoding='utf8')
            if title in ('FA 3.3 续问', 'FA 3.4 续问'):
                self.assertIn('此前答案是四十二', context)

        def render(route, source, draft, html):
            html.parent.mkdir(parents=True, exist_ok=True)
            html.write_text('<html></html>', encoding='utf8')

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (patch.object(pipeline, 'ROOT', root), patch.object(pipeline, 'STATE', root / 'state'),
                  patch.object(pipeline, 'download', return_value=[]) as download,
                  patch.object(pipeline, 'make_draft', side_effect=answer),
                  patch.object(pipeline, 'render', side_effect=render)):
                def scan(note):
                    self.assertEqual(pipeline.cycle(Client(), options, ['deepseek'], notes=[folder, first, note]), 0)

                scan(follow)
                self.assertEqual(download.call_count, 2)
                scan(dict(follow, updateTimeStamp=12))
                self.assertEqual(download.call_count, 2)
                scan(dict(follow, fileName='FA 3.4 续问'))
                self.assertEqual(download.call_count, 3)
                scan(follow)
                self.assertEqual(download.call_count, 3)
                scan(dict(follow, fileId='copy'))
                self.assertEqual(download.call_count, 4)
                self.assertNotEqual(download.call_args_list[1].args[2], download.call_args_list[2].args[2])

    def test_image_generation_and_upload_resume(self):
        bytes_out = io.BytesIO()
        Image.new('RGB', (160, 80), 'red').save(bytes_out, 'PNG')
        result = {"data": [{"b64_json": base64.b64encode(bytes_out.getvalue()).decode()}],
                  "usage": {"output_tokens": 11, "unrelated": "never logged"}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src = root / 'input'
            src.mkdir()
            pipeline.save(src / 'resources.json', {'signature': 'fixture'})
            args = argparse.Namespace(upload=True, run=True, image_model='gpt-image-2.5-flare')
            entry = {}
            note = {'fileId': 'source', 'fileName': '[生图调试] Fixture'}
            with (patch.object(pipeline, 'ROOT', root), patch.object(pipeline, 'download', return_value=[]),
                  patch.object(pipeline, 'prompt_section', return_value='Return an image prompt'),
                  patch.object(pipeline, 'run_codex', return_value='one red rectangle') as codex,
                  patch.object(debug_image, 'api', side_effect=[{'data': [{'id': args.image_model}]}, result]) as api,
                  patch.object(pipeline, 'publish_image', side_effect=[CloudError('POST: HTTP 500', 500), None]) as upload):
                for attempt in range(2):
                    if attempt == 0:
                        with self.assertRaises(CloudError):
                            pipeline.image_debug(None, args, note, 'acc', 'parent', src, 'suffix', entry, lambda: None)
                    else:
                        pipeline.image_debug(None, args, note, 'acc', 'parent', src, 'suffix', entry, lambda: None)
                self.assertEqual(api.call_count, 2)
                self.assertEqual(codex.call_count, 1)
                self.assertEqual(upload.call_args_list[0].args[5], upload.call_args_list[1].args[5])
                self.assertTrue(upload.call_args.args[5].is_file())
            events = [json.loads(line) for log in root.glob('logs/*/*.jsonl') for line in log.read_text().splitlines()]
            self.assertEqual([e['ok'] for e in events if e['stage'] == 'task' and 'ok' in e], [False, True])
            self.assertNotIn('never logged', json.dumps(events))

    def test_printable_web_sources(self):
        value = pipeline.printable_sources('[python.org](https://www.python.org/downloads/) <https://python.org>')
        self.assertIn('www.python.org/downloads/', value)
        self.assertNotIn('https://', value)
        self.assertNotIn('](', value)

    def test_screenshot_baseline_and_retry(self):
        class Client:
            origin = 'test'
            uid = 'user'

        folder = {'fileId': 'parent', 'fileName': '截屏', 'parentId': '0', 'type': '0'}
        baseline = {'fileId': 'previous', 'fileName': 'Previous', 'parentId': 'parent', 'type': '12'}
        fresh = dict(baseline, fileId='fresh', fileName='Fresh')

        def published(client, route, source, parent, record, path, persist):
            self.assertEqual(source, 'fresh')
            self.assertTrue(path.exists())
            self.assertRegex(record['title'], r"^（\d{2}-\d{2} \d{2}:\d{2}:\d{2}）截屏$")
            record['uploaded'] = True
            persist()

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            opts = argparse.Namespace(note_id=None, watch=10)
            with (patch.object(pipeline, 'ROOT', root), patch.object(pipeline, 'STATE', root / 'state'),
                  patch.object(pipeline.desktop_capture, 'capture', return_value=Image.new('RGB', (40, 40), 'blue')) as capture,
                  patch.object(pipeline, 'publish_image', side_effect=CloudError('POST: HTTP 500', 500))):
                pipeline.screenshot_cycle(Client(), opts, [folder, baseline], {})
                pipeline.screenshot_cycle(Client(), opts, [folder, baseline, fresh], {})
                with patch.object(pipeline, 'publish_image', side_effect=published) as retry:
                    pipeline.screenshot_cycle(Client(), opts, [folder, baseline, fresh], {})
                    out = retry.call_args.args[4]['answer']
                    pipeline.screenshot_cycle(Client(), opts, [folder, baseline, fresh, dict(fresh, fileId=out)], {})
                    self.assertEqual(retry.call_count, 1)
                self.assertEqual(capture.call_count, 1)


if __name__ == '__main__':
    unittest.main()
