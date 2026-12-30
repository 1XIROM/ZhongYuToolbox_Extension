import argparse
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import pipeline
from cloudnotes import CloudError


class RenderRepairTests(unittest.TestCase):
    def test_validator_feedback_selects_draft_errors(self):
        output = "[check] result\n  - 公式字体未内联\n  - 草稿有 102 个公式，成品只有 101 个渲染节点"
        self.assertEqual(pipeline.draft_diagnostics(output), "草稿有 102 个公式，成品只有 101 个渲染节点")
        self.assertFalse(pipeline.draft_diagnostics("[render] 中止：公式预渲染失败（browser closed）"))

    def test_diagnostic_and_original_are_sent_and_only_validated_draft_replaces_original(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            draft = root / 'answer.md'
            draft.write_text('original', encoding='utf-8')
            args = argparse.Namespace(ds_engine='harness')
            entry = {}
            diagnostic = 'draft has 102 formulas, rendered 101'

            def render(route, source, path, out):
                self.assertEqual(draft.read_text(encoding='utf-8'), 'original')
                if path == draft:
                    raise pipeline.DraftRenderError(diagnostic)
                self.assertEqual(path.read_text(encoding='utf-8'), 'fixed\n')

            with (patch.object(pipeline, 'render', side_effect=render),
                  patch.object(pipeline, 'run_harness', return_value='fixed') as harness):
                pipeline.render_with_repair('deepseek', args, root, draft, root / 'out.html', entry, lambda: None)
            payload = json.loads(harness.call_args.args[1].split('\n\n', 1)[1])
            self.assertEqual(payload, {'draft': 'original', 'error': pipeline.repair_diagnostic(pipeline.DraftRenderError(diagnostic))})
            self.assertEqual(harness.call_args.kwargs['permission'], 'read-only')
            self.assertEqual(draft.read_text(encoding='utf-8'), 'fixed\n')
            self.assertTrue(entry['render_repair']['validated'])

    def test_codex_repairs_the_exact_short_reply_without_changing_the_body(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            draft = root / 'answer.md'
            draft.write_text('已收到', encoding='utf-8')
            output = root / 'answer.html'
            fixed = '<!-- format: general -->\n# 回执\n\n## 回复\n\n已收到'
            entry = {}
            with (patch.object(pipeline, 'render', side_effect=[pipeline.DraftRenderError('没有 ## 标题'), None]) as render,
                  patch.object(pipeline, 'run_codex', return_value=fixed) as codex):
                pipeline.render_with_repair('codex', argparse.Namespace(), root, draft, output, entry, lambda: None)
            payload = json.loads(codex.call_args.args[1].split('\n\n', 1)[1])
            self.assertEqual(payload, {'draft': '已收到', 'error': pipeline.repair_diagnostic(pipeline.DraftRenderError('没有 ## 标题'))})
            self.assertEqual(codex.call_args.args[2], [])
            self.assertEqual(render.call_args.args[2], draft.with_suffix('.repair.md'))
            self.assertEqual(draft.read_text(encoding='utf-8'), fixed + '\n')
            self.assertTrue(entry['render_repair']['validated'])

    def test_missing_geometry_figure_requests_original_model_repair(self):
        original = '# 数学\n## 椭圆焦点弦\n正文。\n'
        fixed = original + '```diagram\n{}\n```\n'
        for route, runner in [('codex', 'run_codex'), ('deepseek', 'run_harness')]:
            with self.subTest(route=route), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                draft = root / 'answer.md'
                draft.write_text(original, encoding='utf-8')
                entry = {}
                with (patch.object(pipeline, 'render') as render,
                      patch.object(pipeline, runner, return_value=fixed) as model):
                    pipeline.render_with_repair(route, argparse.Namespace(ds_engine='harness'), root,
                                                draft, root / 'answer.html', entry, lambda: None)
                render.assert_called_once()
                model.assert_called_once()
                self.assertIn('Diagram missing', model.call_args.args[1])
                self.assertIn('ellipse_intersection', model.call_args.args[1])
                self.assertEqual(draft.read_text(encoding='utf-8'), fixed)
                self.assertTrue(entry['render_repair']['validated'])

    def test_failed_candidates_are_bounded_and_infrastructure_failure_is_not_sent(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            draft = root / 'answer.md'
            draft.write_text('original', encoding='utf-8')
            args = argparse.Namespace(ds_engine='harness')
            entry = {}

            def attempt():
                pipeline.render_with_repair('deepseek', args, root, draft, root / 'out.html', entry, lambda: None)

            with (patch.object(pipeline, 'render', side_effect=pipeline.DraftRenderError('invalid draft')),
                  patch.object(pipeline, 'run_harness', side_effect=['first', 'second']) as harness):
                for _ in range(3):
                    with self.assertRaises(CloudError):
                        attempt()
                self.assertEqual(harness.call_count, 2)
                self.assertIn('first', harness.call_args.args[1])
                self.assertEqual(draft.read_text(encoding='utf-8'), 'original')
            with (patch.object(pipeline, 'render', side_effect=CloudError('Chromium unavailable')),
                  patch.object(pipeline, 'run_harness') as harness):
                with self.assertRaises(CloudError):
                    attempt()
                harness.assert_not_called()


class AnswerWorkerTests(unittest.TestCase):
    def test_blocked_task_does_not_delay_independent_jobs_and_siblings_wait(self):
        routes = ['deepseek', 'codex']
        client = argparse.Namespace(uid='fixture', origin='https://fixture.invalid')
        args = argparse.Namespace(note_id=[], limit=None, run=True, upload=False, codex_image_debug=False)
        notes = [dict(fileId=route, parentId='0', type=0, fileName=pipeline.FOLDERS[route]) for route in routes]
        for source, parent, title in [('first', 'deepseek', '4.2 First'), ('next', 'deepseek', '4.10 Next'),
                                      ('other', 'deepseek', '5 Other'), ('codex-note', 'codex', '4.1 Independent')]:
            notes.append(dict(fileId=source, parentId=parent, type=12, fileName=title))
        calls = []
        release = threading.Event()
        done = {key: threading.Event() for key in ('first', 'next', 'other', 'codex-note')}

        def cycle(client, args, routes, **kwargs):
            source, = args.note_id
            calls.append(source)
            if source == 'first':
                release.wait(3)
            done[source].set()
            return 0

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with (patch.object(pipeline, 'ROOT', root), patch.object(pipeline, 'STATE', root),
                  patch.object(pipeline, 'cycle', side_effect=cycle)):
                workers = pipeline.AnswerWorkers(client, args, routes, threading.Event(), {})
                try:
                    workers.start_ready(notes)
                    self.assertTrue(done['other'].wait(2))
                    self.assertTrue(done['codex-note'].wait(2))
                    workers.start_ready(notes)
                    self.assertNotIn('next', calls)
                    self.assertFalse(done['first'].is_set())
                    first = next(future for future, (_, key, _) in workers.active.items() if key == 'first')
                    release.set()
                    first.result(timeout=2)
                    workers.start_ready(notes)
                    self.assertTrue(done['next'].wait(2))
                    workers.start_ready(notes)
                    self.assertCountEqual(calls, done)
                finally:
                    release.set()
                    workers.close()

    def test_parallel_run_preserves_both_ledger_entries(self):
        from test_task_deadline_and_plots import Client, directory, note, options

        notes = [directory('deepseek'), note('one', '1 First'), note('two', '2 Second')]
        barrier = threading.Barrier(2, timeout=3)
        client = Client()
        client.notes = lambda: notes

        def make_draft(route, args, title, files, draft, entry, persist, **kwargs):
            barrier.wait()
            draft.parent.mkdir(parents=True, exist_ok=True)
            draft.write_text('# Fixture', encoding='utf-8')

        def render(route, args, folder, draft, html, entry, persist):
            html.parent.mkdir(parents=True, exist_ok=True)
            html.write_text('<html></html>', encoding='utf-8')

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with (patch.object(pipeline, 'ROOT', root), patch.object(pipeline, 'STATE', root),
                  patch.object(pipeline, 'download', return_value=[]),
                  patch.object(pipeline, 'make_draft', side_effect=make_draft),
                  patch.object(pipeline, 'render_with_repair', side_effect=render)):
                self.assertEqual(pipeline.run_parallel(client, options(), ['deepseek']), 0)
            account = pipeline.digest(client.origin, client.uid)
            book = pipeline.load(root / (account + '.json'))
            self.assertEqual({entry['source_id'] for entry in book.values()}, {'one', 'two'})
            self.assertEqual(len(list((root / 'output/deepseek').glob('*.html'))), 2)


class WorkBuddyRevisionTests(unittest.TestCase):
    def test_title_change_queues_a_new_task_and_filters_stale_delivery(self):
        from test_task_deadline_and_plots import Client, directory, note, options

        account = pipeline.digest(Client.origin, Client.uid)
        previous = dict(source_title='4 原题', route='workbuddy', uploaded=True,
                        answer=pipeline.answer_id(account, 'one'))
        notes = [directory('workbuddy'), note('one', '4 新题'), note('two', '4 新题')]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pipeline.save(root / (account + '.json'), {'one': previous})
            with patch.object(pipeline, 'STATE', root), patch.object(pipeline, 'ROOT', root):
                old_id = pipeline.note_revision(account, 'one', '4 原题', 'workbuddy', {'one': previous})[1]
                current = pipeline.workbuddy_task_ids(account, notes)
                self.assertEqual(len(current), 2)
                self.assertNotIn(old_id, current)
                self.assertEqual(len(pipeline.ready_tasks(Client(), options(upload=True), ['workbuddy'], notes, {},
                                                          watch_mode=True)), 2)
                self.assertEqual(pipeline.workbuddy_task_ids(account, notes, ['one']),
                                 {pipeline.note_revision(account, 'one', '4 新题', 'workbuddy', {'one': previous})[1]})
                queue = root / 'workbuddy-ready' / account
                queue.mkdir(parents=True)
                (queue / (old_id + '.md')).write_text('stale', encoding='utf-8')
                with patch.object(pipeline.workbuddy, 'desktop_adapter') as desktop:
                    pipeline.workbuddy_scan(account, eligible=lambda: current)()
                    desktop.assert_not_called()
