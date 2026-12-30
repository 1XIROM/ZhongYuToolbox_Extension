#!/usr/bin/env python
# -*- coding: utf-8 -*-
r"""化学画图入口：给答题流水线里的模型一个固定命令，不要它自己写绘图代码。

为什么要有这个脚本
-----------------
规范要求「含环的有机物（苯环、环烷、环烯、杂环、桥环、多环）一律画键线式」，
但模型每次自己写 matplotlib / RDKit 脚本，要写 3～5 遍、跑 3 遍、看图 4 次，
一条本来一分钟的题被拖到五六分钟。这里把画法固定下来：一条命令出图。

四种模式
--------
1) 单分子（键线式）：
    python scripts/chem_draw.py --smiles "CC(C)OC(=O)c1ccccc1" \
        --out "tmp/ester.png" --label "苯甲酸异丙酯"

2) 反应式（可多步、可逆、条件多行、文字物种）：
    python scripts/chem_draw.py \
        --reaction "CC(C)C(=O)O.Oc1ccc(Cl)cc1>>CC(C)C(=O)Oc1ccc(Cl)cc1.%H2O" \
        --condition "浓硫酸\n△" --out "tmp/eq.png" --label "异丁酸对氯苯酚酯的制备"
    - `>>` 分反应物/产物，多个 `>>` 就是多步串联；
    - `.` 分同一侧的物种；
    - `%` 开头的物种按文字画（自动处理下标/上标，如 %H2O、%SO4^2-）；
    - `--condition` 画在箭头上方（支持 \n 多行），`--condition-below` 画在下方；
    - `--arrow reversible` 画可逆箭头。

3) 同分异构体并列（每个格子一个分子）：
    python scripts/chem_draw.py --grid "Cc1ccccc1;CC1=CC=CC=C1" \
        --labels "甲苯;环庚三烯" --out "tmp/grid.png"

4) 聚合物（两侧加方括号与下标 n）：
    python scripts/chem_draw.py --smiles "*CC*" --polymer --out "tmp/pe.png"

输出
----
    [OK] output/eq.png  1760x1185  68461 bytes
失败时打印 [FAIL] 与原因，退出码：
    2 参数/SMILES 不合法    3 缺 RDKit    4 图片超过 4 MB

约定（与渲染器一致）
--------------------
- 只输出 PNG，白底、固定键长与字号，保证同一道题每次画出来一个样；
- 加热符号统一画成空心三角 △（写成 ▲ 会自动归一化）；
- RDKit 图注只放英文（中文会变方框），中文名用 PIL 叠加在图片下方；
- 单张不超过 4 MB（渲染器 `_IMG_MAX_BYTES` 的限制）。
"""
import argparse
import math
import os
import sys
from pathlib import Path

MAX_BYTES = 4 * 1024 * 1024
WINDOWS_DIR = os.environ.get("SystemRoot")

DEFAULT_W = 920
DEFAULT_H = 560
BOND_LEN = 46          # 反应式/单分子统一键长，保证同一题每次比例一致
MOL_CANVAS = (1400, 900)
GAP = 34               # 物种与「+」之间的间距
MARGIN = 28
ARROW_MIN_W = 240

BASE_SIZE = 38         # 文字物种、条件文字的字号
CAPTION_SIZE = 26


def _fail(msg: str, code: int) -> int:
    print("[FAIL] %s" % msg, file=sys.stderr)
    return code


def _warn(msg: str) -> None:
    print("[WARN] %s" % msg, file=sys.stderr)


def _pil():
    from PIL import Image, ImageDraw, ImageFont
    return Image, ImageDraw, ImageFont


