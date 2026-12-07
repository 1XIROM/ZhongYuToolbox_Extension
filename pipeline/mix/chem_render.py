"""Render declarative chemistry figures for the mixed answer pipeline."""
import argparse
import base64
import hashlib
from importlib.util import find_spec
import json
import os
import re
import subprocess

import task_deadline
import sys
import tempfile
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path


DRAW_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "chem_draw.py"
MAX_IMAGE = 4 * 1024 * 1024
MAX_FIGURES = 24
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})[ \t]*(.*)$")


class ChemError(ValueError):
    pass


def text(value, *, required=False, limit=120):
    if (not isinstance(value, str) or len(value) > limit or "\x00" in value
            or (required and not value.strip())):
        raise ValueError("文本字段为空、过长或类型错误")
    return value.strip()


def fields(value, required, optional=()):
    if not isinstance(value, dict):
        raise ValueError("字段所在的位置需要是 JSON 对象")
    missing = set(required) - value.keys()
    unexpected = value.keys() - set(required) - set(optional)
    if missing or unexpected:
        problems = []
        if missing:
            problems.append("缺少字段 " + "、".join(sorted(missing)))
        if unexpected:
            problems.append("不支持的字段 " + "、".join(sorted(unexpected)))
        raise ValueError("；".join(problems))


def smiles(value):
    value = text(value, required=True, limit=500)
    if any(char.isspace() for char in value):
        raise ValueError("SMILES 不能包含空白")
    return value


def molecule(value):
    fields(value, ("smiles",), ("label", "chain"))
    chain = value.get("chain")
    if "chain" in value and (not isinstance(chain, list) or not 2 <= len(chain) <= 16
            or any(type(index) is not int or not 1 <= index <= 160 for index in chain)
            or len(set(chain)) != len(chain)):
        raise ValueError("chain 需要 2 至 16 个互不重复的 SMILES 原子序号（从 1 开始）")
    return (smiles(value["smiles"]), chain), text(value.get("label", ""), limit=60)


def validated(value):
    if not isinstance(value, dict):
        raise ValueError("chem 块必须是一个 JSON 对象")
    kind = value.get("kind")
    if kind == "molecule":
        fields(value, ("kind", "smiles"), ("label", "chain"))
        structure, label = molecule({key: item for key, item in value.items() if key != "kind"})
        return kind, structure, label
    if kind == "polymer":
        fields(value, ("kind", "smiles"), ("label",))
        return kind, smiles(value["smiles"]), text(value.get("label", ""), limit=60)
    if kind == "grid":
        fields(value, ("kind", "molecules"), ("label",))
        items = value["molecules"]
        if not isinstance(items, list) or not 2 <= len(items) <= 8:
            raise ValueError("异构体网格需要 2 至 8 项")
        return kind, [molecule(item) for item in items], text(value.get("label", ""), limit=60)
    if kind == "reaction":
        fields(value, ("kind", "sides", "arrows"), ("label",))
        sides, arrows = value["sides"], value["arrows"]
        if not isinstance(sides, list) or not 2 <= len(sides) <= 5:
            raise ValueError("反应图需要 2 至 5 组物种")
        if not isinstance(arrows, list) or len(arrows) != len(sides) - 1:
            raise ValueError("箭头数量应等于物种组数减一")
        groups = []
        for side in sides:
            if not isinstance(side, list) or not 1 <= len(side) <= 4:
                raise ValueError("每组需要 1 至 4 种物种")
            group = []
            for item in side:
                if isinstance(item, dict) and "smiles" in item:
                    structure, label = molecule(item)
                    group.append(("mol", structure, label))
                else:
                    fields(item, ("text",), ("label",))
                    group.append(("text", text(item["text"], required=True, limit=42),
                                  text(item.get("label", ""), limit=60)))
            groups.append(group)
        conditions = []
        for arrow in arrows:
            fields(arrow, (), ("above", "below", "type"))
            direction = arrow.get("type", "forward")
            if direction not in ("forward", "reversible"):
                raise ValueError("箭头类型应为 forward 或 reversible")
            conditions.append((text(arrow.get("above", ""), limit=54),
                               text(arrow.get("below", ""), limit=54), direction == "reversible"))
        return kind, (groups, conditions), text(value.get("label", ""), limit=60)
    raise ValueError("kind 应为 molecule、grid、reaction 或 polymer")


