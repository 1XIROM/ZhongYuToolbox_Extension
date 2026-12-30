"""答案 Markdown -> 横版 HTML。

结构约定（与草稿格式一一对应）：
  ## 标题            一个题块，成品里是一个 <section class="page">，强制另起一页
  **答案**：...       可跨多段
  **关键结果**：...
  **解析**           之后到本块结束的段落按【第一步】式推导排版
  **高中范围**：...

只输出标准 Markdown 语义标签，不靠颜色/背景/脚本传达信息，保证打印不丢内容。
"""
from __future__ import annotations

import base64
import json
from html import escape
import os
import re
from pathlib import Path
from typing import Iterable, List, Optional

from .paths import Layout

PAGE_MARK = "\n"
DOC_TAIL = "\n</body>\n</html>\n"

_IMG_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
             ".webp": "image/webp", ".gif": "image/gif", ".svg": "image/svg+xml"}
_IMG_MAX_BYTES = 4 * 1024 * 1024


def img_tag(raw: str, alt: str = "") -> Optional[str]:
    """把 `![alt](本地路径)` 变成内嵌 base64 的 <img>，找不到文件返回 None。

    Markdown 的图片语法在成品里原本会被降级成一段替代文字（`<img>` 数为 0），
    所以图片只能手写 HTML 内嵌。这里把这一步做进渲染器：草稿照普通写法，
    渲染时读盘、转 data URI，单文件带走图片，打印与转 PDF 都不依赖外部链接。
    """
    p = Path(raw.strip())
    if not p.is_absolute():
        root = os.environ.get("ANSWER_ROOT") or os.getcwd()
        p = Path(root) / p
    try:
        if not p.is_file() or p.suffix.lower() not in _IMG_MIME:
            return None
        if p.stat().st_size > _IMG_MAX_BYTES:
            return None
        uri = "data:" + _IMG_MIME[p.suffix.lower()] + ";base64," + \
              base64.b64encode(p.read_bytes()).decode()
    except Exception:
        return None
    # 宽幅图（周期表、流程图这类）按行宽铺满，否则会被 230px 的高度上限压成
    # 一条细带子，字全糊在一起。判断依据是宽高比，不依赖具体文件名。
    # alt 里写「大图」可把高度上限从 480px 放到 600px：周期表这类信息密度高的图
    # 缩到 480 就读不清拼音与电子排布了；默认仍用 480，避免普通流程图独占一页。
    figure = re.match(r"^\{figure:(normal|large|page)\}\s*", alt)
    plot_size = ""
    if figure:
        plot_size = " plot-" + figure.group(1)
        alt = alt[figure.end():]
    tall = ""
    if "大图" in alt:
        alt = alt.replace("大图", "").strip()
        tall = " tall"
    wide = ""
    try:
        from PIL import Image as _Image
        with _Image.open(p) as _im:
            _w, _h = _im.size
        if _w and _h and (_w / _h) >= 1.35:
            wide = " wide"
    except Exception:
        pass
    cls = f' class="inline-figure{wide}{tall}{plot_size}"'
    return f'<img{cls} src="{uri}" alt="{escape(alt, quote=True)}">'


def _pt(v: float) -> str:
    return f"{v:g}pt"


