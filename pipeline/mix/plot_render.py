"""Render bounded, local function plots from fenced JSON specifications."""
import ast
from collections import Counter
import hashlib
import json
import math
import operator
from pathlib import Path
import re

from chem_render import png_hash
from task_deadline import remaining

FENCE = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})([^\r\n]*)$")
COLORS = ("#1864ab", "#b22d35", "#287451", "#7038a0", "#99500d", "#007b86")
FUNCTIONS = {name: getattr(math, name) for name in (
    "sin", "cos", "tan", "sqrt", "exp", "log", "log10", "asin", "acos", "atan", "floor", "ceil")}
FUNCTIONS["abs"] = abs
OPERATORS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
             ast.Div: operator.truediv, ast.Pow: math.pow}


def expression(text, *, denominators=None, sqrt_roundoff=False):
    if not isinstance(text, str) or not 0 < len(text) <= 180:
        raise ValueError("expr 必须是长度不超过 180 的公式")
    try:
        tree = ast.parse(text.strip().replace("^", "**"), mode="eval")
    except SyntaxError:
        raise ValueError("公式语法无效") from None
    if sum(1 for _ in ast.walk(tree)) > 70:
        raise ValueError("公式过长")

    def compile_node(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float) and abs(node.value) <= 1e100:
            return lambda x: float(node.value)
        if isinstance(node, ast.Name):
            if node.id == "x":
                return lambda x: x
            if node.id in ("pi", "e"):
                return lambda x: getattr(math, node.id)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            inner = compile_node(node.operand)
            return inner if isinstance(node.op, ast.UAdd) else lambda x: -inner(x)
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            left, right = compile_node(node.left), compile_node(node.right)
            if denominators is not None and isinstance(node.op, ast.Div):
                denominators.append(right)
            op = OPERATORS[type(node.op)]
            return lambda x: op(left(x), right(x))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in FUNCTIONS and len(node.args) == 1 and not node.keywords):
            inner, fn = compile_node(node.args[0]), FUNCTIONS[node.func.id]
            if sqrt_roundoff and node.func.id == "sqrt":
                def endpoint_sqrt(x):
                    value = inner(x)
                    return math.sqrt(0.0 if -8 * math.ulp(1.0) <= value < 0 else value)
                return endpoint_sqrt
            return lambda x: fn(inner(x))
        raise ValueError("公式仅支持 x、数值、pi、e、四则运算、乘方及常见一元数学函数")

    compiled = compile_node(tree.body)

    def evaluate(x):
        try:
            y = compiled(x)
            return y if math.isfinite(y) else None
        except (ArithmeticError, ValueError):
            return None
    return evaluate


def interval(value):
    if (not isinstance(value, list) or len(value) != 2
            or any(type(x) not in (int, float) or not -1e8 <= x <= 1e8 for x in value)
            or value[1] - value[0] < 1e-8):
        raise ValueError("坐标范围必须是两个有限且递增的数")
    return tuple(value)


def ticks(lo, hi):
    step = 10 ** math.floor(math.log10((hi - lo) / 6))
    step = next(step * n for n in (1, 2, 5, 10) if step * n >= (hi - lo) / 6)
    return [n * step for n in range(math.ceil(lo / step), math.floor(hi / step) + 1)]


def figure_size(value):
    size = value.get('size', 'normal') if isinstance(value, dict) else None
    if size not in ('normal', 'large', 'page'):
        raise ValueError('size must be normal, large, or page')
    return size


