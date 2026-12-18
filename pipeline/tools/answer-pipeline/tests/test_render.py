"""草稿解析与渲染的回归测试。

这些用例固化的是真实踩过的坑：
- 无编号题块（手写追问）曾被并进上一题并丢掉整段；
- 解析区以 `- ` 开头的行曾被误判成选项；
- 多段答案（译文）曾被压成一行；
- 答案行下方另起一段的公式曾被整行丢弃。
"""
import unittest

from answer_pipeline.render import (Layout, css_for, inline_md, parse_answers,
                                    render_block, render_body)

SAMPLE = """# 高中物理 · 测试

## 第 1 题（多选题）

如图所示，平行板电容器与理想二极管相连。

- A. 场强不变
- B. 电荷量不变

**答案**：A、B
**关键结果**：二极管让电荷量冻结。
**解析**
【第一步：分析电路】二极管只允许充电。
- 这一行在解析区，不能被当成选项。
【第二步：比较电势】$\varphi_P=-E'h<0$。
**高中范围**：平行板电容器与电势差。

## 追问：若改为 B 板接地

**答案**：判定不变。
**解析**
第一步，接地点只规定电势零点。
**高中范围**：电势与电势差。

## 第 2 题（计算题）

**答案**：
第一段译文。
第二段译文。
**解析**
略。
**高中范围**：牛顿定律。
"""


class TestParse(unittest.TestCase):
    def setUp(self):
        self.blocks = parse_answers(SAMPLE)

    def test_block_count(self):
        self.assertEqual(len(self.blocks), 3)

    def test_numbered_block(self):
        b = self.blocks[0]
        self.assertEqual(b["num"], "1")
        self.assertEqual(b["qtype"], "多选题")

    def test_unnumbered_block_is_not_merged(self):
        b = self.blocks[1]
        self.assertIsNone(b["num"])
        self.assertIn("B 板接地", b["heading"])
        self.assertTrue(b["why"], "追问块必须自带解析，不能并进上一题")

    def test_options_are_only_before_analysis(self):
        b = self.blocks[0]
        self.assertEqual(len(b["opts"]), 2)
        self.assertNotIn("这一行在解析区，不能被当成选项。", b["opts"])
        self.assertIn({"kind": "ul", "items": ["这一行在解析区，不能被当成选项。"]}, b["why"])

    def test_multi_paragraph_answer(self):
        b = self.blocks[2]
        self.assertEqual(b["answer"], ["第一段译文。", "第二段译文。"])

    def test_key_and_scope(self):
        self.assertIn("电荷量冻结", self.blocks[0]["key"])
        self.assertIn("平行板电容器", self.blocks[0]["scope"])

    def test_easy_mistake_dropped(self):
        md = "## 第 1 题（单选）\n\n**答案**：A\n**易错点**：别忘单位\n**解析**\n略\n"
        b = parse_answers(md)[0]
        self.assertFalse(any("易错点" in x for x in b["why"] + b["stem"]))