def css_for(layout: Layout) -> str:
    reader = """
  .analysis { line-height: 1.5; }
  .analysis p { margin-bottom: 6px; }
  .answer-line { line-height: 1.45; border-left: 3px solid #43566d; padding-left: .55em; }
  .figure figcaption { font-size: 13pt; text-align: center; }
  .phase-next { break-after: avoid; font-size: 13pt; color: #334155; }
  .answer-phase { padding: 0; }
  .phase-next[hidden] { display: none; }
  @media print { .phase-next { break-after: auto; } }
""" if layout.reader else ""
    capacity = f"--reader-page-height: {usable_height_px(layout):g}px;" if layout.reader else ""
    return f"""
  :root {{ {capacity} }}
  @page {{ size: {layout.page_size}; margin: {layout.page_margin}; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 24px; background: {layout.page_bg};
    font-family: "Microsoft YaHei", "微软雅黑", "SimSun", sans-serif;
    color: #1b1f27; font-size: {_pt(layout.body_pt)}; line-height: {layout.line_height:g}; }}
  .doc {{ width: {layout.doc_width}; min-height: {layout.doc_min_height}; margin: 0 auto;
    padding: {layout.page_margin}; background: {layout.paper_bg};
    box-shadow: 0 12px 40px rgba(0,0,0,.45); }}
  .page {{ break-before: page; page-break-before: always; }}
  .page + .page {{ border-top: 1px dashed #c9c9c9; margin-top: 18px; padding-top: 12px; }}
  h2 {{ font-size: {_pt(layout.heading_pt)}; font-weight: 700; margin: 0 0 10px;
    padding-bottom: 5px; border-bottom: 1px solid #999; break-after: avoid; }}
  h3 {{ font-size: {_pt(layout.subheading_pt)}; font-weight: 700; margin: 14px 0 8px; break-after: avoid; }}
  p {{ margin: 0 0 9px; orphans: 2; widows: 2; }}
  ul, ol {{ margin: 0 0 10px; padding-left: 1.7em; }}
  li {{ margin: 2px 0; }}
  /* 跨页时不要把一段劈成两半：整块（答案行、解析段、列表项）要么整段留在
     上一页，要么整段移到下一页。以前没有这条，撑过一页的题会把一句话切成
     上下两页，读起来像断句。 */
  p, li, blockquote, .answer-line {{ break-inside: avoid; page-break-inside: avoid; }}
  .analysis p {{ break-inside: avoid; page-break-inside: avoid; }}
  strong {{ font-weight: 700; }}
  em {{ font-style: italic; }}
  blockquote {{ margin: 12px 0 0; padding: 5px 0 0 10px;
    border-left: 2px solid #888; color: #444; font-size: {_pt(layout.quote_pt)}; }}
  code {{ font-family: Consolas, "Courier New", monospace; font-size: .92em;
    border: 1px solid #ccc; padding: 0 2px; }}
  pre {{ border: 1px solid #ccc; padding: 8px; white-space: pre-wrap; }}
  table {{ border-collapse: collapse; width: 100%; margin: 6px 0 12px; font-size: .92em; }}
  th, td {{ border: 1px solid #8d8d8d; padding: 4px 7px; text-align: left; vertical-align: top; }}
  table {{ table-layout: fixed; }}
  th, td, pre, p {{ overflow-wrap: anywhere; }}
  th {{ font-weight: 700; }}
  .analysis:has(+ .scope) > :last-child {{ break-after: avoid; }}
  .analysis h3 + :has(+ .figure), .analysis .figure:has(+ .figure-caption) {{ break-after: avoid; }}
  /* 表格跨页时：整行不切开，表头在下一页重复一次，否则续页的表会没有列名 */
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
  thead {{ display: table-header-group; }}
  img {{ max-width: 100%; height: auto; }}
  /* 图片必须整张留在同一页：高度已封顶（≤560px，单页可用约 680px），
     但若恰好落在页底，仍会被切开——加 avoid 让整张图顺延到下一页。 */
  img.inline-figure {{ display: block; margin: 10px auto; max-height: 230px;
    border: 1px solid #ddd; break-inside: avoid; page-break-inside: avoid; }}
  /* 图片单独成段时，包裹它的 <p> 也要整段顺延，否则图片照样从中间被切开 */
  p:has(> img.inline-figure) {{ break-inside: avoid; page-break-inside: avoid; }}
  /* 整段只有一张图时的块级容器：avoid 真正生效的那一层 */
  .figure {{ break-inside: avoid; page-break-inside: avoid; }}
  /* 宽图（周期表、流程图）：按版心宽度等比放大，但高度封顶 480px，
     否则一张图会独占一页、把前后文字挤成孤行。 */
  img.inline-figure.wide {{ max-height: 440px; width: auto; max-width: 100%; }}
  img.inline-figure.wide.tall {{ max-height: 560px; }}
  img.inline-figure.plot-normal {{ width: auto; max-width: 65%; max-height: 380px; }}
  img.inline-figure.plot-large {{ width: auto; max-width: 85%; max-height: 510px; }}
  img.inline-figure.plot-page {{ width: auto; max-width: 100%; max-height: 640px; }}
  hr {{ border: 0; border-top: 1px solid #ccc; margin: 14px 0; }}
  .answer-line {{ font-size: {_pt(layout.answer_pt)}; }}
  .analysis {{ font-size: {_pt(layout.analysis_pt)}; line-height: 1.6; }}
  .analysis p {{ margin: 0 0 10px; }}
  p.equation-step {{ text-align: center; margin: .28em 0 .45em;
    break-inside: avoid; page-break-inside: avoid; }}
  .analysis .supplement-heading {{ break-after: avoid; page-break-after: avoid; }}
  .analysis .solution-step {{ margin: .72em 0 .42em; padding: .23em .55em;
    font-size: 1.02em; font-weight: 700; color: #173753; background: #eaf2f9;
    border-left: .2em solid #286092; break-inside: avoid; break-after: avoid; page-break-after: avoid;
    -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  .solution-step-number {{ display: inline-block; min-width: 1.55em; line-height: 1.45;
    padding: 0 .22em; border-radius: .2em; text-align: center; font-size: .88em;
    font-weight: 700; background: #245480; color: #fff; margin-right: .52em; }}
  .analysis .reasoning-origin {{ margin-bottom: .45em; padding: .24em .55em; border-left: .2em solid #29725e;
    color: #164d3d; background: #eaf5ef; break-after: avoid; page-break-after: avoid;
    -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
  sub, sup {{ font-size: .8em; }}
  .katex {{ font-size: 1.06em; white-space: nowrap; }}
  .katex-display {{ margin: 8px 0; }}
  .katex .mord, .katex .mbin, .katex .mrel {{ white-space: nowrap; }}
  @media print {{
    body {{ background: #fff; padding: 0; }}
    .doc {{ width: auto; min-height: 0; margin: 0; padding: 0;
      background: transparent; box-shadow: none; }}
    .page + .page {{ border-top: 0; margin-top: 0; padding-top: 0; }}
  }}
""" + reader


