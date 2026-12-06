import json
import tempfile
import unittest
from pathlib import Path
import task_center
import task_log as structured_task_log

ACCOUNT = 'a' * 64


class TaskCenterTests(unittest.TestCase):
    def test_snapshot_is_sanitized_and_classifies_active_completed_failed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = {
                'src1': {'route': 'codex', 'task_id': '1' * 20, 'title': '4.1 正常标题'},
                'src2': {'route': 'deepseek', 'task_id': '2' * 20, 'title': '5 标题', 'uploaded': True,
                         'api_key': 'never-return'},
            }
            (root / 'state').mkdir()
            (root / 'state' / (ACCOUNT + '.json')).write_text(json.dumps(ledger), encoding='utf-8')
            for route, task, events in (
                ('codex', '1' * 20, [{'stage': 'html_render', 'event': 'start', 'time': '2026-12-05T10:00:00Z'}]),
                ('deepseek', '2' * 20, [{'stage': 'task', 'ok': True, 'time': '2026-12-05T10:01:00Z'}]),
            ):
                folder = root / 'logs' / route
                folder.mkdir(parents=True)
                (folder / (task + '.jsonl')).write_text('\n'.join(json.dumps(e) for e in events), encoding='utf-8')
            result = task_center.snapshot(root, ACCOUNT, now=1790000000)
            self.assertEqual(result['counts']['processing'], 1)
            self.assertEqual(result['counts']['uploaded'], 1)
            self.assertNotIn('never-return', json.dumps(result))
            report = task_center.report_html(result)
        self.assertRegex(report, r'<!doctype html><html[^>]*><head>')
        self.assertIn('</head><body>', report)
        self.assertIn('</body></html>', report)
        self.assertIn('任务状态', report)

    def test_request_folder_is_unique(self):
        notes = [
            {'fileId': 'folder', 'fileName': '任务中心', 'parentId': '0', 'type': '0'},
        ]
        self.assertEqual(task_center.command_folder(notes), 'folder')
        self.assertIsNone(task_center.command_folder(notes + [dict(notes[0], fileId='folder2')]))

    def test_new_notes_trigger_once_and_existing_notes_or_reports_do_not(self):
        notes = [{'fileId': 'folder', 'fileName': '任务中心', 'parentId': '0', 'type': '0'}]

        def note(fid, title='同名', kind='12', parent='folder', **flags):
            return {'fileId': fid, 'fileName': title, 'parentId': parent, 'type': kind, **flags}

        class Client:
            def notes(self):
                return list(notes)

        def render(html, pdf):
            pdf.write_bytes(b'%PDF-fixture')

        uploads = []

        def upload(client, pdf, fid, title, parent, created, checkpoint):
            self.assertEqual(parent, 'folder')
            uploads.append(fid)
            notes.append(note(fid, title))

        def verify(client, fid, expected=None, *, read_bytes=False):
            self.assertTrue(read_bytes)

        with tempfile.TemporaryDirectory() as tmp:
            client = Client()
            root = Path(tmp)
            common = dict(render_pdf=render, upload_pdf=upload, verify=verify, task_log=structured_task_log.task_log)

            notes.append(note('existing', '查看状态'))
            self.assertEqual(task_center.process_requests(client, client.notes(), ACCOUNT, root, **common), 0)
            self.assertEqual(uploads, [])

            remote_report = task_center._result_id(ACCOUNT, 'existing')
            notes.extend([note('new-1', kind='1'), note('new-1', kind='1'), note('new-2'),
                          note('report-like-title', '（12-05 19:25:58）任务状态'),
                          note(remote_report), note('nested', parent='subfolder'),
                          note('subfolder', kind='0'), note('shared', shared=True),
                          note('recycled', isRecycleBin=True)])
            self.assertEqual(task_center.process_requests(client, client.notes(), ACCOUNT, root, **common), 0)
            expected = [task_center._result_id(ACCOUNT, source)
                        for source in ('new-1', 'new-2', 'report-like-title')]
            self.assertEqual(uploads, expected)

            # Rename a source and then remove another source from the cloud list. The report IDs
            # still match the ledger even when the originals are renamed or no longer visible.
            notes[2]['fileName'] = '已改名'
            notes[:] = [row for row in notes if row['fileId'] not in ('new-2', 'existing')]
            self.assertEqual(task_center.process_requests(Client(), client.notes(), ACCOUNT, root, **common), 0)
            self.assertEqual(uploads, expected)
            ledger = task_center._load_state(root / 'state' / (ACCOUNT + '-task-center.json'))
            self.assertEqual(set(ledger), {'new-1', 'new-2', 'report-like-title'})

    def test_status_request_is_idempotent_and_reuses_cached_render_on_retry(self):
        class Client:
            uid = 'fixture'
            origin = 'https://school.example'
            def notes(self): return list(notes)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            notes = [
                {'fileId': 'folder', 'fileName': '任务中心', 'parentId': '0', 'type': '0'},
                {'fileId': 'req', 'fileName': '查看状态', 'parentId': 'folder', 'type': '12'},
            ]
            renders, uploads, verifications = [], [], []
            def render(html, pdf):
                renders.append(html)
                pdf.write_bytes(b'%PDF-fixture')
            def upload(client, pdf, fid, title, parent, created, checkpoint):
                uploads.append((fid, pdf.read_bytes()))
                if len(uploads) == 1:
                    raise OSError('fixture upload failure')
                checkpoint({'resource': 'checksum'})
                notes.append({'fileId': fid, 'fileName': title, 'parentId': parent, 'type': '12'})
            def verify(client, fid, expected=None, *, read_bytes=False): verifications.append((fid, read_bytes))
            common = dict(render_pdf=render, upload_pdf=upload, verify=verify,
                          task_log=structured_task_log.task_log, task_log_write=structured_task_log.write)
            self.assertEqual(task_center.process_requests(Client(), notes[:1], ACCOUNT, root,
                                                         now=1789999990, **common), 0)
            self.assertEqual(task_center.process_requests(Client(), notes, ACCOUNT, root, now=1790000000, **common), 1)
            self.assertEqual(task_center.process_requests(Client(), notes, ACCOUNT, root, now=1790000100, **common), 0)
            self.assertEqual(len(renders), 1)
            self.assertEqual(len(uploads), 2)
            self.assertEqual(uploads[0], uploads[1])
            self.assertTrue(verifications)
            state = json.loads((root / 'state' / (ACCOUNT + '-task-center.json')).read_text(encoding='utf-8'))
            self.assertTrue(state['req']['uploaded'])
            self.assertEqual(state['req']['retry_seconds'], 60)


    def test_pdf_render_failure_is_logged_and_retried(self):
        class Client:
            uid = 'fixture'
            origin = 'https://school.example'
            def notes(self): return list(notes)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            notes = [
                {'fileId': 'folder', 'fileName': '任务中心', 'parentId': '0', 'type': '0'},
                {'fileId': 'req', 'fileName': '查看状态', 'parentId': 'folder', 'type': '12'},
            ]
            stamp = 1790000000
            renders, uploads = [], []

            def render(html_path, pdf_path):
                renders.append(html_path.read_text(encoding='utf-8'))
                if len(renders) == 1:
                    raise ValueError('Cannot apply the offline content policy to the checked HTML')
                pdf_path.write_bytes(b'%PDF-fixture')

            def upload(client, pdf, fid, title, parent, created, checkpoint):
                uploads.append(fid)
                checkpoint({'resource': 'checksum'})
                notes.append({'fileId': fid, 'fileName': title, 'parentId': parent, 'type': '12'})

            def verify(client, fid, expected=None, *, read_bytes=False):
                return None

            common = dict(render_pdf=render, upload_pdf=upload, verify=verify,
                          task_log=structured_task_log.task_log, task_log_write=structured_task_log.write)
            state_path = root / 'state' / (ACCOUNT + '-task-center.json')
            # A pre-upgrade request that already has a ledger entry must still be processed.
            task_center._save(state_path, {'req': {'answer': task_center._result_id(ACCOUNT, 'req'),
                                                  'title': '旧请求报告', 'created': stamp - 10}})
            self.assertEqual(task_center.process_requests(Client(), notes, ACCOUNT, root, now=stamp, **common), 1)
            state = json.loads(state_path.read_text(encoding='utf-8'))
            entry = state['req']
            self.assertFalse(entry['uploaded'])
            self.assertEqual(entry['retry_at'], stamp + 60)
            log_path = root / 'logs' / 'task-center' / (entry['answer'][1:13] + '.jsonl')
            events = [json.loads(line) for line in log_path.read_text(encoding='utf-8').splitlines()]
            retry = next(row for row in events if row.get('stage') == 'attempt')
            self.assertEqual((retry['ok'], retry['retry_seconds'], retry['retry_at']), (False, 60, stamp + 60))
            self.assertEqual(retry['failed_stage'], 'pdf_render')
            self.assertTrue(any(row.get('stage') == 'task' and row.get('ok') is False
                                and row.get('error') == 'ValueError' for row in events))

            # Old releases cached HTML without a head. Keep the original report identity and snapshot.
            cached = root / 'output' / 'task-center' / (entry['answer'] + '.html')
            cached.write_text('<!doctype html><html><h1>legacy</h1></html>', encoding='utf-8')
            self.assertEqual(task_center.process_requests(Client(), notes, ACCOUNT, root, now=stamp + 59, **common), 0)
            self.assertIn('legacy', cached.read_text(encoding='utf-8'))
            self.assertEqual(task_center.process_requests(Client(), notes, ACCOUNT, root, now=stamp + 60, **common), 0)
            state = json.loads(state_path.read_text(encoding='utf-8'))
            self.assertTrue(state['req']['uploaded'])
            self.assertEqual(state['req']['snapshot'], entry['snapshot'])
            self.assertEqual(state['req']['title'], entry['title'])
            self.assertEqual(len(renders), 2)
            self.assertEqual(renders[1], renders[0])
            self.assertEqual(uploads, [entry['answer']])
            self.assertEqual(task_center.process_requests(Client(), notes, ACCOUNT, root, now=stamp + 70, **common), 0)
            self.assertEqual(uploads, [entry['answer']])

    def test_new_attempt_clears_old_retry_and_screenshot_capture_is_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'state').mkdir()
            ledger = {'retry': {'route': 'codex', 'task_id': '3' * 20, 'title': 'retry task'}}
            (root / 'state' / (ACCOUNT + '.json')).write_text(json.dumps(ledger), encoding='utf-8')
            events = [
                {'stage': 'task', 'event': 'start'}, {'stage': 'model', 'event': 'start'},
                {'stage': 'model', 'ok': False, 'error': 'temporary', 'retry_at': 1890000000},
                {'stage': 'task', 'event': 'start'}, {'stage': 'html_render', 'event': 'start'},
            ]
            folder = root / 'logs' / 'codex'
            folder.mkdir(parents=True)
            (folder / ('3' * 20 + '.jsonl')).write_text('\n'.join(json.dumps(row) for row in events), encoding='utf-8')
            screenshot_state = {'screen': {'seen': {'source': {'answer': 'h' + '4' * 32,
                                                                  'title': 'screenshot task', 'uploaded': False}}}}
            (root / 'state' / (ACCOUNT + '-screenshots.json')).write_text(json.dumps(screenshot_state), encoding='utf-8')
            capture = root / 'logs' / 'capture'
            capture.mkdir(parents=True)
            (capture / ('4' * 12 + '.jsonl')).write_text('\n'.join(json.dumps(row) for row in [
                {'stage': 'task', 'event': 'start', 'time': '2026-12-05T10:00:00Z'},
                {'stage': 'capture', 'event': 'start', 'time': '2026-12-05T10:00:01Z'},
            ]), encoding='utf-8')
            result = task_center.snapshot(root, ACCOUNT, now=1790000000)
            codex = next(row for row in result['tasks'] if row['id'] == '3' * 20)
            shot = next(row for row in result['tasks'] if row['id'] == '4' * 12)
            self.assertEqual((codex['status'], codex['stage']), ('\u5904\u7406\u4e2d', '\u6e32\u67d3 HTML'))
            self.assertEqual((shot['status'], shot['stage']), ('\u5904\u7406\u4e2d', '\u622a\u5c4f'))

    def test_private_folder_flags_accept_string_booleans(self):
        notes = [
            {'fileId': 'shared', 'fileName': '\u4efb\u52a1\u4e2d\u5fc3', 'parentId': '0', 'type': '0', 'shared': 'TRUE'},
            {'fileId': 'recycled', 'fileName': '\u4efb\u52a1\u4e2d\u5fc3', 'parentId': '0', 'type': '0', 'isRecycleBin': '1'},
            {'fileId': 'private', 'fileName': '\u4efb\u52a1\u4e2d\u5fc3', 'parentId': '0', 'type': '0', 'shared': 'False'},
        ]
        self.assertEqual(task_center.command_folder(notes), 'private')


if __name__ == '__main__':
    unittest.main()