class TestRender(unittest.TestCase):
    def test_inline_md_holds_math(self):
        out = inline_md("**粗** 与 $a<b$")
        self.assertIn("<strong>粗</strong>", out)
        self.assertIn("$a&lt;b$", out, "公式内的 < 要转义，但 $ 必须保留给 KaTeX")

    def test_inline_colors_and_legacy_drafts(self):
        self.assertEqual(inline_md(':red[**important** $a<b$]'),
                         '<span style="color:#9e2636"><strong>important</strong> $a&lt;b$</span>')
        self.assertEqual(inline_md('<span style="color: #9e2636;">legacy</span>'),
                         '<span style="color:#9e2636">legacy</span>')
        self.assertEqual(inline_md('`:red[code]`'), '<code>:red[code]</code>')
        self.assertEqual(inline_md('$:red[math]$'), '$:red[math]$')
        block = parse_answers('## Examples\n\n| Color | Text |\n|---|---|\n| :blue[key] | value |', general=True)[0]
        self.assertIn('<td><span style="color:#17549a">key</span></td>', render_block(block))

    def test_literal_and_unsafe_color_tags_stay_escaped(self):
        for raw in ('<span style="color:red;background:url(x)">bad</span>',
                    '<span style="color:red" onclick="bad()">bad</span>',
                    '<img src=x onerror=bad()>', '![x](<script>)'):
            with self.subTest(raw=raw):
                out = inline_md(raw)
                self.assertNotIn('<span', out)
                self.assertNotIn('<img', out)
                self.assertNotIn('<script>', out)
                self.assertIn('&lt;', out)

    def test_answer_lines(self):
        blocks = parse_answers(SAMPLE)
        html = render_block(blocks[0])
        self.assertEqual(html.count('class="answer-line"'), 1)
        self.assertIn("<strong>答案：</strong>", html)

    def test_multi_answer_paragraph(self):
        blocks = parse_answers(SAMPLE)
        html = render_block(blocks[2])
        self.assertEqual(html.count('class="answer-line"'), 2)
        self.assertEqual(html.count("<strong>答案：</strong>"), 1)

    def test_page_break_rule(self):
        self.assertIn("break-before: page", css_for(Layout()))

    def test_analysis_font_size(self):
        self.assertIn("14pt", css_for(Layout(analysis_pt=14)))

    def test_table_formula_code_and_escaped_pipes_preserve_columns(self):
        from answer_pipeline.render import split_row

        self.assertEqual(split_row(r"| $|x|$ | `a|b` | c\|d | end |"),
                         ["$|x|$", "`a|b`", "c|d", "end"])
        self.assertEqual(split_row(r"left | right\|"), ["left", "right|"])
        html = inline_md("Price $5 and $10. Code `x=$a$`.")
        self.assertIn("Price $5 and $10. Code <code>x=$a$</code>.", html)

    def test_numbered_solution_steps_get_visual_emphasis(self):
        draft = ('## 第 1 题（计算题）\n**答案**：1。\n**解析**\n'
                 '① 由题意列式。\n$x=1$\n② 核对结果。\n')
        html = render_block(parse_answers(draft)[0])
        self.assertEqual(html.count('class="solution-step"'), 2)
        self.assertIn('class="solution-step-number">①</span>由题意列式。', html)
        self.assertIn('<p class="equation-step">$x=1$</p>', html)
        general = render_block(parse_answers('## 列表\n① 普通说明', general=True)[0])
        self.assertNotIn('solution-step', general)

    def test_math_and_physics_center_only_standalone_equations(self):
        draft = ("## 计算\n**答案**：略\n**解析**\n解释 $x=1$ 保持行内。\n"
                 "$x=1$。\n$v=v_0+at$\n**补充理解**\n### 本题思路\n先列方程，再代入。")
        block = parse_answers(draft)[0]
        for title in ("数学 · 方程", "物理 · 运动"):
            html = render_block(block, title)
            self.assertEqual(html.count('class="equation-step"'), 2)
            self.assertIn('<p>解释 $x=1$ 保持行内。</p>', html)
            self.assertIn('<h3 class="supplement-heading">补充理解</h3>', html)
            self.assertIn('<h3 class="reasoning-origin">本题思路</h3>', html)
        self.assertNotIn('class="equation-step"', render_block(block, "化学 · 方程"))
        self.assertNotIn('class="equation-step"', render_block(parse_answers(draft, general=True)[0]))
        self.assertIn('p.equation-step { text-align: center;', css_for(Layout()))

    def test_named_steps_and_reasoning_origin_only_in_schoolwork(self):
        draft = "## 椭圆题\n**答案**：见解析\n**解析**\n### 步骤 1｜根据线段比设未知数\n列出距离和。\n### 步骤 2：判断直角\n用勾股定理的逆定理。\n**补充理解**\n### 思路来源\n比例已知，实际长度未知。\n**高中范围**：几何"
        schoolwork = render_block(parse_answers(draft)[0])
        self.assertIn('<h3 class="solution-step"><span class="solution-step-number">1</span>根据线段比设未知数</h3>', schoolwork)
        self.assertIn('<h3 class="reasoning-origin">思路来源</h3>', schoolwork)
        self.assertIn('<p>列出距离和。</p>', schoolwork)
        general = render_block(parse_answers(draft, general=True)[0])
        self.assertNotIn('class="solution-step"', general)
        self.assertNotIn('class="reasoning-origin"', general)

    def test_reasoning_origin_preceding_supplement_is_placed_inside_it(self):
        draft = ("## 计算\n**答案**：略\n**解析**\n先列方程。\n"
                 "### 本题思路\n关键是把条件化为等式。\n**补充理解**\n需检查方程的定义域。\n"
                 "**高中范围**：基本方程。")
        html = render_block(parse_answers(draft)[0])
        self.assertLess(html.index('>补充理解<'), html.index('>本题思路<'))
        self.assertLess(html.index('>本题思路<'), html.index('关键是把条件化为等式。'))
        self.assertEqual(html.count('>补充理解<'), 1)

    def test_scope_blockquote(self):
        blocks = parse_answers(SAMPLE)
        html = render_block(blocks[0])
        self.assertIn('<blockquote class="scope">高中范围：', html)

    def test_one_section_per_block(self):
        body = render_body(parse_answers(SAMPLE), "标题")
        self.assertEqual(body.count('<section class="page">'), 3)
        self.assertEqual(body.count("<h2>"), 3)


if __name__ == "__main__":
    unittest.main()
