import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import learning
import pipeline
import task_deadline
import workbuddy
from answer_pipeline.render import normalize_md, parse_answers


class RecentRegression(unittest.TestCase):
    def test_long_last_option_and_continuation_are_not_discarded(self):
        long_option = "D. " + "每生成标准状况下" * 8 + r" $\ce{O2}$ 就有 $\ce{H+}$ 迁移。"
        original = ("# 化学 · 反应\n\n## 第 1 题（多选题）\n题干\n"
                    "A. 第一项\nB. 第二项\nC. 第三项\n" + long_option + "\n其余条件不变。\n"
                    "**答案**：D\n**解析**\nA 项：仅在解析中。\n")
        draft, _ = normalize_md(original)
        row, = parse_answers(draft)
        self.assertEqual(len(row["opts"]), 4)
        self.assertEqual(row["opts"][-1], long_option + " 其余条件不变。")
        self.assertIn("A 项：仅在解析中。", row["why"])

    def test_rich_markdown_with_formula_and_plot_is_detected_and_validated(self):
        raw = (learning.CHECK_MARKER + "\n"
               + "\n".join(f"### {heading}\n原式 $x<y$ 属于约束，不是结论。\n"
                           for heading in learning.CHECK_SECTIONS)
               + '```plot\n{"x":[0,3],"y":[0,3],"curves":[{"expr":"x"}]}\n```\n')
        self.assertEqual(learning.draft_mode(raw), "check")
        prepared = learning.markdown(raw, "check", legacy=False)
        self.assertTrue(prepared.startswith("<!-- format: general -->"))
        for heading in learning.CHECK_SECTIONS:
            self.assertIn("### " + heading, prepared)
        self.assertIn('"expr":"x"', prepared)
        with self.assertRaisesRegex(ValueError, "第 .* 行"):
            learning.markdown(raw.replace("原式", "<script>"), "check")
        with self.assertRaisesRegex(ValueError, "章节"):
            learning.markdown(raw.replace(learning.CHECK_SECTIONS[1], "额外章节"), "check")
        with self.assertRaises(ValueError):
            learning.markdown(raw, "hint1")

    def test_workbuddy_repairs_async_preserves_draft_and_does_not_repeat_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            state = root / "state"
            original = root / "drafts" / "workbuddy" / (("1" * 20) + ".md")
            original.parent.mkdir(parents=True)
            original.write_text("原稿", encoding="utf-8")
            other = "2" * 20
            queue = state / "workbuddy-ready" / "account"
            entry = {}
            persisted = []
            def validate(path, *, repaired=False):
                if path.read_text(encoding="utf-8") != "修复":
                    raise pipeline.DraftRenderError("草稿第 9 行：公式未闭合")
            def render():
                return workbuddy.render_repair(
                    root, state, "account", original, entry, lambda: persisted.append(json.dumps(entry)),
                    validate, pipeline.DraftRenderError, pipeline.repair_diagnostic, "", timeout=100)

            self.assertFalse(render())
            job = entry["workbuddy_repair"]["job"]
            message = queue / (job + ".md")
            self.assertIn("草稿第 9 行：公式未闭合", message.read_text(encoding="utf-8"))
            self.assertTrue(workbuddy.waiting_repair(original, entry))
            self.assertEqual(original.read_text(encoding="utf-8"), "原稿")
            pipeline.save(state / "account-workbuddy.json", {"enabled": True})
            with (patch.object(workbuddy, "desktop_adapter") as adapter,
                  patch.object(workbuddy, "find_bound", return_value=123),
                  patch.object(workbuddy.windows_integrity, "current", return_value=None)):
                adapter.return_value.send_message.return_value = (True, "")
                def scan():
                    workbuddy.dispatcher(root, state, "account", pipeline.load, pipeline.save,
                                         eligible=lambda: {original.stem, other})()
                scan()
                scan()  # A restarted dispatcher uses the existing receipt.
                adapter.return_value.send_message.assert_called_once()
                self.assertIn("第 9 行", adapter.return_value.send_message.call_args.args[0])
                (queue / (other + ".md")).write_text("另一条任务", encoding="utf-8")
                scan()
                self.assertEqual(adapter.return_value.send_message.call_count, 2)
            workbuddy.reply_path(original, job).write_text("修复", encoding="utf-8")
            self.assertTrue(render())
            self.assertEqual(original.read_text(encoding="utf-8"), "修复")
            self.assertNotIn("workbuddy_repair", entry)

    def test_workbuddy_stops_after_two_and_honors_existing_deadline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            draft = root / (("3" * 20) + ".md")
            draft.write_text("原稿", encoding="utf-8")
            entry = {}
            def validate(*args, **kwargs):
                raise pipeline.DraftRenderError("缺少题块")
            def render():
                return workbuddy.render_repair(
                    root, root, "account", draft, entry, lambda: None, validate,
                    pipeline.DraftRenderError, pipeline.repair_diagnostic, "", timeout=100)
            for attempt in (1, 2):
                self.assertFalse(render())
                state = entry["workbuddy_repair"]
                self.assertEqual(state["attempts"], attempt)
                workbuddy.reply_path(draft, state["job"]).write_text("" if attempt == 1 else "坏稿", encoding="utf-8")
            with self.assertRaises(workbuddy.RepairExhausted):
                render()
            self.assertTrue(entry["workbuddy_repair"]["failed"])
            self.assertEqual(draft.read_text(encoding="utf-8"), "原稿")
            entry["workbuddy_repair"].update(deadline=time.time() - 1)
            with self.assertRaises(task_deadline.Expired):
                render()


if __name__ == "__main__":
    unittest.main()
