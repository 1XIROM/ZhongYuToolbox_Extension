import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import learning
import pipeline
from test_task_deadline_and_plots import Client, directory, note, options


class LearningTests(unittest.TestCase):
    def test_explicit_opt_in_and_neutral_titles(self):
        for title, kind, expected in (
            ("66.3 接 66.2，提示１", "hint1", "66.3 提示1"),
            ("66.4 接 66.2，提示2", "hint2", "66.4 提示2"),
            ("提示3", "hint3", "提示3"),
            ("FA 66.6 可能的最终值， 只检查过程", "check", "66.6 过程检查"),
            ("66.6 只批第一处错误", "check", "66.6 过程检查"),
        ):
            self.assertEqual(learning.mode(title), kind)
            self.assertEqual(learning.result_title(title, kind), expected)
        self.assertIsNone(learning.mode("77 求 3+4"))
        self.assertIsNone(learning.mode("这题包含提示1的说明"))
        self.assertIsNone(learning.mode("提示11"))
        self.assertFalse(pipeline.full_access(options(ds_full_access=True), "FA 66.6 只检查过程"))

    def test_exact_source_only_never_falls_back_to_neighbor(self):
        visible = [("codex", note("parent", "66.2 椭圆")), ("codex", note("other", "66.1 椭圆"))]
        context = {"parent": {"source_title": "66.2 椭圆", "context": {"folder": "folder", "text": "选中这题"}}}
        self.assertEqual(pipeline.learning_context("66.3 接 66.2，提示1", "child", "folder", visible, context), "选中这题")
        self.assertIsNone(pipeline.learning_context("66.3 接 66.9，提示1", "child", "folder", visible, context))
        visible.append(("codex", note("other2", "66.2 不同题")))
        self.assertIsNone(pipeline.learning_context("66.3 接 66.2，提示1", "child", "folder", visible, context))
        self.assertIsNone(pipeline.learning_context("66.3 提示1", "child", "folder", visible, context))

    def test_title_and_body_ask_for_help_without_explicit_reference(self):
        def pages(*text):
            return [{"page": 1, "text": text}]

        self.assertEqual(learning.request("66.3", pages("关于上题，请给我一个提示１。")), ("hint1", "66.3"))
        self.assertEqual(learning.request("新建笔记", pages("66.3 提示2")), ("hint2", "66.3 新建笔记"))
        self.assertEqual(learning.mode("66.3 草稿", pages("请给我提示3好吗。")), "hint3")
        self.assertEqual(learning.mode("66.3 提示2", pages("只检查过程")), "hint2")
        self.assertEqual(learning.mode("67", pages("解答题过程：我先列出方程。")), "check")
        self.assertEqual(learning.mode("67 我的解答如下"), "check")
        self.assertEqual(learning.mode("67", pages("提示1", "提示2")), "unclear")
        self.assertIsNone(learning.mode("解答下列问题", pages("请阅读题目中的提示1，判断三角形是否为直角。")))

    def test_auto_context_exact_then_nearest_without_crossing_folder_or_future(self):
        visible = [("codex", note(fid, title)) for fid, title in (
            ("one", "66.1 圆"), ("two", "66.2 椭圆"), ("hint", "66.3 提示2"),
            ("exact", "66.3 双曲线"), ("future", "66.10 下一题"), ("outside", "65 三角形"))]
        visible.append(("codex", dict(note("foreign", "66.3 抛物线"), parentId="another-folder")))
        contexts = {row[1]["fileId"]: {"source_title": row[1]["fileName"],
                    "context": {"folder": "folder", "text": row[1]["fileId"]}} for row in visible}
        self.assertEqual(pipeline.learning_context("66.3 提示1", "child", "folder", visible, contexts), "exact")
        self.assertEqual(pipeline.learning_context("66.3 提示1", "exact", "folder", visible, contexts), "two")
        self.assertEqual(pipeline.learning_context("66.4 提示1", "child", "folder", visible, contexts), "exact")
        self.assertEqual(pipeline.learning_context("67 提示1", "child", "folder", visible, contexts), "")

    def test_schema_cannot_add_titles_summaries_or_extra_pages(self):
        self.assertIn('### 先看哪个条件', learning.markdown('```json\n{"clue":"先看三段比值。"}\n```', 'hint1'))
        self.assertIn('### 先确认', learning.markdown(learning.clarification(), 'check'))
        for data in ({"clue": "看线段长度", "summary": "答案标记"}, {"clue": "看条件\n## 附页"},
                     {"clue": "见 ![答案](secret.png)"}, {"clue": "<!-- summary: 答案 -->"},
                     {"clue": "结论：两个交点"}, {"method": "另一档内容"}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                learning.markdown(json.dumps(data), 'hint1')
        with self.assertRaises(ValueError):
            learning.markdown('{"clue":"第一条","clue":"第二条"}', 'hint1')

    def test_detected_process_marker_is_validated_and_not_rendered_as_normal_answer(self):
        reply = '{"mode":"check","first_error":"原式 $x=1$","reason":"没有核对条件","next_step":"先验根"}'
        self.assertEqual(learning.draft_mode(reply), "check")
        self.assertIn("### 第一处错误", learning.markdown(reply, "check"))
        self.assertIn("### 先确认", learning.markdown(learning.clarification("unclear"), "unclear"))
        with self.assertRaises(ValueError):
            learning.markdown(reply, "hint1")

    def test_restricted_draft_is_rendered_without_full_answer_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            draft = root / 'result.md'
            draft.write_text('{"clue":"先找已知比值。"}', encoding='utf-8')
            def render(route, folder, path, html):
                self.assertIn('## 提示 1', path.read_text(encoding='utf-8'))
                self.assertNotIn('summary', path.read_text(encoding='utf-8'))
                raise pipeline.DraftRenderError('fixture render error')
            with patch.object(pipeline, 'render', side_effect=render) as mocked, patch.object(pipeline, 'run_codex') as codex:
                with self.assertRaises(pipeline.DraftRenderError):
                    pipeline.render_with_repair('codex', options(), root, draft, root/'result.html', {}, lambda: None,
                                                learning_mode='hint1')
                codex.assert_not_called()
                self.assertFalse(mocked.call_args.args[2].exists())

    def test_body_hint_reuses_group_and_uses_restricted_codex_prompt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, account = Path(tmp), pipeline.digest(Client.origin, Client.uid)
            title = "新建笔记"
            old = note("ellipse", "66.2 椭圆")
            incoming = note("child", title)
            notes = [directory("codex"), old, incoming]
            key, _, _ = pipeline.note_revision(account, "ellipse", "66.2 椭圆", "codex", {})
            pipeline.save(root / "state" / (account + ".json"), {key: {"source_title": "66.2 椭圆", "answer": "test-previous-result",
                          "context": {"folder": "folder", "number": [66, 2], "text": "来源笔记 66.2 椭圆\n已校验答复：比例参数"}}})

            def download(client, source, folder, **kwargs):
                pipeline.save(folder / "resources.json", {"native_text": [{"page": 1, "text": ["66.3 提示1"]}]})
                return []

            def answer(args, prompt, *other, **kwargs):
                self.assertEqual(pipeline.codex_search_mode(args), "disabled")
                self.assertIn("观察", prompt)
                self.assertIn("比例参数", prompt)
                return '{"clue":"先看题目中的比值。"}'

            def render(route, source_dir, draft, html):
                html.parent.mkdir(parents=True, exist_ok=True)
                html.write_bytes(draft.read_bytes())

            with (patch.object(pipeline, 'ROOT', root), patch.object(pipeline, 'STATE', root / 'state'),
                  patch.object(pipeline, 'prompt_section', return_value=""),
                  patch.object(pipeline, 'download', side_effect=download),
                  patch.object(pipeline, 'run_codex', side_effect=answer) as model,
                  patch.object(pipeline, 'render', side_effect=render)):
                prompts = root / 'prompts'
                prompts.mkdir()
                (prompts / 'Schoolwork.md').write_text('【化学题的写法】\n【物理题】', encoding='utf-8')
                for name in ('FixedSafety.md', 'FixedAttachments.md'):
                    (prompts / name).write_bytes((Path(__file__).parent / 'prompts' / name).read_bytes())
                self.assertEqual(pipeline.cycle(Client(), options(note_id=['child'], codex_live_search=True), ['codex'], notes=notes), 0)
                self.assertEqual(model.call_count, 1)
            ledger = pipeline.load(root / 'state' / (account + '.json'))
            child = next(row for row in ledger.values() if row.get('source_id') == 'child')
            self.assertEqual(child['title'], '66.3 提示1')
            self.assertEqual(child['learning_mode'], 'hint1')
            self.assertNotIn('context', child)

    def test_image_only_process_goes_through_restricted_render_for_all_routes(self):
        reply = learning.CHECK_MARKER + "\n" + "\n".join(f"### {heading}\n原式 $x=1$。" for heading in learning.CHECK_SECTIONS)
        for route in ('codex', 'deepseek', 'workbuddy'):
            with self.subTest(route=route), tempfile.TemporaryDirectory() as tmp:
                root, account = Path(tmp), pipeline.digest(Client.origin, Client.uid)
                notes = [directory(route), note("photo", "66.6")]
                _, suffix, _ = pipeline.note_revision(account, 'photo', '66.6', route, {})
                draft = root / 'drafts' / route / (suffix + '.md')
                ready = root / 'state' / 'workbuddy-ready' / account / draft.name
                prompts = root / 'prompts'
                prompts.mkdir()
                (prompts / 'Schoolwork.md').write_text('【化学题的写法】\n【物理题】', encoding='utf-8')
                (prompts / 'WorkBuddy.md').write_bytes((pipeline.ROOT / 'prompts' / 'WorkBuddy.md').read_bytes())
                for name in ('FixedSafety.md', 'FixedAttachments.md'):
                    (prompts / name).write_bytes((Path(__file__).parent / 'prompts' / name).read_bytes())

                def render(route, source_dir, prepared, html):
                    html.parent.mkdir(parents=True, exist_ok=True)
                    output = prepared.read_text(encoding='utf-8')
                    for heading in learning.CHECK_SECTIONS:
                        self.assertIn('### ' + heading, output)
                    self.assertNotIn('**答案**', output)
                    html.write_text(output, encoding='utf-8')

                with (patch.object(pipeline, 'ROOT', root), patch.object(pipeline, 'STATE', root / 'state'),
                      patch.object(pipeline, 'prompt_section', return_value=""),
                      patch.object(pipeline, 'download', return_value=[root / 'page.png']),
                      patch.object(pipeline, 'run_codex', return_value=reply) as codex,
                      patch.object(pipeline, 'run_harness', return_value=reply) as harness,
                      patch.object(pipeline, 'render', side_effect=render),
                      patch.object(pipeline, 'image_debug') as image):
                    args = options(ds_engine='harness', codex_image_debug=True, codex_live_search=False, retry_workbuddy=False)
                    self.assertEqual(pipeline.cycle(Client(), args, [route], notes=notes), 0)
                    if route == 'workbuddy':
                        message = ready.read_text(encoding='utf-8')
                        draft.write_text(reply, encoding='utf-8')
                        self.assertEqual(pipeline.cycle(Client(), args, [route], notes=notes), 0)
                    else:
                        message = (codex if route == 'codex' else harness).call_args.args[1]
                    if route == 'workbuddy':
                        self.assertIn('本轮图片：page.png', message)
                        self.assertNotIn('黑色手写', message)
                        self.assertNotIn('crystal', message)
                        memory = (Path(__file__).parent / 'prompts' / 'WorkBuddy-Initial.md').read_text(encoding='utf-8-sig')
                        self.assertIn('黑色手写', memory)
                        self.assertIn('红色手写', memory)
                        self.assertIn(learning.CHECK_MARKER, memory)
                        self.assertIn('```crystal', memory)
                    else:
                        self.assertIn('黑色手写', message)
                        self.assertIn('红色手写', message)
                    image.assert_not_called()
                record = next(iter(pipeline.load(root / 'state' / (account + '.json')).values()))
                self.assertEqual(record['title'], '66.6 过程检查')
                self.assertEqual(record['learning_mode'], 'check')
                self.assertIn('learning_html', record)
                self.assertNotIn('context', record)

    def test_run_cycles_clarify_and_refuse_old_artifact_in_upload_only_mode(self):
        account = pipeline.digest(Client.origin, Client.uid)
        title = "66.6 接 66.2，只检查过程"
        source = "child"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root/'state'
            _, task, _ = pipeline.note_revision(account, source, title, 'codex', {})
            output = root/'output'/'codex'/(task+'.html')
            output.parent.mkdir(parents=True)
            output.write_text('old uncensored output', encoding='utf-8')
            notes = [directory('codex'), note(source, title)]
            def render(route, source_dir, draft, html):
                html.write_bytes(draft.read_bytes())
            with (patch.object(pipeline, 'ROOT', root), patch.object(pipeline, 'STATE', state),
                  patch.object(pipeline, 'render', side_effect=render), patch.object(pipeline, 'download') as download,
                  patch.object(pipeline, 'make_draft') as generation, patch.object(pipeline.native_note, 'upload') as upload):
                self.assertEqual(pipeline.ready_tasks(Client(), options(run=False, upload=True), ['codex'], notes, {}, watch_mode=False), [])
                self.assertEqual(pipeline.cycle(Client(), options(run=False, upload=True), ['codex'], notes=notes), 0)
                upload.assert_not_called()
                self.assertEqual(pipeline.cycle(Client(), options(codex_live_search=True), ['codex'], notes=notes), 0)
                download.assert_not_called()
                generation.assert_not_called()
            rendered = output.read_text(encoding='utf-8')
            self.assertIn('先确认', rendered)
            self.assertNotIn('uncensored', rendered)
            entry = next(iter(pipeline.load(state/(account+'.json'), {}).values()))
            self.assertEqual(entry['title'], '66.6 过程检查')
            self.assertNotIn('context', entry)
            self.assertTrue(pipeline.usable_html(output, 'check', entry))
            output.write_text('modified artifact', encoding='utf-8')
            self.assertFalse(pipeline.usable_html(output, 'check', entry))