def numbered_error(number, line, detail):
    return ChemError(f"第 {number} 幅化学结构图（草稿第 {line} 行）：{detail}")


def scan(markdown):
    """Return chem fences outside ordinary fenced code blocks, with source lines."""
    active = None
    blocks = []
    lines = markdown.splitlines(keepends=True)
    for index, line in enumerate(lines):
        match = FENCE.fullmatch(line.rstrip("\r\n"))
        if not match:
            continue
        marker, info = match.groups()
        info = info.strip()
        if active is None:
            active = marker, info.casefold() == "chem", index
        else:
            opened, is_chem, start = active
            if not info and marker[0] == opened[0] and len(marker) >= len(opened):
                if is_chem:
                    blocks.append((start, index, "".join(lines[start + 1:index])))
                active = None
    if active is not None and active[1]:
        raise numbered_error(len(blocks) + 1, active[2] + 1, "缺少结束围栏")
    return lines, blocks


def chemistry_python():
    configured = os.environ.get("MIX_CHEM_PYTHON")
    if configured:
        return configured
    if find_spec("rdkit") and find_spec("PIL"):
        return sys.executable
    local = os.environ.get("LOCALAPPDATA")
    if local:
        fallback = Path(local) / "Programs" / "Python" / "Python314" / "python.exe"
        if fallback.is_file():
            return str(fallback)
    return sys.executable


def png_hash(path):
    try:
        if not 8 < path.stat().st_size <= MAX_IMAGE:
            return None
        body = path.read_bytes()
    except OSError:
        return None
    return hashlib.sha256(body).digest() if body.startswith(b"\x89PNG\r\n\x1a\n") else None


