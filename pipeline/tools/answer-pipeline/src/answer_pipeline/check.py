"""成品自检与发布。

这套校验是整条管线的闸门：放进 output 的每一份都必须过这一关。
它不依赖浏览器，只看结构，因此可以在任何环境下快速跑完。
"""
from __future__ import annotations

from html import unescape
import re
import shutil
from pathlib import Path
from typing import List, Optional, Tuple

from .paths import Config

# 必须出现的语义标签：缺任何一个都说明草稿结构跑偏了
REQUIRED_LABELS = ("答案：", "解析", "高中范围")

RULE_COUNT = 11


def math_expected(md_path: Optional[str]) -> int:
    """统计草稿里的公式个数，用于核对渲染后节点数是否够。

    要按「修正后」的文本数：标题里的 `$` 会被 normalize_md 去掉（标题按
    纯文字输出），若仍按原稿计数，会永远多算一个、把正常成品判成未通过。
    """
    if not md_path:
        return 0
    try:
        text = Path(md_path).read_text(encoding="utf-8")
    except Exception:
        return 0
    from .render import normalize_md, PROTECTED, prose_paragraphs
    text, _ = normalize_md(text)
    return sum(not match["tick"] for prose, part in prose_paragraphs(text) if prose
               for line in part.splitlines() if not line.startswith(("# ", "## "))
               for match in PROTECTED.finditer(line))


def check_html(html_path, md_path: Optional[str] = None, *, general: bool = False) -> Tuple[bool, List[str], dict]:
    p = Path(html_path)
    problems: List[str] = []
    stats: dict = {}
    if not p.exists():
        return False, [f"文件不存在：{p}"], stats

    raw = p.read_text(encoding="utf-8")
    stats["kb"] = round(len(raw.encode("utf-8")) / 1024, 1)
    body = re.sub(r"<style[\s\S]*?</style>", "", raw)
    text = re.sub(r"<[^>]+>", "", body)
    stats["pages"] = len(re.findall(r'<section class="page">', body))
    stats["h2"] = body.count("<h2>")
    stats["katex"] = body.count('class="katex"')
    stats["katex_error"] = body.count("katex-error")
    stats["inline_fonts"] = raw.count("data:font/woff2")

    if stats["kb"] < 2:
        problems.append(f"文件过小（{stats['kb']} KB），疑似渲染失败")
    if stats["pages"] < 1:
        problems.append('没有题块（<section class="page"> 数为 0）')
    if stats["h2"] != stats["pages"]:
        problems.append(f"题块 {stats['pages']} 个但题目标题 {stats['h2']} 个，不匹配")
    if "break-before: page" not in raw:
        problems.append("缺少强制分页规则（break-before: page），打印会挤在一起")
    if stats["katex_error"]:
        problems.append(f"有 {stats['katex_error']} 个公式渲染报错")
    from .render import MATH
    visible = re.sub(r"<!--.*?-->|<(annotation|math|pre|code|script)\b[^>]*>.*?</\1>", "", body, flags=re.S | re.I)
    visible = unescape(re.sub(r"<[^>]+>", "\n", visible))
    left = MATH.search(visible) or re.search(r"\\(?:dfrac|frac|sqrt|begin|end|left|right|cdot|angle)\b", visible)
    if left:
        problems.append(f"有未渲染的公式源码，例：{left[0][:40]}")
    for index, table in enumerate(re.findall(r"<table\b[^>]*>(.*?)</table>", body, re.S), 1):
        counts = [len(re.findall(r"<t[hd]\b", row)) for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table, re.S)]
        for row, count in enumerate(counts[1:], 2):
            if count != counts[0]:
                problems.append(f"第 {index} 张表第 {row} 行有 {count} 列，表头有 {counts[0]} 列")
    if md_path and not general:
        from .render import normalize_md, parse_answers
        draft, _ = normalize_md(Path(md_path).read_text(encoding="utf-8-sig")) if Path(md_path).is_file() else ("", [])
        for index, block in enumerate(parse_answers(draft), 1):
            if not block["auxiliary"] and (not block["answer"] or not block["why"]):
                problems.append(f"题块 {index} 缺少有效答案或解析")
    expect = math_expected(md_path)
    stats["math_expected"] = expect
    if expect and stats["katex"] < expect:
        problems.append(f"草稿有 {expect} 个公式，成品只有 {stats['katex']} 个渲染节点")
    if stats["katex"] and not stats["inline_fonts"]:
        problems.append("公式字体未内联，换机器打开可能变形")
    if re.search(r"<script\b", body):
        problems.append("包含 <script>，打印时可能因脚本未执行丢内容")
    if re.search(r"<link\b|@import|url\(fonts/", raw):
        problems.append("存在外部样式或字体引用（<link>/@import/url(fonts/)")
    ext = [m.group(0) for m in re.finditer(r"https?://[^\s\"'()]+", raw)
           if "www.w3.org" not in m.group(0)]
    if ext:
        problems.append(f"存在外部链接，例：{ext[0]}")
    if not general and "易错点" in text:
        problems.append("出现「易错点」字样，与最新要求不符")
    for k in (() if general else REQUIRED_LABELS):
        if k not in text:
            problems.append(f"缺少「{k}」内容")

    stats["rules"] = RULE_COUNT
    return not problems, problems, stats


def publish(cfg: Config, html_path, md_path: Optional[str] = None,
            quiet: bool = False, force: bool = False, *, general: bool = False) -> Optional[Path]:
    """校验通过才把缓存成品移入 output；返回最终路径，失败返回 None。

    成品一旦进了 output 就是终版（2026-11-15 用户要求「一次成功、不再修改」），
    所以目标已存在时默认拒绝覆盖，必须显式 force 才允许替换。
    以前这里是先 unlink 再 move，等于静默覆盖，改坏了也看不出来。
    """
    src = Path(html_path).resolve()
    ok, problems, stats = check_html(src, md_path, general=general)
    if not ok:
        if not quiet:
            print(f"[check] 未通过，{src.name} 仍留在缓存：")
            for x in problems:
                print(f"  - {x}")
        return None
    if src.parent == cfg.output_dir.resolve():
        if not quiet:
            print(f"[publish] 已在 output 中，跳过移动：{src}")
        return src
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    dest = cfg.output_dir / src.name
    if dest.exists():
        try:
            same = dest.read_bytes() == src.read_bytes()
        except OSError:
            same = False
        if same:
            if not quiet:
                print(f"[publish] 与已发布的 {dest.name} 内容一致，不重复发布")
            return dest
        if not force:
            if not quiet:
                print(f"[publish] 拒绝覆盖：{dest.name} 已在 output 中。")
                print("          发布即终版，确需替换请加 --force 并说明原因。")
            return None
        dest.unlink()
    shutil.move(str(src), str(dest))
    if not quiet:
        print(f"[publish] 校验通过 -> {dest}"
              f"（{stats['pages']} 题块 / {stats['katex']} 公式 / {stats['kb']} KB）")
    return dest