def doc_head(title: str, layout: Layout, extra_css: str = "") -> str:
    return (
        '<!DOCTYPE html>\n<html lang="zh-CN">\n<head>\n<meta charset="UTF-8">\n'
        f'<title>{title}</title>\n<style>\n' + css_for(layout) + "\n" + extra_css + "\n</style>\n"
        '</head>\n<body>\n'
    )


_TEXT_COLORS = {
    "red": "#9e2636", "blue": "#17549a", "green": "#23754a",
    "orange": "#9a4d08", "purple": "#70409b", "gray": "#555f69",
}
_COLOR_NAME = "|".join(_TEXT_COLORS)
_COLOR_VALUE = rf"(?:#[0-9a-f]{{6}}|#[0-9a-f]{{3}}|{_COLOR_NAME})"
_INLINE_COLOR = re.compile(rf":({_COLOR_NAME})\[([^\]\n]+)\]", re.I)
_LEGACY_COLOR = re.compile(
    rf"""<span\s+style\s*=\s*(["'])\s*color\s*:\s*({_COLOR_VALUE})\s*;?\s*\1\s*>([^\n]*?)</span\s*>""",
    re.I,
)


CODE = re.compile(r"(?P<tick>`+)(?!`)[^\n]*?(?<!`)(?P=tick)(?!`)")
MATH = re.compile(r"(?<!\\)\$\$[\s\S]+?\$\$|(?<![\\$])\$(?![\s$])[^$`\n]+?(?<![\\\s])\$(?![\d$])")
PROTECTED = re.compile(f"{CODE.pattern}|{MATH.pattern}")
FENCE = re.compile(r"^(`{3,}|~{3,})")


def inline_md(text: str) -> str:
    """极简行内 Markdown；$...$ 公式与图片先摘出来，避免被加粗/代码规则改写。"""
    spans: List[str] = []
    imgs: List[str] = []
    tags: List[str] = []

    def hold_tag(tag):
        tags.append(tag)
        return f"\x02{len(tags) - 1}\x02"

    def color(value, content):
        value = value.lower()
        value = _TEXT_COLORS.get(value, value)
        return hold_tag(f'<span style="color:{value}">') + content + hold_tag("</span>")

    def hold(m):
        spans.append(m.group(0))
        return f"\x00{len(spans) - 1}\x00"

    def hold_img(m):
        tag = img_tag(m.group(2), m.group(1))
        imgs.append(tag if tag else escape(m.group(0), quote=False))
        return f"\x01{len(imgs) - 1}\x01"

    text = text.translate({0: None, 1: None, 2: None})
    text = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", hold_img, text)
    text = PROTECTED.sub(lambda m: hold_tag("<code>" + escape(
        m[0][len(m["tick"]):-len(m["tick"])], quote=False) + "</code>") if m["tick"] else hold(m), text)
    text = _LEGACY_COLOR.sub(lambda m: color(m[2], m[3]), text)
    text = _INLINE_COLOR.sub(lambda m: color(m[1], m[2]), text)
    text = escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"<em>\1</em>", text)
    for i, tag in enumerate(tags):
        text = text.replace(f"\x02{i}\x02", tag)
    for i, s in enumerate(spans):
        s = s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        # 行内公式里的 `![…](…)` 不该被当图片，也不会成为占位符，无需处理
        text = text.replace(f"\x00{i}\x00", s)
    for i, tag in enumerate(imgs):
        text = text.replace(f"\x01{i}\x01", tag)
    return text


def is_table_sep(line: str) -> bool:
    return bool(re.match(r"^\|?[\s:-]*-{3,}[\s:|-]*\|?$", line)) and "-" in line