def generate(payload, image, interpreter):
    with tempfile.TemporaryDirectory(prefix="draw-", dir=image.parent) as folder:
        pending = Path(folder) / "figure.png"
        try:
            result = task_deadline.run([interpreter, "-B", str(Path(__file__).resolve()), str(pending)],
                                    input=payload, timeout=60,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            raise ChemError(f"无法启动绘图 Python，请检查 MIX_CHEM_PYTHON（{exc}）") from None
        except subprocess.TimeoutExpired:
            raise ChemError("绘图超过 60 秒") from None
        if result.returncode:
            detail = result.stderr.decode("utf-8", "replace").strip().splitlines()
            raise ChemError(detail[-1][:450] if detail else "绘图进程出错")
        if not png_hash(pending):
            raise ChemError("未得到有效 PNG，或超过 4 MB")
        pending.replace(image)


def prepare(markdown, directory):
    lines, blocks = scan(markdown)
    if len(blocks) > MAX_FIGURES:
        raise ChemError(f"单份草稿最多支持 {MAX_FIGURES} 幅化学结构图")
    if not blocks:
        return markdown, Counter()
    directory.mkdir(parents=True, exist_ok=True)
    interpreter = chemistry_python()
    version = hashlib.sha256(Path(__file__).read_bytes() + DRAW_SCRIPT.read_bytes()
                             + interpreter.encode()).digest()
    output, expected = [], Counter()
    cursor = 0
    for number, (start, end, spec) in enumerate(blocks, 1):
        try:
            if len(spec) > 12000:
                raise ValueError("JSON 块过长")
            value = json.loads(spec)
            _, _, label = validated(value)
            payload = json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
            key = hashlib.sha256(version + payload).hexdigest()
            image = directory / (key + ".png")
            digest = png_hash(image)
            if digest is None:
                generate(payload, image, interpreter)
                digest = png_hash(image)
            if not digest:
                raise ChemError("无法读取结构图缓存")
        except ValueError as exc:
            raise numbered_error(number, start + 1, exc) from None
        # Include surrounding blank lines even if the model omitted them.
        alt = re.sub(r"[^\w ，、。·＋−–—]", " ", label).strip()
        output.extend(lines[cursor:start])
        output.append(f"\n![化学结构图 {number} {alt}]({image.as_posix()})\n\n")
        expected[digest] += 1
        cursor = end + 1
    output.extend(lines[cursor:])
    return "".join(output), expected


class EmbeddedFigures(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = Counter()

    def handle_starttag(self, tag, attrs):
        if tag != "img":
            return
        src = dict(attrs).get("src") or ""
        prefix = "data:image/png;base64,"
        if not src.startswith(prefix):
            return
        try:
            self.images[hashlib.sha256(base64.b64decode(src[len(prefix):], validate=True)).digest()] += 1
        except ValueError:
            pass


def verify_html(path, expected):
    if not expected:
        return
    parser = EmbeddedFigures()
    parser.feed(path.read_text(encoding="utf-8"))
    missing = sum((expected - parser.images).values())
    if missing:
        raise ChemError(f"HTML 中缺少 {missing} 幅应内嵌的化学结构图")


def condensed_chain(mol, selected):
    """Build a horizontal chain for neutral, saturated, acyclic molecules."""
    from rdkit import Chem

    atoms = list(mol.GetAtoms())
    if (len(Chem.GetMolFrags(mol)) != 1 or mol.GetRingInfo().NumRings()
            or any(atom.GetFormalCharge() or atom.GetIsotope() or atom.GetNumRadicalElectrons()
                   or atom.GetChiralTag() != Chem.ChiralType.CHI_UNSPECIFIED for atom in atoms)
            or any(bond.GetBondType() != Chem.BondType.SINGLE for bond in mol.GetBonds())):
        return None

    def neighbors(index):
        return [atom.GetIdx() for atom in atoms[index].GetNeighbors()]

    def carbon_paths(index, path):
        yield path
        for next_index in neighbors(index):
            if next_index not in path and atoms[next_index].GetSymbol() == "C":
                yield from carbon_paths(next_index, (*path, next_index))

    if selected is None:
        candidates = (path for atom in atoms if atom.GetSymbol() == "C"
                      for path in carbon_paths(atom.GetIdx(), (atom.GetIdx(),)))
        chain = max(candidates, key=len, default=())
        # Orient the longest chain to give the first substituent the lower position.
        positions = tuple(i for i, index in enumerate(chain) if set(neighbors(index)) - set(chain))
        reversed_positions = tuple(len(chain) - i - 1 for i in reversed(positions))
        if reversed_positions < positions:
            chain = chain[::-1]
    else:
        chain = tuple(index - 1 for index in selected)
        if (any(index >= len(atoms) or atoms[index].GetSymbol() != "C" for index in chain)
                or any(second not in neighbors(first) for first, second in zip(chain, chain[1:]))):
            raise ValueError("chain 必须是实际相连的主链碳，原子序号按 SMILES 的读取顺序填写")
    if not 2 <= len(chain) <= 16:
        return None

    def hydrogen_label(index):
        count = atoms[index].GetTotalNumHs()
        return "H" + (str(count) if count > 1 else "") if count else ""

    def branch_label(index, previous):
        symbol = atoms[index].GetSymbol()
        remaining = [value for value in neighbors(index) if value != previous]
        suffix = hydrogen_label(index)
        if not remaining and symbol in {"O", "N", "F", "Cl", "Br", "I", "C"}:
            return symbol, suffix
        if len(remaining) == 1 and symbol == "C" and atoms[remaining[0]].GetSymbol() == "C":
            child = branch_label(remaining[0], index)
            if child:
                return symbol, suffix + "".join(child)
        return None

    columns = []
    has_branch = False
    for index in chain:
        branches = [branch_label(neighbor, index) for neighbor in neighbors(index) if neighbor not in chain]
        if len(branches) > 2 or any(branch is None for branch in branches):
            return None
        has_branch |= bool(branches)
        columns.append((hydrogen_label(index), branches))
    return columns if has_branch or selected is not None else None


def draw_condensed_chain(draw, columns):
    Image, ImageDraw, _ = draw._pil()
    size = 46

    def glyphs(symbol, suffix):
        return draw.text_image(symbol, size), draw.text_image(suffix, size) if suffix else None

    def span(pair):
        first, rest = pair
        return first.width // 2 + (rest.width + 3 if rest else 0)

    entries = []
    x = 8
    for hydrogens, branches in columns:
        main = glyphs("C", hydrogens)
        side = [glyphs(*branch) for branch in branches]
        pairs = [main, *side]
        x += max(pair[0].width // 2 + 1 for pair in pairs)
        entries.append((x, main, side))
        x += max(map(span, pairs)) + 48
    canvas = Image.new("RGBA", (x, 265))
    pen = ImageDraw.Draw(canvas)
    ink = (0, 0, 0, 255)

    def place(pair, center, axis):
        first, rest = pair
        left = center - first.width // 2
        canvas.alpha_composite(first, (left, axis - first.height // 2))
        if rest:
            canvas.alpha_composite(rest, (left + first.width + 3, axis - first.height // 2 + first.height - rest.height))

    for i, (center, main, side) in enumerate(entries):
        if i:
            previous, previous_main, _ = entries[i - 1]
            pen.line((previous + span(previous_main) + 4, 130, center - main[0].width // 2 - 4, 130), fill=ink, width=4)
        for branch, axis in zip(side, (42, 218)):
            main_edge = 130 + (1 if axis > 130 else -1) * (main[0].height // 2 + 2)
            branch_edge = axis + (1 if axis < 130 else -1) * (branch[0].height // 2 + 2)
            pen.line((center, main_edge, center, branch_edge), fill=ink, width=4)
            place(branch, center, axis)
        place(main, center, 130)
    return canvas.crop(canvas.getbbox())


def draw_figure(value, destination):
    sys.path.insert(0, str(DRAW_SCRIPT.parent))
    import chem_draw as draw
    from rdkit import Chem

    def school_molecule(structure):
        value, selected = structure
        mol = Chem.MolFromSmiles(value)
        if mol is None:
            raise ValueError(f"SMILES 解析失败：{value}")
        if mol.GetNumAtoms() > 160:
            raise ValueError("单个分子最多支持 160 个显式原子")
        columns = condensed_chain(mol, selected)
        if columns:
            return draw_condensed_chain(draw, columns)
        if selected is not None:
            raise ValueError("chain 横排只支持无立体标注、饱和无环且支链简单的结构。请移除 chain 以绘制标准结构图")
        return draw.render_mol(value)

    kind, items, label = validated(value)
    if kind == "molecule":
        image = school_molecule(items)
    elif kind == "polymer":
        mol = Chem.MolFromSmiles(items)
        if mol is None or sum(atom.GetAtomicNum() == 0 for atom in mol.GetAtoms()) != 2:
            raise ValueError("聚合物重复单元的 SMILES 需要两个 * 连接点")
        image = draw.compose_polymer(items)
    elif kind == "grid":
        molecules, captions = zip(*items)
        image = draw.compose_grid(molecules, captions, draw_molecule=school_molecule)
    else:
        groups, conditions = items
        image = draw.compose_reaction(groups, "", "", False, draw_molecule=school_molecule,
                                      arrow_conditions=conditions)
    image = draw._add_caption(image, label)
    # Compose on white even for molecules drawn on a transparent canvas.
    Image, _, _ = draw._pil()
    white = Image.new("RGB", image.size, (255, 255, 255))
    white.paste(image, mask=image.getchannel("A"))
    white.save(destination, "PNG")
    with Image.open(destination) as output:
        output.verify()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        draw_figure(json.load(sys.stdin.buffer), args.output)
    except ImportError as exc:
        sys.stderr.buffer.write(f"绘图 Python 缺少依赖，请检查 RDKit、Pillow 和 MIX_CHEM_PYTHON（{exc}）\n".encode())
        return 2
    except (ValueError, OSError, RuntimeError) as exc:
        sys.stderr.buffer.write(f"{exc}\n".encode())
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