def _font(size: int):
    _, _, ImageFont = _pil()
    fonts = []
    if WINDOWS_DIR:
        fonts.extend(str(Path(WINDOWS_DIR) / "Fonts" / name) for name in ("msyh.ttc", "msyhbd.ttc"))
    for path in (*fonts, "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _runs(text: str, size: int):
    """把 '%H2O'、'SO4^2-'、'浓硫酸 △' 拆成 (片段, 字号, 纵向偏移)。"""
    base = size
    sub = int(size * 0.68)
    sup = int(size * 0.68)
    runs = []
    buf = ""

    def flush():
        nonlocal buf
        if buf:
            runs.append((buf, base, 0))
            buf = ""

    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "^":
            flush()
            i += 1
            if i < n and text[i] == "{":
                j = text.find("}", i)
                grp = text[i + 1:j] if j != -1 else text[i + 1:]
                i = j + 1 if j != -1 else n
            else:
                j = i
                while j < n and (text[j].isdigit() or text[j] in "+-"):
                    j += 1
                grp = text[i:j]
                i = j
            runs.append((grp, sup, -int(size * 0.42)))
        elif ch.isdigit() and buf and (buf[-1].isalpha() or buf[-1] in ")]"):
            flush()
            j = i
            while j < n and text[j].isdigit():
                j += 1
            runs.append((text[i:j], sub, int(size * 0.26)))
            i = j
        elif ch == "△":
            flush()
            runs.append(("△", base, 0))
            i += 1
        else:
            buf += ch
            i += 1
    flush()
    return runs


def _triangle(draw, cx: int, bottom: int, size: int, width: int = 3) -> None:
    """空心三角（加热符号）：三点闭合折线，不填充。"""
    half = int(size * 0.40)
    top = bottom - int(size * 0.70)
    pts = [(cx - half, bottom), (cx + half, bottom), (cx, top), (cx - half, bottom)]
    draw.line(pts, fill=(0, 0, 0), width=width, joint="curve")


def text_image(text: str, size: int = BASE_SIZE, color=(0, 0, 0)):
    """把一段文字（可含下标/上标/△/多行）画成透明底 PNG，紧裁切。"""
    Image, ImageDraw, _ = _pil()
    lines = str(text).replace("▲", "△").split("\n")
    font_base = _font(size)
    line_h = int(size * 1.5)
    pad = 6
    widths = []
    for line in lines:
        w = 0
        for chunk, fs, _dy in _runs(line, size):
            w += int(ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength(chunk, font=_font(fs)))
        widths.append(w)
    canvas_w = max(widths) + pad * 2
    canvas_h = line_h * len(lines) + pad * 2
    img = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    for li, line in enumerate(lines):
        x = (canvas_w - widths[li]) // 2
        baseline = pad + li * line_h + int(size * 1.05)
        for chunk, fs, dy in _runs(line, size):
            font = _font(fs)
            w = int(draw.textlength(chunk, font=font))
            if chunk == "△":
                _triangle(draw, x + w // 2, baseline, fs, width=max(2, fs // 14))
            else:
                draw.text((x, baseline + dy), chunk, font=font, fill=color, anchor="ls")
            x += w
    return img.crop(img.getbbox())


def _trim(img):
    """裁掉四周白边：RDKit 画布固定，分子只占中间一小块。"""
    Image, _, _ = _pil()
    from PIL import ImageChops
    rgb = img.convert("RGB")
    diff = ImageChops.difference(rgb, Image.new("RGB", img.size, (255, 255, 255))).convert("L")
    bbox = diff.point(lambda p: 255 if p > 8 else 0).getbbox()
    return img.crop(bbox) if bbox else img


def render_mol(smiles: str, hide_dummy: bool = False):
    """RDKit 画单个分子，固定键长，紧裁切透明底。

    hide_dummy=True 时把 `*`（聚合物连接点）的标签清掉，只留键线，
    括号与 n 由 compose_polymer() 叠加。
    """
    from rdkit import Chem
    from rdkit.Chem import rdDepictor
    from rdkit.Chem.Draw import rdMolDraw2D

    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        raise ValueError("SMILES 解析失败：%s" % smiles)
    if hide_dummy:
        for atom in mol.GetAtoms():
            if atom.GetAtomicNum() == 0:
                atom.SetProp("atomLabel", " ")
    rdDepictor.Compute2DCoords(mol)
    drawer = rdMolDraw2D.MolDraw2DCairo(MOL_CANVAS[0], MOL_CANVAS[1])
    opts = drawer.drawOptions()
    opts.bondLineWidth = 2
    opts.minFontSize = 18
    opts.maxFontSize = 30
    opts.padding = 0.06
    opts.fixedBondLength = BOND_LEN
    opts.clearBackground = True
    opts.useBWAtomPalette()
    drawer.DrawMolecule(mol)
    drawer.FinishDrawing()
    Image, _, _ = _pil()
    import io
    return _trim(Image.open(io.BytesIO(drawer.GetDrawingText())).convert("RGBA"))


def _row(images):
    """把若干图片用「+」连成一排（竖直居中）。"""
    Image, _, _ = _pil()
    plus = text_image("+", int(BASE_SIZE * 0.9))
    parts = []
    for i, im in enumerate(images):
        if i:
            parts.append(plus)
        parts.append(im)
    h = max(p.height for p in parts)
    w = sum(p.width for p in parts) + GAP * (len(parts) - 1)
    row = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    x = 0
    for p in parts:
        row.paste(p, (x, (h - p.height) // 2), p)
        x += p.width + GAP
    return row


def _arrow(width: int, above, below, reversible: bool):
    """画箭头；条件文字画在箭头上/下方。"""
    Image, ImageDraw, _ = _pil()
    above = above or None
    below = below or None
    h = max(150,
            2 * (above.height + 30) if above else 0,
            2 * (below.height + 30) if below else 0)
    img = Image.new("RGBA", (width, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cy = h // 2
    x0, x1 = 24, width - 24
    head = 15
    lw = 3
    if reversible:
        for dy, to_right in ((-9, True), (9, False)):
            y = cy + dy
            draw.line([(x0, y), (x1, y)], fill=(0, 0, 0), width=lw)
            if to_right:
                draw.line([(x1, y), (x1 - head, y - 8)], fill=(0, 0, 0), width=lw)
                draw.line([(x1, y), (x1 - head, y + 8)], fill=(0, 0, 0), width=lw)
            else:
                draw.line([(x0, y), (x0 + head, y - 8)], fill=(0, 0, 0), width=lw)
                draw.line([(x0, y), (x0 + head, y + 8)], fill=(0, 0, 0), width=lw)
    else:
        draw.line([(x0, cy), (x1, cy)], fill=(0, 0, 0), width=lw)
        draw.line([(x1, cy), (x1 - head, cy - 9)], fill=(0, 0, 0), width=lw)
        draw.line([(x1, cy), (x1 - head, cy + 9)], fill=(0, 0, 0), width=lw)
    if above:
        img.paste(above, ((width - above.width) // 2, cy - 22 - above.height), above)
    if below:
        img.paste(below, ((width - below.width) // 2, cy + 22), below)
    return img


def _split_species(side: str):
    out = []
    for part in [p for p in side.split(".") if p.strip()]:
        part = part.strip()
        if part.startswith("%"):
            out.append(("text", part[1:]))
        else:
            out.append(("mol", part))
    return out


def _spec_image(spec, draw_molecule):
    kind, value, *caption = spec
    image = text_image(value, BASE_SIZE) if kind == "text" else draw_molecule(value)
    return _add_caption(image, caption[0], fit_width=True) if caption else image


def _caption_image(caption: str, size: int, max_width: int):
    """Wrap by glyph width, then allocate for the actual ink (including overhangs)."""
    Image, ImageDraw, _ = _pil()
    font = _font(size)
    draw = ImageDraw.Draw(Image.new("L", (1, 1)))
    lines = []
    for paragraph in caption.strip().splitlines():
        line = ""
        for char in paragraph:
            candidate = line + char
            left, _, right, _ = draw.textbbox((0, 0), candidate, font=font)
            if line and right - left > max_width:
                lines.append(line.rstrip())
                line = char.lstrip()
            else:
                line = candidate
        lines.append(line)
    block = "\n".join(lines)
    style = dict(font=font, spacing=6, align="center")
    left, top, right, bottom = draw.multiline_textbbox((0, 0), block, **style)
    x, y = math.floor(left), math.floor(top)
    label = Image.new("RGBA", (max(1, math.ceil(right) - x), max(1, math.ceil(bottom) - y)))
    ImageDraw.Draw(label).multiline_text((-x, -y), block, fill=(0, 0, 0, 255), **style)
    return label


def _add_caption(img, caption: str, *, fit_width: bool = False):
    Image, _, _ = _pil()
    if not caption.strip():
        return img
    # Reaction components retain their notation-aware subscripts and superscripts.
    label = (text_image(caption, CAPTION_SIZE) if fit_width else
             _caption_image(caption, CAPTION_SIZE, max(img.width - 16, 480)))
    width = max(img.width, label.width + 16)
    canvas = Image.new("RGBA", (width, img.height + label.height + 16), (255, 255, 255, 255))
    canvas.alpha_composite(img, ((width - img.width) // 2, 0))
    canvas.alpha_composite(label, ((width - label.width) // 2, img.height + 8))
    return canvas


def compose_reaction(sides, cond_above, cond_below, reversible: bool, *,
                     draw_molecule=render_mol, arrow_conditions=None):
    Image, _, _ = _pil()
    rows = [_row([_spec_image(s, draw_molecule) for s in side]) for side in sides]
    if arrow_conditions is None:
        arrow_conditions = [(cond_above, cond_below, reversible)] * (len(rows) - 1)
    if len(arrow_conditions) != len(rows) - 1:
        raise ValueError("每一步反应都需要对应一个箭头")
    arrows = []
    for cond_above, cond_below, reversible in arrow_conditions:
        above = text_image(cond_above) if cond_above.strip() else None
        below = text_image(cond_below) if cond_below.strip() else None
        arrow_w = max(ARROW_MIN_W, (above.width + 60) if above else 0,
                      (below.width + 60) if below else 0)
        arrows.append(_arrow(arrow_w, above, below, reversible))
    total_w = sum(r.width for r in rows) + sum(a.width for a in arrows) + 2 * MARGIN
    total_h = max([r.height for r in rows] + [a.height for a in arrows]) + 2 * MARGIN
    canvas = Image.new("RGBA", (total_w, total_h), (255, 255, 255, 255))
    x = MARGIN
    for i, row in enumerate(rows):
        if i:
            arr = arrows[i - 1]
            canvas.paste(arr, (x, (total_h - arr.height) // 2), arr)
            x += arr.width
        canvas.paste(row, (x, (total_h - row.height) // 2), row)
        x += row.width
    return canvas


def compose_polymer(smiles: str):
    """聚合物：分子两侧画方括号，右下角加下标 n。"""
    Image, ImageDraw, _ = _pil()
    mol = render_mol(smiles, hide_dummy=True)
    pad_x, pad_y = 26, 18
    canvas = Image.new("RGBA", (mol.width + 2 * pad_x, mol.height + 2 * pad_y + 10),
                       (255, 255, 255, 255))
    canvas.paste(mol, (pad_x, pad_y), mol)
    draw = ImageDraw.Draw(canvas)
    lw = 3
    arm = 16
    top = pad_y - 6
    bot = pad_y + mol.height + 6
    for x_sign in (-1, 1):
        x = pad_x - 8 if x_sign < 0 else pad_x + mol.width + 8
        # 竖线
        draw.line([(x, top), (x, bot)], fill=(0, 0, 0), width=lw)
        # 上下向内的短横
        dx = arm if x_sign < 0 else -arm
        draw.line([(x, top), (x + dx, top)], fill=(0, 0, 0), width=lw)
        draw.line([(x, bot), (x + dx, bot)], fill=(0, 0, 0), width=lw)
    font = _font(int(BASE_SIZE * 0.7))
    draw.text((pad_x + mol.width + 14, bot - 4), "n", font=font, fill=(0, 0, 0), anchor="ls")
    return canvas


def compose_grid(smiles_list, labels, cell=(560, 430), *, draw_molecule=render_mol):
    """同分异构体并列：每个格子一个分子 + 中文名。"""
    Image, _, _ = _pil()
    cols = 2 if len(smiles_list) > 1 else 1
    rows = (len(smiles_list) + cols - 1) // cols
    cw, ch = cell
    captions = [_caption_image(label, 24, cw - 32) if label.strip() else None
                for label in labels[:len(smiles_list)]]
    picture_height = ch - 50
    row_heights = [ch] * rows
    for idx, caption in enumerate(captions):
        if caption is not None:
            row = idx // cols
            row_heights[row] = max(row_heights[row], picture_height + caption.height + 16)
    row_offsets = [0]
    for height in row_heights:
        row_offsets.append(row_offsets[-1] + height)
    canvas = Image.new("RGBA", (cw * cols, row_offsets[-1]), (255, 255, 255, 255))
    for idx, smiles in enumerate(smiles_list):
        mol = draw_molecule(smiles)
        mol.thumbnail((cw - 60, ch - 70))
        x, y = (idx % cols) * cw, row_offsets[idx // cols]
        canvas.alpha_composite(mol, (x + (cw - mol.width) // 2, y + (picture_height - mol.height) // 2))
        caption = captions[idx] if idx < len(captions) else None
        if caption is not None:
            canvas.alpha_composite(caption, (x + (cw - caption.width) // 2, y + picture_height + 8))
    return canvas


def main() -> int:
    parser = argparse.ArgumentParser(description="用 RDKit 画结构式/反应式，输出白底 PNG")
    parser.add_argument("--smiles", help="单分子 SMILES，例如 CC(C)OC(=O)c1ccccc1")
    parser.add_argument("--reaction", help="反应式，例如 A.B>>C.%%H2O（可多个 >>）")
    parser.add_argument("--grid", help="多个 SMILES 用分号分隔，并列画在一张图上")
    parser.add_argument("--labels", default="", help="--grid 的中文名，用分号分隔")
    parser.add_argument("--condition", default="", help="箭头上方条件，支持 \\n 多行")
    parser.add_argument("--condition-below", default="", help="箭头下方条件，支持 \\n 多行")
    parser.add_argument("--arrow", choices=["forward", "reversible"], default="forward")
    parser.add_argument("--polymer", action="store_true", help="给分子加方括号与下标 n")
    parser.add_argument("--out", required=True, help="输出 PNG 路径（相对路径按当前目录解析）")
    parser.add_argument("--label", default="", help="图片下方的中文名")
    parser.add_argument("--width", type=int, default=DEFAULT_W, help="单分子画布宽（默认 %d）" % DEFAULT_W)
    parser.add_argument("--height", type=int, default=DEFAULT_H, help="单分子画布高（默认 %d）" % DEFAULT_H)
    args = parser.parse_args()

    modes = [bool(args.smiles), bool(args.reaction), bool(args.grid)]
    if sum(modes) != 1:
        return _fail("--smiles / --reaction / --grid 必须且只能给一个", 2)

    if not (200 <= args.width <= 4000 and 200 <= args.height <= 4000):
        return _fail("画布尺寸超出范围（200～4000）：%dx%d" % (args.width, args.height), 2)

    try:
        import rdkit  # noqa: F401
    except ImportError:
        return _fail("当前 Python 没有 RDKit，请使用已安装 RDKit 的解释器运行", 3)

    try:
        if args.reaction:
            sides = [_split_species(s) for s in args.reaction.split(">>")]
            if len(sides) < 2 or any(not s for s in sides):
                return _fail("反应式格式错误，应为 A.B>>C（可用多个 >>）：%s" % args.reaction, 2)
            img = compose_reaction(sides, args.condition, args.condition_below,
                                   args.arrow == "reversible")
        elif args.grid:
            smiles_list = [s.strip() for s in args.grid.split(";") if s.strip()]
            if not smiles_list:
                return _fail("--grid 里没有有效的 SMILES", 2)
            labels = [s.strip() for s in args.labels.split(";")] if args.labels else []
            img = compose_grid(smiles_list, labels)
        else:
            if args.polymer:
                img = compose_polymer(args.smiles.strip())
            else:
                mol = render_mol(args.smiles.strip())
                mol.thumbnail((args.width, args.height))
                img = mol
    except ValueError as exc:
        msg = str(exc)
        if args.reaction:
            msg += "（无机式/分子式不能当 SMILES，例如 C2H4、H2O 要写成 %C2H4、%H2O）"
        return _fail(msg, 2)

    img = _add_caption(img, args.label)

    out = Path(args.out).expanduser()
    if not out.is_absolute():
        out = Path.cwd() / out
    out.parent.mkdir(parents=True, exist_ok=True)
    img.convert("RGB").save(out, "PNG")

    size = out.stat().st_size
    if size > MAX_BYTES:
        return _fail("图片超过 4 MB（%d 字节），渲染器会拒绝；调小尺寸或简化分子" % size, 4)

    print("[OK] %s  %dx%d  %d bytes" % (out.resolve(), img.width, img.height, size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