def split_row(line: str) -> List[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    cells = []
    end = 0
    protected = iter(PROTECTED.finditer(s))
    span = next(protected, None)
    for sep in re.finditer(r"(?<!\\)(?:\\\\)*\|", s):
        pos = sep.end() - 1
        while span and span.end() <= pos:
            span = next(protected, None)
        if span and span.start() <= pos:
            continue
        cells.append(s[end:pos].strip())
        end = pos + 1
    if end != len(s) or not cells:
        cells.append(s[end:].strip())
    return [re.sub(r"\\\||" + PROTECTED.pattern, lambda m: m[0] if m[0] != r"\|" else "|", c)
            for c in cells]


MATH_INPUT = re.compile(r"(?<!\\)\$\$([^$]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)|"
                        r"(?<![\\$])\$(?![\s$])([^$`\n]+?(?:\n(?![ \t]*(?:\n|#|\*\*|```|~~~))[^$`\n]+?)+)(?<!\\)\$(?![\d$])")


def prose_paragraphs(text):
    """Yield Markdown chunks, protecting fenced examples and paragraph boundaries."""
    fence = None
    for part in re.split(r"(?m)(^\s*(?:`{3,}|~{3,})[^\n]*\n?|\n[ \t]*\n)", text):
        marker = FENCE.match(part.lstrip())
        if marker:
            if fence and marker[0].startswith(fence) and not part.lstrip()[len(marker[0]):].strip():
                fence = None
            else:
                fence = fence or marker[0]
            yield False, part
        else:
            yield fence is None, part


def normalize_md(md_text: str) -> tuple:
    """把常见的写法偏差就地修正，返回 (修正后的文本, 修正说明列表)。

    这些偏差以前要么被 lint 判死、要么静默丢内容，每踩一次就要重写草稿再
    重渲一轮。能无歧义改对的就不该让作者重来：

      - `$$...$$`、`\\[...\\]`、`\\(...\\)` 一律收敛为行内 `$...$`
      - `**解析：**` 这类把冒号包进星号的标签改成 `**解析**：`
      - 标题里的 `$` 去掉（标题按纯文字输出，留着只会变成源码）
      - 以 `A．` 开头、没写 `- ` 的选项补上列表前缀

    只改内存里的文本，不写回草稿文件；函数是幂等的，重复调用不会再改。
    """
    fixes: List[str] = []
    out = md_text

    count = 0

    def flatten(match):
        groups = match.groups()[1:]
        source = match[0]
        nonlocal count
        tex = next((group for group in groups if group is not None), None)
        if tex is None:
            return source
        if groups[3] and not re.search(r"[\\_^=]|[+−<>]", tex):
            return source
        count += 1
        # Retain explicit TeX line breaks and alignment; remove Markdown line breaks.
        return "$" + re.sub(r"\s*\n\s*", " ", tex).strip() + "$"

    out = "".join(
        (re.sub(CODE.pattern + "|" + MATH_INPUT.pattern + "|" + MATH.pattern,
                lambda m: m[0] if m["tick"] else flatten(m), part) if prose else part)
        for prose, part in prose_paragraphs(md_text)
    )
    if count:
        fixes.append(f"{count} 处公式边界或换行已归一")

    def tidy(part):
        part, k = re.subn(r"\*\*(答案|解析|高中范围|关键结果)\s*[：:]\s*\*\*[ \t]*[：:]?[ \t]*",
                          lambda m: f"**{m[1]}**：", part)
        if k:
            fixes.append(f"{k} 处标签写法归一（冒号移出星号）")
        lines = []
        for line in part.splitlines(keepends=True):
            if line.startswith("## ") and "$" in line:
                line = line.replace("$", "")
                fixes.append("标题里的 `$` 已去掉（标题按纯文字输出）")
            stripped = line.strip()
            if len(stripped) <= 60 and re.match(r"^[A-DＡ-Ｄ][．.、]\s*\S", stripped):
                line = "- " + line.lstrip()
                fixes.append("补了选项列表前缀")
            lines.append(line)
        return "".join(lines)

    out = "".join(tidy(part) if prose else part for prose, part in prose_paragraphs(out))

    return out, fixes


def _strip_answer_label(line: str) -> str:
    """剥掉答案标签，兼容 `**答案**：x`、`**答案：**x`、`**答案**` 三种写法。

    旧正则只剥 `**答案`，遇到 `**答案**：` 会留下一个冒号，
    成品里就成了「答案：：」。
    """
    v = re.sub(r"^\*\*答案\s*[：:]\s*\*\*", "", line)
    v = re.sub(r"^\*\*答案\*\*", "", v)
    v = re.sub(r"^[：:]\s*", "", v)
    return v.replace("**", "").strip()


def parse_answers(md_text: str, *, general: bool = False) -> List[dict]:
    """按 `## 标题` 切题块。

    `## 第 N 题（题型）` 是常规形态；`## 追问：…` 这类无编号的补充块
    同样单独成块（例如题目旁边手写的第二问），不会被并进上一题。
    """
    parts = []
    part = ""
    for prose, chunk in prose_paragraphs(md_text):
        sections = re.split(r"(?=^## )", chunk, flags=re.M) if prose else [chunk]
        part += sections[0]
        for segment in sections[1:]:
            parts.append(part)
            part = segment
    parts.append(part)
    blocks = []
    for part in parts:
        heading = re.match(r"^## (.+?)\s*\n", part)
        if not heading:
            continue
        title_text = heading.group(1).strip()
        head = re.match(r"第\s*(\d+)\s*题[（(]([^）)]+)[）)]", title_text)
        if general:
            head = None
        block = {"num": head.group(1) if head else None,
                 "qtype": head.group(2) if head else None,
                 "heading": title_text,
                 "stem": [], "opts": [], "answer": [], "key": "", "why": [],
                 "quotes": [], "scope": "", "general": general}
        mode = "why" if general else "stem"
        block["auxiliary"] = not general and not any(
            re.match(r"^\s*\*\*(?:答案|解析)(?:[：:]\s*)?\*\*", line)
            for prose, chunk in prose_paragraphs(part[heading.end():]) if prose for line in chunk.splitlines()
        )
        if block["auxiliary"]:
            mode = "why"
        raw_lines = part[heading.end():].splitlines()
        i = 0
        while i < len(raw_lines):
            raw = raw_lines[i]
            i += 1
            line = raw.strip()
            if not line or line == "---":
                # 题干里的空行保留为段落分隔：英语、语文的长题干分段后
                # 才不会挤成一整块；其他区域仍按原样跳过。
                if not line and mode == "stem" and block["stem"] and block["stem"][-1] != "":
                    block["stem"].append("")
                continue
            # 旧草稿可能残留「易错点」段落，按最新要求一律不输出
            if not general and re.match(r"^(\*\*)?(【)?易错点", line):
                continue
            if marker := FENCE.match(line):
                code = []
                while i < len(raw_lines):
                    raw = raw_lines[i]
                    i += 1
                    if re.fullmatch(re.escape(marker[0][0]) + "{" + str(len(marker[0])) + ",}", raw.strip()):
                        break
                    code.append(raw)
                block["why"].append({"kind": "code", "text": "\n".join(code)})
                continue
            if line.startswith("> "):
                block["quotes"].append(line[2:].strip())
                continue
            if line.startswith("- ") and mode in ("stem", "opts"):
                block["opts"].append(line[2:])
                mode = "opts"
                continue
            if mode in ("stem", "opts") and re.match(r"^[A-DＡ-Ｄ][．.、]\s*\S", line):
                block["opts"].append(line)
                mode = "opts"
                continue
            if not general and line.startswith("**答案"):
                val = _strip_answer_label(line)
                if val:
                    block["answer"].append(val)
                mode = "ans"
                continue
            if not general and line.startswith("**关键结果**"):
                block["key"] = re.sub(r"^\*\*关键结果\*\*[：:]\s*", "", line).strip()
                mode = "key"
                continue
            if not general and line.startswith("**解析**"):
                # `**解析**：正文` 这种写在标签同一行的草稿很常见，
                # 旧逻辑只切模式、把冒号后的正文整段丢掉，成品里解析凭空缺一段。
                rest = re.sub(r"^\*\*解析\*\*\s*[：:]?\s*", "", line).strip()
                if rest:
                    block["why"].append(rest)
                mode = "why"
                continue
            if not general and (supplement := re.fullmatch(r"(?:\*\*补充理解\*\*|###\s+补充理解)\s*(?:[：:]\s*)?(.*)", line)):
                block["why"].append("### 补充理解")
                if supplement[1]:
                    block["why"].append(supplement[1])
                mode = "why"
                continue
            if not general and line.startswith("**高中范围**"):
                block["scope"] = re.sub(r"^\*\*高中范围\*\*[：:]\s*", "", line).strip()
                mode = "scope"
                continue
            # 表格：当前行以 | 开头、下一行是分隔行（|---|）
            if line.startswith("|") and i < len(raw_lines) and is_table_sep(raw_lines[i].strip()):
                rows = [split_row(line)]
                i += 1
                while i < len(raw_lines) and raw_lines[i].strip().startswith("|"):
                    rows.append(split_row(raw_lines[i].strip()))
                    i += 1
                block["why"].append({"kind": "table", "rows": rows})
                continue

            # 无序列表（非选项区的 `- `）
            if line.startswith("- ") and mode not in ("stem", "opts"):
                items = [line[2:].strip()]
                while i < len(raw_lines) and raw_lines[i].strip().startswith("- "):
                    items.append(raw_lines[i].strip()[2:].strip())
                    i += 1
                block["why"].append({"kind": "ul", "items": items})
                continue

            # 有序列表 `1. ` / `1、`
            m = re.match(r"^\d+[.、]\s*(.+)$", line)
            if m and mode not in ("stem", "opts"):
                items = [m.group(1).strip()]
                while i < len(raw_lines):
                    m2 = re.match(r"^\d+[.、]\s*(.+)$", raw_lines[i].strip())
                    if not m2:
                        break
                    items.append(m2.group(1).strip())
                    i += 1
                block["why"].append({"kind": "ol", "items": items})
                continue

            if mode == "stem":
                block["stem"].append(line)
            elif mode == "opts":
                block["opts"][-1] += " " + line
            elif mode == "ans":
                block["answer"].append(line)
            elif mode == "why":
                block["why"].append(line)
            elif mode == "scope":
                block.setdefault("trailing_notes", []).append(line)
        if not (general or block["auxiliary"]):
            # Some drafts put the thought summary immediately before its parent heading.
            # Move the heading above that summary without moving or rewriting prose.
            why = block["why"]
            if "### 补充理解" in why:
                supplement = why.index("### 补充理解")
                preceding = next((i for i in range(supplement - 1, -1, -1)
                                  if isinstance(why[i], str) and why[i].startswith("### ")), None)
                if preceding is not None and why[preceding] in ("### 本题思路", "### 思路来源"):
                    why.insert(preceding, why.pop(supplement))
        blocks.append(block)
    return blocks


SUBQUESTION = re.compile(r"^###\s+(?:第\s*[（(]?(?:[2-9]|[1-9]\d+|[二三四五六七八九十]+)[）)]?\s*问|[（(](?:[2-9]|[1-9]\d+)[）)])")


EQUATION_LINE = re.compile(r"(?:" + MATH.pattern + r")(?:[\s，,；;、]+(?:" + MATH.pattern + r"))*[\s，,。.;；]*")
OTHER_SUBJECT = re.compile(r"^(?:化学|语文|英语|生物|地理|历史|政治)(?=\s|[·：:]|$)")


def render_block(b: dict, title: str = "", *, reader_index=None) -> str:
    head = f'第 {b["num"]} 题（{b["qtype"]}）' if b.get("num") else inline_md(b["heading"])
    if title:
        head = f'{inline_md(title)} · {head}'
    out = ['<section class="page">']
    phases = []
    center_equations = (not (b.get("general") or b.get("auxiliary"))
                        and not OTHER_SUBJECT.match(b["heading"]) and not OTHER_SUBJECT.match(title))

    def paragraph(text, cls=""):
        if center_equations and EQUATION_LINE.fullmatch(text):
            cls = (cls + " equation-step").strip()
        attr = f' class="{cls}"' if cls else ""
        return f'<p{attr}>{inline_md(text)}</p>'

    def phase(label):
        name = f"reader-{reader_index}-{len(phases)}"
        phases.append((name, label))
        out.append(f'<div class="answer-phase" style="page:{name}">')

    if reader_index is not None:
        phase(b["heading"])
    out.append(f'  <h2>{head}</h2>')
    if b["stem"]:
        paras, cur = [], []
        for seg in b["stem"]:
            if seg == "":
                if cur:
                    paras.append(" ".join(cur))
                    cur = []
            else:
                cur.append(seg)
        if cur:
            paras.append(" ".join(cur))
        for para in paras:
            out.append(f'  <p>{inline_md(para)}</p>')
    if b["opts"]:
        out.append('  <ul>' + ''.join(f'<li>{inline_md(o)}</li>' for o in b["opts"]) + '</ul>')
    if not (b.get("general") or b.get("auxiliary")):
        ans = b["answer"]
        if ans:
            out.append(f'  <p class="answer-line"><strong>答案：</strong>{inline_md(ans[0])}</p>')
        for extra in ans[1:]:
            out.append("  " + paragraph(extra, "answer-line"))
        if b["key"]:
            out.append(f'  <p><strong>关键结果：</strong>{inline_md(b["key"])}</p>')
        out.append('  <h3>解析</h3>')
    out.append('  <div class="analysis">')
    # 有序列表跨段落续号：草稿里 `1.` `2.` `3.` 之间空一行是合法 Markdown
    # （松散列表），但 parse_answers() 会把每条拆成独立的 ol 项；这里记住
    # 上一个列表结束的编号，后续 ol 用 start= 接着数，否则每条都从 1 开始，
    # 印出来就是「1. 1. 1. 1.」。遇到段落/表格/无序列表则重新从 1 计。
    ol_next = 0
    for w in b["why"]:
        if reader_index is not None and isinstance(w, str) and SUBQUESTION.match(w):
            out.append(f'    <p class="phase-next">下页 · {inline_md(w[4:])}</p>')
            out.extend(('  </div>', '</div>'))
            phase(f'{b["heading"]}（续） · {w[4:]}')
            out.append('  <div class="analysis">')
        if isinstance(w, dict):
            kind = w.get("kind")
            if kind == "code":
                ol_next = 0
                out.append(f'    <pre><code>{escape(w["text"])}</code></pre>')
            elif kind == "table":
                ol_next = 0
                head, *body = w["rows"]
                out.append('    <table><thead><tr>' +
                           ''.join(f'<th>{inline_md(c)}</th>' for c in head) +
                           '</tr></thead><tbody>')
                for r in body:
                    out.append('      <tr>' + ''.join(f'<td>{inline_md(c)}</td>' for c in r) + '</tr>')
                out.append('    </tbody></table>')
            elif kind == "ul":
                ol_next = 0
                out.append('    <ul>' + ''.join(f'<li>{inline_md(x)}</li>' for x in w["items"]) + '</ul>')
            elif kind == "ol":
                start = ol_next + 1
                attr = f' start="{start}"' if start > 1 else ""
                out.append(f'    <ol{attr}>' + ''.join(f'<li>{inline_md(x)}</li>' for x in w["items"]) + '</ol>')
                ol_next += len(w["items"])
            continue
        ol_next = 0
        # 整段只有一张图时用块级容器包住：Chrome 打印对 <img> 自身的
        # break-inside 不买账，只有外层块级盒子设了 avoid，图才会整张顺延。
        if not (b.get("general") or b.get("auxiliary")) and (step := re.fullmatch(
                r"###\s+步骤\s*([1-9]\d?)\s*[｜|:：]\s*(\S.*)", w)):
            out.append(f'    <h3 class="solution-step"><span class="solution-step-number">{step[1]}</span>'
                       f'{inline_md(step[2])}</h3>')
        elif w == "### 补充理解" and not (b.get("general") or b.get("auxiliary")):
            out.append('    <h3 class="supplement-heading">补充理解</h3>')
        elif w in ("### 思路来源", "### 本题思路") and not (b.get("general") or b.get("auxiliary")):
            out.append(f'    <h3 class="reasoning-origin">{w[4:]}</h3>')
        elif w.startswith("### ") and (b.get("general") or b.get("auxiliary") or w[4:].strip().rstrip(":：") != "解析"):
            out.append(f'    <h3>{inline_md(w[4:])}</h3>')
        elif w.startswith("### ") and not (b.get("general") or b.get("auxiliary")):
            continue
        elif re.fullmatch(r"\s*!\[[^\]]*\]\([^)]+\)\s*", w):
            out.append(f'    <div class="figure">{inline_md(w)}</div>')
        elif not (b.get("general") or b.get("auxiliary")) and (step := re.match(
                r"^([①②③④⑤⑥⑦⑧⑨⑩])\s*(.*)$", w)):
            out.append(f'    <h3 class="solution-step"><span class="solution-step-number">{step[1]}</span>'
                       f'{inline_md(step[2])}</h3>')
        else:
            out.append("    " + paragraph(w))
    out.append('  </div>')
    for q in b.get("quotes", []):
        out.append(f'  <blockquote>{inline_md(q)}</blockquote>')
    if b["scope"]:
        out.append(f'  <blockquote class="scope">高中范围：{inline_md(b["scope"])}</blockquote>')
    for note in b.get("trailing_notes", ()):
        out.append(f"  <p>{inline_md(note)}</p>")
    if phases:
        out.append('</div>')
        rules = []
        for name, label in phases:
            # CSS string escaping also prevents labels from ending the style element.
            label = json.dumps(label.replace("<", "‹")[:55], ensure_ascii=False)
            rules.append(f'@page {name} {{ @bottom-left {{ content: {label}; font: 9pt "Microsoft YaHei"; }} '
                         '@bottom-right { content: "第 " counter(page) " 页"; font: 9pt "Microsoft YaHei"; } }')
        out.insert(1, '<style>' + '\n'.join(rules) + '</style>')
    out.append('</section>')
    return '\n'.join(out) + '\n'


def render_body(blocks: Iterable[dict], title: str = "", *, reader=False) -> str:
    body = PAGE_MARK.join(render_block(b, title, reader_index=i if reader else None)
                          for i, b in enumerate(blocks))
    return '<div class="doc">\n' + body + '\n</div>'


def read_title(md_text: str) -> str:
    lines = md_text.splitlines()
    if lines and lines[0].startswith("# "):
        return lines[0][2:].strip()
    return ""


def lint_md(md_text: str, *, general: bool = False) -> tuple:
    """渲染前体检草稿：把会被静默吞掉/漏渲染的写法一次性报出来。

    这些坑以前都是渲染完、跑 check、再截图才发现的，每踩一次就要多一轮
    render（3～4 秒）+ 一次人工核对。放到渲染前，改一稿就能全改对。

    返回 (fatal, warn)：fatal 会直接让成品结构坏掉，渲染也是白渲；
    warn 只是提醒，成品仍可交付。
    """
    fatal: List[str] = []
    warn: List[str] = []
    lines = md_text.splitlines()

    heads = [(i + 1, ln[3:].strip()) for i, ln in enumerate(lines) if ln.startswith("## ")]
    if not heads:
        fatal.append("没有 `## 标题` 行，一个题块都切不出来")
    for no, h in heads:
        if "$" in h:
            fatal.append(f"第 {no} 行标题里有 `$`：标题按纯文字输出，公式不会渲染，成品会残留 $ 源码")

    for i, ln in enumerate(lines if not general else (), 1):
        s = ln.strip()
        # `**答案：**` 是历史写法，_strip_answer_label 专门兼容过，能正常解析，
        # 所以只提醒统一；解析/高中范围/关键结果 的冒号包在 ** 里就真的读不到，
        # 内容会被当成题干或直接丢掉，必须判死。
        if re.match(r"^\*\*答案\s*[：:]\s*\*\*", s):
            warn.append(f"第 {i} 行 `**答案：**` 能解析，但建议统一写成 `**答案**：`")
        for lab in ("解析", "高中范围", "关键结果"):
            if re.match(r"^\*\*" + lab + r"\s*[：:]\s*\*\*", s):
                fatal.append(f"第 {i} 行 `**{lab}：**` 把冒号包进了 `**`，该标签不会被识别（"
                             f"内容会被当成题干），要写成 `**{lab}**：`")
        if re.match(r"^(\*\*)?(【)?易错点", s):
            warn.append(f"第 {i} 行有「易错点」段落，按最新要求会被丢弃")
        if re.match(r"^[A-DＡ-Ｄ][．.、]", s):
            warn.append(f"第 {i} 行像选项但没写 `- ` 前缀，建议统一写成 `- A．…`")

    table = 0
    offset = 0
    for prose, paragraph in prose_paragraphs(md_text):
        raw = paragraph.splitlines()
        if prose:
            width = 0
            for i, line in enumerate(raw):
                label = offset + i + 1
                line = line.strip()
                if line.startswith("|") and i + 1 < len(raw) and is_table_sep(raw[i + 1].strip()):
                    table += 1
                    width = len(split_row(line))
                elif width and line.startswith("|"):
                    columns = len(split_row(line))
                    if columns != width:
                        fatal.append(f"第 {table} 张表第 {label} 行有 {columns} 列，表头有 {width} 列")
                else:
                    width = 0
                plain = PROTECTED.sub("", line)
                if re.search(r"(?<!\\)\$[^\n]*\\[A-Za-z]|\\(?:dfrac|frac|sqrt|begin|end)\b", plain):
                    fatal.append(f"第 {label} 行存在未闭合或未标记的数学公式")
        offset += paragraph.count("\n")

    if not general and not any(re.match(r"^\s*\*\*答案", ln) for ln in lines):
        fatal.append("整篇没有 `**答案**` 行")
    if not general and not any(re.match(r"^\s*\*\*解析", ln) for ln in lines):
        fatal.append("整篇没有 `**解析**` 行")
    if not general and not any(re.match(r"^\s*\*\*高中范围", ln) for ln in lines):
        warn.append("整篇没有 `**高中范围**` 行，check 会判缺内容")
    return fatal, warn


def usable_height_px(layout: Layout) -> float:
    """一页能放多高的内容（像素，96dpi）。

    A4 横版高 210mm，减掉上下页边距。屏幕上 section 宽度已被 .doc 的
    左右 padding 压到与打印一致，所以高度可以直接拿打印值比。
    """
    def mm(v: str) -> float:
        m = re.match(r"([\d.]+)\s*(mm|cm|in|pt|px)?", v.strip())
        if not m:
            return 0.0
        n, unit = float(m.group(1)), (m.group(2) or "mm")
        return {"mm": n, "cm": n * 10, "in": n * 25.4,
                "pt": n * 25.4 / 72, "px": n * 25.4 / 96}[unit]

    page_h = 210.0 if "landscape" in layout.page_size.lower() else 297.0
    vals = [mm(x) for x in layout.page_margin.split()] or [0.0]
    if len(vals) == 1:
        top = bottom = vals[0]
    elif len(vals) == 2:
        top, bottom = vals
    else:
        top, bottom = vals[0], vals[2]
    return max(0.0, (page_h - top - bottom) / 25.4 * 96)


def build_html(md_text: str, title: str, layout: Layout,
               prerendered_body: Optional[str] = None,
               extra_css: str = "") -> str:
    # 兜底再修一次：render 走 _render_one 时已经修过并打印了明细，
    # 这里照顾直接调 build_html 的入口（幂等，不会二次改坏）。
    md_text, _ = normalize_md(md_text)
    blocks = parse_answers(md_text)
    body = prerendered_body if prerendered_body is not None else render_body(blocks, title, reader=layout.reader)
    return doc_head(title, layout, extra_css) + body + DOC_TAIL