def draw(value, path):
    from PIL import Image, ImageDraw

    if not isinstance(value, dict) or set(value) - {"x", "y", "curves", "label", "size"}:
        raise ValueError("请使用 x、y、curves 和可选的 label、size")
    figure_size(value)
    xmin, xmax = interval(value.get("x"))
    ymin, ymax = interval(value.get("y"))
    span = ymax - ymin
    curves = value.get("curves")
    if not isinstance(curves, list) or not 1 <= len(curves) <= len(COLORS):
        raise ValueError("curves 必须包含 1 至 6 条曲线")
    scale = min(1040 / (xmax - xmin), 592 / span)
    width, height = max(1, round((xmax - xmin) * scale)), max(1, round(span * scale))
    graph = Image.new("RGB", (width + 1, height + 1), "white")
    image = Image.new("RGB", (width + 140, height + 100), "white")
    grid, labels = ImageDraw.Draw(graph), ImageDraw.Draw(image)
    left, top = 90, 35

    def px(x):
        return round((x - xmin) * scale)

    def py(y):
        return round(max(-4, min(5, (ymax - y) / span)) * span * scale)

    for x in ticks(xmin, xmax):
        pos = px(x)
        grid.line((pos, 0, pos, height), fill="#364152" if not x else "#e1e7ef", width=2)
        labels.text((left + pos, top + height + 14), f"{x:.4g}", fill="#233044", anchor="mt")
    for y in ticks(ymin, ymax):
        pos = py(y)
        grid.line((0, pos, width, pos), fill="#364152" if not y else "#e1e7ef", width=2)
        labels.text((left - 12, top + pos), f"{y:.4g}", fill="#233044", anchor="rm")
    grid.rectangle((0, 0, width, height), outline="#aab6c4")
    labels.text((left + width + 20, top + height + 15), "x", fill="#233044")
    labels.text((left - 16, top - 19), "y", fill="#233044")
    for curve, color in zip(curves, COLORS):
        remaining()
        if not isinstance(curve, dict) or set(curve) - {"expr", "domain", "ends"}:
            raise ValueError("每条曲线须包含 expr，可选 domain 和 ends")
        evaluate = expression(curve.get("expr"))
        lo, hi = interval(curve.get("domain", [xmin, xmax]))
        ends = curve.get("ends", [None, None])
        if not isinstance(ends, list) or len(ends) != 2 or any(t not in (None, "open", "closed") for t in ends):
            raise ValueError("ends 的两个值须为 open、closed 或 null")
        lower, upper = max(xmin, lo), min(xmax, hi)
        if lower >= upper:
            continue
        previous = None
        for i in range(1401):
            x = lower + (upper - lower) * i / 1400
            y = evaluate(x)
            if previous is not None and y is not None:
                a, b = previous
                midpoint = evaluate((a + x) / 2)
                if midpoint is not None and abs(y - b) < span / 2 and abs(midpoint - (y + b) / 2) < span / 8:
                    grid.line((px(a), py(b), px(x), py(y)), fill=color, width=4)
            previous = None if y is None else (x, y)
        for x, kind in zip((lo, hi), ends):
            if kind and xmin <= x <= xmax and (y := evaluate(x)) is not None and ymin <= y <= ymax:
                a, b = px(x), py(y)
                grid.ellipse((a - 6, b - 6, a + 6, b + 6), fill=color if kind == "closed" else "white", outline=color, width=3)
    image.paste(graph, (left, top))
    with path.with_suffix(".pending").open("wb") as f:
        image.save(f, "PNG")
    remaining()
    path.with_suffix(".pending").replace(path)


def prepare(markdown, directory):
    lines = markdown.splitlines(keepends=True)
    output, expected = [], Counter()
    index = count = 0
    version = hashlib.sha256(Path(__file__).read_bytes()).digest()
    while index < len(lines):
        opened = FENCE.fullmatch(lines[index].rstrip("\r\n"))
        if not opened:
            output.append(lines[index])
            index += 1
            continue
        marker, info = opened.groups()
        end = index + 1
        closing = re.compile(r"^[ ]{0,3}" + re.escape(marker[0]) + "{" + str(len(marker)) + r",}[ \t]*$")
        while end < len(lines) and not closing.fullmatch(lines[end].rstrip("\r\n")):
            end += 1
        if info.strip() != "plot":
            output.extend(lines[index:end + 1])
            index = end + 1
            continue
        count += 1
        try:
            spec = "".join(lines[index + 1:end])
            if count > 6 or len(spec) > 6000 or end == len(lines):
                raise ValueError("最多 6 张图，每块最多 6000 字符，且必须闭合围栏")
            value = json.loads(spec)
            size = figure_size(value)
            label = value.get("label", "") if isinstance(value, dict) else ""
            if not isinstance(label, str) or len(label) > 80:
                raise ValueError("label 最多 80 字")
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / (hashlib.sha256(version + spec.encode()).hexdigest() + ".png")
            digest = png_hash(path)
            if not digest:
                draw(value, path)
                digest = png_hash(path)
            if not digest:
                raise ValueError("PNG 校验失败")
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"第 {count} 幅函数图（草稿第 {index + 1} 行）：{exc}") from None
        label = re.sub(r"[^\w ，、。·＋−–—]", " ", label).strip()
        output.append(f"\n![{{figure:{size}}} 函数图 {count} {label}]({path.as_posix()})\n\n")
        expected[digest] += 1
        index = end + 1
    return "".join(output), expected
