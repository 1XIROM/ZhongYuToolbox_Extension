import argparse
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import model_config
import pipeline
import task_center


GENERAL = '<!-- format: general -->\n<!-- summary: 测试结果 -->\n# 验证\n\n## 核对\n\n测试完成。'
IMAGE = 'CODEX_IMAGE_REQUEST {"prompt":"一个红色方块", "markdown":"这是红色方块。"}'
CUSTOM = 'model-flash'
FIXTURE = dict(id='flash', folder='Flash 测试', client='deepseek', model='flash-fixture',
               provider='fixture-dsh', fa='tagged', image='explicit')


def options(**overrides):
    return argparse.Namespace(**(dict(run=True, upload=True, limit=0, note_id=None, screenshot=False,
        ds_engine='harness', ds_full_access=True, ds_profile='headless', ds_provider=None, ds_model=None,
        codex_model=None, codex_profile=None, codex_oss=False, codex_live_search=False, codex_image_debug=True,
        image_model='gpt-image-fixture', task_timeout=None, model_routes={CUSTOM: FIXTURE}) | overrides))


class Cloud:
    origin = 'https://fixture.invalid'
    uid = 'test-user'

    def __init__(self):
        self.rows = []

    def notes(self):
        return list(self.rows)

    def folder(self, route, *, name=None):
        folder = f'folder-{route}'
        self.rows.append(dict(fileId=folder, fileName=name or pipeline.FOLDERS.get(route) or FIXTURE['folder'],
                              parentId='0', type='0'))
        return folder

    def note(self, source, title, parent):
        self.rows.append(dict(fileId=source, fileName=title, parentId=parent, type='12'))


class ModelRouteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = self.root / 'model-keys.local.toml'
        for module, name, value in ((pipeline, 'ROOT', self.root), (pipeline, 'STATE', self.root / 'state'),
                                    (model_config, 'ROOT', self.root)):
            p = patch.object(module, name, value)
            p.start()
            self.addCleanup(p.stop)
        # Keep real prompts available; all artifacts and secrets are sandboxed in the fixture.
        (self.root / 'prompts').mkdir()
        for name in ('DeepSeek', 'Codex', 'Schoolwork', 'FixedSafety', 'FixedAttachments'):
            p = Path(pipeline.__file__).parent / 'prompts' / (name + '.md')
            (self.root / 'prompts' / p.name).write_bytes(p.read_bytes())
        self.cloud = Cloud()
        self.account = pipeline.digest(self.cloud.origin, self.cloud.uid)
        self.book = pipeline.STATE / (self.account + '.json')

    def setup_route(self, route, source, title):
        parent = self.cloud.folder(route)
        self.cloud.note(source, title, parent)
        return parent

    @staticmethod
    def download(client, source, folder, **options):
        pipeline.save(folder / 'resources.json', {'signature': f'sig-{source}', 'files': [], 'attachments': []})
        return []

    @staticmethod
    def render(route, args, folder, draft, html, entry, persist, **opts):
        html.parent.mkdir(parents=True, exist_ok=True)
        html.write_text(draft.read_text(encoding='utf8'), encoding='utf8')

    @staticmethod
    def pdf(html, pdf):
        pdf.write_bytes(b'%PDF-fixture')

    def upload(self, client, pdf, fid, title, parent, created, checkpoint):
        checkpoint(['fixture-checksum'])
        self.cloud.note(fid, title, parent)

    def test_toml_default_and_validation(self):
        self.assertEqual(model_config.configured_routes(), ({}, []))
        self.config.write_text('''[codex]
model = "legacy-model"
[[model_routes]]
id="good"
folder="GPT 测试"
client="codex"
model="named-model"
[[model_routes]]
id="bad-fa"
folder="Bad FA"
client="codex"
model="named-model"
fa="tagged"
[[model_routes]]
id="shadow"
folder="CODEX"
client="deepseek"
model="bad"
[[model_routes]]
id="shadow-good"
folder="gpt 测试"
client="codex"
model="bad"
[[model_routes]]
id="off"
folder="Disabled"
client="codex"
model="bad"
enabled=false
''', encoding='utf8')
        routes, warnings = model_config.configured_routes()
        self.assertEqual(set(routes), {'model-good'})
        self.assertEqual(len(warnings), 3)
        self.assertEqual((routes['model-good']['fa'], routes['model-good']['image']), ('off', 'off'))
        self.assertEqual(model_config.text_config('codex')['model'], 'legacy-model')

    def test_model_specific_reasoning_and_codex_search_settings(self):
        self.config.write_text('''[[model_routes]]
id="codex-live"
folder="Codex live"
client="codex"
model="fixture-codex"
reasoning_effort="xhigh"
web_search="live"
[[model_routes]]
id="harness-high"
folder="Harness high"
client="deepseek"
model="fixture-harness"
provider="fixture"
reasoning_effort="high"
[[model_routes]]
id="search-on-harness"
folder="Invalid search"
client="deepseek"
model="fixture-harness"
provider="fixture"
web_search="live"
[[model_routes]]
id="bad-effort"
folder="Bad effort"
client="codex"
model="fixture-codex"
reasoning_effort="extreme"
''', encoding='utf8')
        routes, warnings = model_config.configured_routes()
        self.assertEqual(set(routes), {'model-codex-live', 'model-harness-high'})
        self.assertEqual(len(warnings), 2)
        codex_options = pipeline.route_options(options(model_routes=routes), 'model-codex-live')
        self.assertEqual(pipeline.codex_search_mode(codex_options), 'live')
        harness_options = pipeline.route_options(options(model_routes=routes), 'model-harness-high')
        self.assertEqual(harness_options.ds_model, 'fixture-harness')
        self.assertEqual(harness_options.model_route['reasoning_effort'], 'high')
        no_search_route = options(model_route={"client": "codex", "model": "fixture-default"})
        self.assertIsNone(pipeline.codex_search_mode(no_search_route, builtin={'web_search': 'cached'}))

    def test_reasoning_effort_is_applied_to_client_configuration(self):
        import json
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            settings = options(model_route={'client': 'codex', 'model': 'fixture-codex',
                                             'reasoning_effort': 'xhigh', 'web_search': 'cached'},
                               codex_model='fixture-codex', codex_profile=None, codex_oss=False,
                               codex_live_search=False)
            destination = root / 'answer.md'
            seen = {}
            def codex_worker(command, **kwargs):
                seen['codex'] = command
                destination.with_suffix('.last.txt').write_text('answer', encoding='utf8')
                return SimpleNamespace(stdout=b'{"type":"turn.completed"}\n', returncode=0)
            with patch.object(pipeline.model_config, 'route_connection', return_value=({}, 'responses')), \
                 patch.object(pipeline, 'run_metered', side_effect=codex_worker):
                self.assertEqual(pipeline.run_codex(settings, 'prompt', [], destination, root, {}, lambda: None), 'answer')
            self.assertIn('model_reasoning_effort=xhigh', seen['codex'])
            self.assertIn('web_search=cached', seen['codex'])
            local_patch = pipeline.dsh_local_patch('fixture', 'fixture-dsh', 'https://fixture.invalid/v1',
                                                   reasoning_effort='high')
            overlay = json.loads(local_patch.read_text(encoding="utf8"))
            self.assertEqual(overlay[1]["config"]["reasoningEffort"], "high")
            self.assertEqual(overlay[0]["config"]["providers"]["fixture"]["models"][0]["reasoningEfforts"], {"high": "high"})
            plain_patch = pipeline.dsh_model_patch('fixture', 'fixture-dsh', reasoning_effort='medium')
            self.assertIn("reasoningEffort: 'medium'", plain_patch.read_text(encoding='utf8'))
            self.assertIn("provider: 'fixture'", plain_patch.read_text(encoding='utf8'))
            effort_only = pipeline.dsh_model_patch(None, None, reasoning_effort='xhigh')
            self.assertIn("reasoningEffort: 'xhigh'", effort_only.read_text(encoding='utf8'))
            self.assertNotIn('provider:', effort_only.read_text(encoding='utf8'))

    def test_builtin_search_setting_and_overrides_are_scoped(self):
        args = options(model_routes={}, codex_live_search=False, codex_web_search_force=None)
        self.assertEqual(pipeline.codex_search_mode(args, builtin={"web_search": "cached"}), "cached")
        args.codex_live_search = True
        self.assertEqual(pipeline.codex_search_mode(args, builtin={"web_search": "cached"}), "live")
        args.codex_web_search_force = "disabled"
        self.assertEqual(pipeline.codex_search_mode(args, builtin={"web_search": "live"}), "disabled")
        custom = options(model_routes={"model-custom": {"web_search": "live"}}, model_route={"web_search": "live"},
                         codex_live_search=False, codex_web_search_force=None)
        self.assertEqual(pipeline.codex_search_mode(custom, builtin={"web_search": "cached"}), "live")
        custom.model_route = {"web_search": "disabled"}
        custom.codex_live_search = True
        self.assertEqual(pipeline.codex_search_mode(custom, builtin={"web_search": "live"}), "disabled")
        custom.model_route = {"web_search": "live"}
        custom.codex_web_search_force = "disabled"
        self.assertEqual(pipeline.codex_search_mode(custom, builtin={"web_search": "live"}), "disabled")

    def test_default_effort_only_harness_patch_is_valid(self):
        patch = pipeline.dsh_model_patch(None, None, reasoning_effort="xhigh")
        self.assertIn("reasoningEffort: 'xhigh'", patch.read_text(encoding="utf8"))
        self.assertNotIn("provider:", patch.read_text(encoding="utf8"))

    def test_connection_never_inherits_key_into_separate_provider(self):
        self.config.write_text('''[deepseek]
api_key="fixture-old-key"
base_url="https://old.invalid/v1"
[connections.other]
base_url="https://new.invalid/v1"
protocol="anthropic-messages"
''', encoding='utf8')
        with self.assertRaisesRegex(pipeline.CloudError, '缺少 API Key'):
            model_config.route_connection(FIXTURE | {'connection': 'other'})
        with self.config.open('a', encoding='utf8') as handle:
            handle.write('api_key="fixture-new-key"\n')
        connection, protocol = model_config.route_connection(FIXTURE | {'connection': 'other'})
        self.assertEqual((connection['api_key'], protocol), ('fixture-new-key', 'anthropic-messages'))
        with self.assertRaisesRegex(pipeline.CloudError, '不兼容'):
            model_config.route_connection({'client': 'codex', 'connection': 'other'})

    def test_old_folders_and_new_route_generate_and_upload_in_parallel(self):
        destinations = {r: self.setup_route(r, r, ('FA 27 ' if r != 'codex' else '27 ') + r)
                        for r in ['codex', 'deepseek', CUSTOM]}
        config = FIXTURE | {'fa': 'off'}
        settings = options(model_routes={CUSTOM: config})
        calls = {}

        def codex(args, prompt, *unused, **kwargs):
            calls['codex'] = (args.codex_model, 'read-only')
            return GENERAL

        def harness(args, prompt, cwd, *unused, permission):
            calls[cwd.parent.name] = (args.ds_model, permission)
            return GENERAL

        with patch.object(pipeline, 'download', side_effect=self.download), \
             patch.object(pipeline, 'run_codex', side_effect=codex), \
             patch.object(pipeline, 'run_harness', side_effect=harness), \
             patch.object(pipeline, 'render_with_repair', side_effect=self.render), \
             patch.object(pipeline, 'render_pdf', side_effect=self.pdf), \
             patch.object(pipeline.native_note, 'upload', side_effect=self.upload), \
             patch.object(pipeline.task_center, 'process_requests', return_value=0):
            self.assertEqual(pipeline.run_parallel(self.cloud, settings, list(destinations)), 0)
            self.assertEqual(pipeline.run_parallel(self.cloud, settings, list(destinations)), 0)
        self.assertEqual(calls, {'codex': (None, 'read-only'), 'deepseek': (None, 'danger-full-access'),
                                 CUSTOM: ('flash-fixture', 'workspace-write')})
        self.assertIsNone(settings.ds_model)
        ledger = pipeline.load(self.book)
        self.assertEqual(len(ledger), 3)
        for entry in ledger.values():
            self.assertTrue(entry['uploaded'])
            result = next(row for row in self.cloud.rows if row['fileId'] == entry['answer'])
            self.assertEqual(result['parentId'], destinations[entry['route']])
        snapshot = task_center.snapshot(self.root, self.account)
        self.assertTrue(any(row['route_name'] == FIXTURE['folder'] and row['status'] == '已回传' for row in snapshot['tasks']))

    def test_fa_three_gates_and_learning_tasks_never_elevate(self):
        use = pipeline.route_options(options(), CUSTOM)
        self.assertTrue(pipeline.full_access(use, '[FA] 17 三项测试'))
        self.assertTrue(pipeline.full_access(use, 'FA 17 三项测试'))
        self.assertFalse(pipeline.full_access(use, '17 FAKE'))
        self.assertFalse(pipeline.full_access(use, '[FA] 17 提示1', learning_kind='hint'))
        self.assertFalse(pipeline.full_access(pipeline.route_options(options(ds_full_access=False), CUSTOM), 'FA 17'))
        self.assertFalse(pipeline.full_access(pipeline.route_options(options(model_routes={CUSTOM: FIXTURE | {'fa':'off'}}), CUSTOM), 'FA 17'))

    def test_explicit_image_remains_read_only_and_cached_on_upload_retry(self):
        parent = self.setup_route(CUSTOM, 'image-src', 'FA 18 [生图] 方块')
        captions = []

        def upload(client, pages, fid, title, destination, created, checkpoint):
            captions.append((title, destination, len(list(pages))))
            if len(captions) == 1:
                raise pipeline.CloudError('fixture HTTP 500', 500)
            checkpoint(['fixture-checksum'])
            self.cloud.note(fid, title, destination)

        with patch.object(pipeline, 'download', side_effect=self.download), \
             patch.object(pipeline, 'run_harness', return_value=IMAGE) as harness, \
             patch.object(pipeline, 'render') as render, \
             patch.object(pipeline, 'render_pdf', side_effect=self.pdf), \
             patch.object(pipeline.native_note, 'upload_pages', side_effect=upload), \
             patch.object(pipeline.debug_image, 'api', return_value={'data': [{'id':'gpt-image-fixture'}]}), \
             patch.object(pipeline.debug_image, 'generate', return_value=(Image.new('RGB', (24, 16), 'red'), {})) as generate:
            render.side_effect = lambda route, loc, draft, html: html.write_text(draft.read_text(encoding='utf8'), encoding='utf8')
            with patch.object(pipeline.native_note, 'pdf_pages', side_effect=lambda _: iter(['caption'])):
                self.assertEqual(pipeline.cycle(self.cloud, options(), [CUSTOM], report_status=False), 1)
                self.assertEqual(pipeline.cycle(self.cloud, options(), [CUSTOM], report_status=False), 0)
                self.assertEqual(pipeline.cycle(self.cloud, options(), [CUSTOM], report_status=False), 0)
        harness.assert_called_once()
        self.assertEqual(harness.call_args.kwargs['permission'], 'read-only')
        generate.assert_called_once()
        self.assertEqual(len(captions), 2)
        self.assertEqual(captions[0], captions[1])
        self.assertEqual(captions[0][1:], (parent, 2))
        self.assertTrue(captions[0][0].startswith('18 '))
        self.assertTrue(task_center.image_uploaded(next(iter(pipeline.load(self.book).values()))))

    def test_disabled_image_is_not_executed_and_does_not_block_other_routes(self):
        self.setup_route(CUSTOM, 'image-src', '19 [生图] 方块')
        self.setup_route('codex', 'answer-src', '20 验证')
        settings = options(model_routes={CUSTOM: FIXTURE | {'image': 'off'}})
        with patch.object(pipeline, 'download', side_effect=self.download), \
             patch.object(pipeline, 'run_codex', return_value=GENERAL), \
             patch.object(pipeline, 'render_with_repair', side_effect=self.render), \
             patch.object(pipeline, 'render_pdf', side_effect=self.pdf), \
             patch.object(pipeline.native_note, 'upload', side_effect=self.upload), \
             patch.object(pipeline, 'image_debug') as image:
            self.assertEqual(pipeline.cycle(self.cloud, settings, [CUSTOM, 'codex'], report_status=False), 1)
        image.assert_not_called()
        ledger = pipeline.load(self.book)
        self.assertTrue(next(row for row in ledger.values() if row['route'] == 'codex')['uploaded'])
        self.assertTrue(any('image_policy_disabled' in p.read_text(encoding='utf8') for p in (self.root / 'logs' / CUSTOM).glob('*.jsonl')))

    def test_auto_uses_model_request_but_explicit_policy_rejects_same_draft(self):
        self.setup_route(CUSTOM, 'image-src', '21 请画个方块')
        data = options(upload=False)
        with patch.object(pipeline, 'download', side_effect=self.download), \
             patch.object(pipeline, 'run_harness', return_value=IMAGE) as harness, \
             patch.object(pipeline, 'image_debug') as image:
            self.assertEqual(pipeline.cycle(self.cloud, data, [CUSTOM]), 1)
            image.assert_not_called()
            modified = options(upload=False, model_routes={CUSTOM: FIXTURE | {'image': 'auto'}})
            self.assertEqual(pipeline.cycle(self.cloud, modified, [CUSTOM]), 0)
            self.assertEqual(image.call_args.kwargs['requested'], ('一个红色方块', '这是红色方块。'))
            harness.assert_called_once()

    def test_text_only_model_rejects_images_without_sending_prompt(self):
        data = options(model_routes={CUSTOM: FIXTURE | {'accept_images':False}})
        with patch.object(pipeline, 'run_harness') as harness:
            with self.assertRaisesRegex(pipeline.CloudError, '不接收图片'):
                pipeline.make_draft(CUSTOM, pipeline.route_options(data, CUSTOM), '22 读图',
                                    [self.root / 'image.png'], self.root / 'draft.md', {}, lambda: None)
        harness.assert_not_called()

    def test_codex_model_route_passes_model_and_all_attachments_to_read_only_cli(self):
        config = dict(id='named-codex', folder='GPT ??', client='codex', model='gpt-fixture',
                      fa='off', image='off')
        settings = options(model_routes={'model-named-codex': config}, timeout=15,
                           codex_model='legacy', codex_oss=True)
        adapted = pipeline.route_options(settings, 'model-named-codex')
        images = [self.root / f'attachment{n}.png' for n in (1, 2)]
        output = self.root / 'draft.md'
        output.with_suffix('.last.txt').write_text(GENERAL, encoding='utf8')

        def worker(cmd, **kw):
            self.assertEqual(cmd[cmd.index('-m') + 1], 'gpt-fixture')
            self.assertEqual(cmd[cmd.index('-s') + 1], 'read-only')
            self.assertEqual([cmd[index + 1] for index, arg in enumerate(cmd) if arg == '-i'], list(map(str, images)))
            self.assertNotIn('--oss', cmd)
            output.with_suffix('.last.txt').write_text(GENERAL, encoding='utf8')
            return subprocess.CompletedProcess(cmd, 0, stdout=b'', stderr=b'')

        with patch.object(pipeline, 'program', return_value='codex.exe'), patch.object(pipeline, 'run_worker', side_effect=worker):
            result = pipeline.run_codex(adapted, 'test', images, output, self.root, {}, lambda: None)
        self.assertEqual(result, GENERAL)
        self.assertEqual(settings.codex_model, 'legacy')
        self.assertTrue(settings.codex_oss)

    def test_launcher_routes_keep_legacy_entries_and_enable_routes_for_menu_six(self):
        import contextlib
        import launcher

        self.config.write_text('[deepseek]\n[[model_routes]]\nid="flash"\nfolder="Flash"\n'
                               'client="deepseek"\nmodel="fixture"\nprovider="fixture-provider"\n', encoding='utf8')
        self.cloud.secret = {}
        with patch.object(pipeline, 'locked', side_effect=contextlib.nullcontext), \
             patch.object(pipeline, 'CloudNotes', return_value=self.cloud), \
             patch.object(pipeline, 'check_local'), patch.object(pipeline, 'watch', return_value=0) as watch:
            self.assertEqual(pipeline.main(['--route', 'dual', *launcher.ACTIONS['6']]), 0)
            _, args, routes = watch.call_args.args
            self.assertEqual(set(routes), {'deepseek', 'codex', 'workbuddy', CUSTOM})
            self.assertTrue(args.ds_full_access and args.codex_image_debug and args.screenshot)
            self.assertEqual(pipeline.main(['--route', 'dual', *launcher.ACTIONS['D']]), 0)
            _, args, routes = watch.call_args.args
            self.assertEqual(routes, ['deepseek', 'codex'])
            self.assertFalse(args.ds_full_access or args.codex_image_debug or args.screenshot)

    def test_custom_route_cannot_replace_legacy_file_or_folders(self):
        original = pipeline.note_revision(self.account, 'same', 'same', 'codex', {})
        self.assertNotEqual(original, pipeline.note_revision(self.account, 'same', 'same', CUSTOM, {}))
        parent = self.cloud.folder(CUSTOM)
        self.assertFalse(pipeline.ensure_destination(self.cloud.notes(), parent, CUSTOM, 'result', 'label', model_routes={CUSTOM: FIXTURE}))
        self.cloud.rows[0]['fileName'] = 'renamed'
        with self.assertRaisesRegex(pipeline.CloudError, 'Destination folder changed'):
            pipeline.ensure_destination(self.cloud.notes(), parent, CUSTOM, 'result', 'label', model_routes={CUSTOM: FIXTURE})


if __name__ == '__main__':
    unittest.main()
