"""Render bounded textbook structure diagrams via Hofmann and Matplotlib Agg."""
from collections import Counter
from fractions import Fraction
from itertools import product
from math import dist
from pathlib import Path
from threading import Lock
import hashlib
import json
import re

from chem_render import png_hash
from cloudnotes import CloudError
from crystal_data import (BASIS, CELLS, CENTRES, SHAPES, TYPES, boundary_sites, composition_totals, hkl,
                          neighbours, parse, projection_groups, sites)
from plot_render import FENCE, figure_size
from task_deadline import remaining

LATTICE = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
ANGLE = (4, 2.4, 1.7)
INK = '#162539'
MUTED = '#475569'
ELEMENT_COLORS = {'Na': '#8252a7', 'Cl': '#258357', 'Cs': '#c56a1e', 'K': '#cd7726',
                  'C': '#465266', 'H': '#c9daed', 'O': '#c03c48', 'N': '#2875b5', 'X': '#2875b5'}
PALETTE = ('#007f88', '#a94376', '#926229', '#5153af', '#477243', '#655045')
RENDER_LOCK = Lock()


def species_colors(positions):
    labels = sorted({item for label, _ in positions for item in (label if isinstance(label, dict) else [label])})
    fallback = iter(PALETTE)
    return {label: TYPES[label][0] if label in TYPES else
            ELEMENT_COLORS[label] if label in ELEMENT_COLORS else next(fallback) for label in labels}


def label_line(fig, x, y, label, color, size=12):
    fig.text(x, y, '●', fontsize=size, color=color)
    fig.text(x + 0.032, y, label, fontsize=size, color=INK)


def draw(value, path):
    """Draw a validated specification; write the complete PNG atomically."""
    if isinstance(value, str):
        value = {'type': value}
    kind, view, data = parse(value)
    with RENDER_LOCK:
        remaining()
        try:
            from hofmann import AtomStyle, BondSpec, CellEdgeStyle, Composition, Frame, Orthographic, PolyhedronSpec, StructureScene
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            from matplotlib.figure import Figure
            import numpy as np
        except ImportError:
            raise CloudError('结构绘图需要 Python 3.11+ 及 requirements.txt 中的 hofmann，请检查混合版环境',
                             diagnostic='crystal_runtime_missing') from None

        inset = bool(value.get('coordination'))
        figure = Figure(figsize=(9, 5) if inset else (8, 4.5), dpi=160, facecolor='white')
        canvas = FigureCanvasAgg(figure)
        pending = path.with_suffix('.pending')
        try:
            def scene_axes(rect, positions, colors, *, lattice=False, edges=(), hull=False, direction=ANGLE,
                           radius=0.063, projection=False):
                axes = figure.add_axes(rect)
                names, coords = zip(*positions)
                coordinates = np.asarray(coords, dtype=float)
                keys = [Composition({s: float(q) for s, q in n.items()}) if isinstance(n, dict) else n for n in names]
                style_keys = (dict(colors) if not edges else {f'A{i}': colors[n] for i, n in enumerate(names)})
                if edges:
                    keys = list(style_keys)
                bonds = [BondSpec((keys[i], keys[j]), dist(coords[i], coords[j]) + 1e-6, radius=radius*0.28)
                         for i, j in edges]
                polyhedra = [PolyhedronSpec(keys[0], colour='#2a8fb8', edge_colour='#23617c', alpha=0.23,
                                            hide_bonds=False, edge_width=0.65)] if hull else []
                styles = {key: AtomStyle(radius, color) for key, color in style_keys.items()}
                scene = StructureScene(keys, [Frame(coordinates, lattice=LATTICE if lattice else None)],
                                       atom_styles=styles, bond_specs=bonds, polyhedra=polyhedra)
                scene.view.centre = np.asarray([0.5]*3) if lattice else (coordinates.max(0) + coordinates.min(0))/2
                scene.view.look_along(direction, up=(0, 0, 1) if direction[0] or direction[1] else (0, 1, 0))
                scene.view.projection = Orthographic()
                scene.render_mpl(ax=axes, show_bonds=bool(bonds), show_polyhedra=hull, show_axes=False,
                                 show_cell=lattice, atom_scale=1, cell_style=CellEdgeStyle(colour='#657080', line_width=1.25))
                extent_sites = np.vstack([coordinates, list(product((0, 1), repeat=3))]) if lattice else coordinates
                plane, _, _ = scene.view.project(extent_sites)
                low, high = plane.min(0), plane.max(0)
                margin = max(radius*1.6, (high-low).max() * (0.18 if projection else 0.08))
                axes.set_xlim(low[0]-margin, high[0]+margin)
                axes.set_ylim(low[1]-margin, high[1]+margin)
                if projection:
                    for group in projection_groups(positions, direction):
                        if len(group) < 2:
                            continue
                        point, _, _ = scene.view.project(np.array([group[-1][2]], dtype=float))
                        axes.annotate(f'×{len(group)}', point[0], xytext=(8, 8), textcoords='offset points', fontsize=9,
                                      color=INK, ha='left', va='bottom', zorder=10,
                                      bbox=dict(boxstyle='round,pad=0.15', fc='white', ec='#cbd5e1', lw=0.6))

            def coordination(rect):
                center = value.get('center', CENTRES[kind])
                shell = neighbours(kind, center)
                positions = [(center, (0, 0, 0)), *shell]
                colors = species_colors(positions)
                if all(x == center for x, _ in shell):
                    positions[0] = ('center', (0, 0, 0))
                    colors['center'] = '#db7624'
                scene_axes(rect, positions, colors, edges=[(0, i) for i in range(1, len(positions))], hull=True,
                           radius=0.060 if kind in ('nacl', 'diamond') else 0.078,
                           direction=(3.7, 2.6, 1.5))
                return center, len(shell), Counter(label for label, _ in shell)

            title = CELLS[kind][0]
            if kind == 'mixed' and 'sites' not in value:
                title += ' (schematic example)'
            if kind == 'molecule':
                title, names, coords, bonds = data
                positions = list(zip(names, coords))
                colors = species_colors(positions)
                scene_axes([0.045, 0.10, 0.54, 0.74], positions, colors, edges=bonds, radius=0.15,
                           direction=(1.5, 2, 4))
                figure.text(0.64, 0.76, 'Elements', fontsize=15, weight='bold', color=INK)
                for i, name in enumerate(dict.fromkeys(names)):
                    label_line(figure, 0.64, 0.67 - i*0.068, name, colors[name])
                figure.text(0.64, 0.17, 'Bonds shown as connections.\nNot a bond-order diagram.', fontsize=9, color=MUTED)
            elif view == 'coordination':
                center, count, shell = coordination([0.045, 0.10, 0.54, 0.74])
                figure.text(0.63, 0.71, SHAPES[count] + ' shell', fontsize=14, weight='bold', color=INK)
                figure.text(0.63, 0.60, f'Center: {center if center != "X" else "lattice site"}', fontsize=12, color=INK)
                info = ' + '.join(f'{num} {s}' if s != 'X' else str(num) for s, num in shell.items())
                figure.text(0.63, 0.51, f'Nearest neighbors: {info}', fontsize=11, color=INK)
                figure.text(0.63, 0.37, f'Coordination number = {count}', fontsize=12, weight='bold', color=INK)
                figure.text(0.63, 0.23, 'Neighbors may be in adjacent cells.', fontsize=9, color=MUTED)
            else:
                positions = sites(kind) if kind in BASIS else boundary_sites(data)
                colors = species_colors(positions)
                direction = hkl(value.get('direction', [0, 0, 1])) if view == 'projection' else ANGLE
                if view == 'projection':
                    title += ' | [' + ' '.join(map(str, direction)) + '] projection'
                if inset:
                    scene_axes([0.025, 0.33, 0.46, 0.48], positions, colors, lattice=True, direction=direction)
                    center, count, shell = coordination([0.51, 0.30, 0.46, 0.51])
                    figure.text(0.06, 0.28, 'Conventional cell', fontsize=12, weight='bold', color=INK)
                    figure.text(0.56, 0.28, f'Nearest neighbors: {count} ({SHAPES[count].lower()})',
                                fontsize=12, weight='bold', color=INK)
                    if center != 'X':
                        types = ' + '.join(f'{num} {name}' for name, num in shell.items())
                        figure.text(0.56, 0.19, f'Center: {center}  |  Neighbors: {types}', fontsize=11, color=MUTED)
                    totals = composition_totals(boundary_sites(data))
                    for i, (name, qty) in enumerate(sorted(totals.items())):
                        if name == 'X':
                            figure.text(0.06, 0.19, f'Atoms per cell: {qty}', fontsize=11, color=INK)
                        else:
                            label_line(figure, 0.06, 0.19-i*0.062, f'{name}: {qty} per cell', colors[name], size=10)
                else:
                    scene_axes([0.045, 0.10, 0.54, 0.74], positions, colors, lattice=True, direction=direction,
                               projection=view == 'projection', radius=0.045 if kind == 'diamond' else 0.061)
                    figure.text(0.62, 0.73, 'Particles per unit cell', fontsize=14, weight='bold', color=INK)
                    if kind in ('sc', 'bcc', 'fcc'):
                        counts = Counter(label for label, _ in positions)
                        total = 0
                        for i, (label, count) in enumerate(counts.items()):
                            fraction = TYPES[label][1]
                            label_line(figure, 0.62, 0.62-i*0.09, f'{label}: {count} × {fraction} = {count*fraction}',
                                       colors[label], size=11)
                            total += count*fraction
                        figure.text(0.62, 0.37, f'Total = {total}', fontsize=15, weight='bold', color=INK)
                        figure.text(0.62, 0.29, 'Colors indicate site positions.', fontsize=9, color=MUTED)
                    else:
                        totals = composition_totals(positions)
                        for i, (name, qty) in enumerate(sorted(totals.items())):
                            amount = str(qty) if len(str(qty)) < 11 else f'{float(qty):.4g}'
                            label = {'nacl': {'Na': 'Na⁺', 'Cl': 'Cl⁻'}, 'cscl': {'Cs': 'Cs⁺', 'Cl': 'Cl⁻'}}.get(kind, {}).get(name, name)
                            label_line(figure, 0.62, 0.62-i*0.075, f'{label}: {amount}', colors[name])
                        if kind == 'mixed':
                            figure.text(0.62, 0.27, 'Wedges show site occupancy.\nUnfilled sector = vacancy.', fontsize=9, color=MUTED)
                    if view == 'projection':
                        figure.text(0.62, 0.16, '×n = n coincident sites at different depths.\nOrthographic projection, not a section.', fontsize=9, color=MUTED)
            figure.text(0.055, 0.91, title, fontsize=17 if len(title) > 42 else 19, weight='bold', color=INK)
            canvas.print_png(pending)
            remaining()
            pending.replace(path)
        finally:
            pending.unlink(missing_ok=True)
            figure.clear()


def prepare(markdown, directory):
    lines = markdown.splitlines(keepends=True)
    output, expected = [], Counter()
    index = count = 0
    version = hashlib.sha256(Path(__file__).read_bytes() + Path(__file__).with_name('crystal_data.py').read_bytes()).digest()
    while index < len(lines):
        opened = FENCE.fullmatch(lines[index].rstrip('\r\n'))
        if not opened:
            output.append(lines[index])
            index += 1
            continue
        marker, info = opened.groups()
        end = index + 1
        closing = re.compile(r'^[ ]{0,3}' + re.escape(marker[0]) + '{' + str(len(marker)) + r',}[ \t]*$')
        while end < len(lines) and not closing.fullmatch(lines[end].rstrip('\r\n')):
            end += 1
        if info.strip() != 'crystal':
            output.extend(lines[index:end + 1])
            index = end + 1
            continue
        count += 1
        try:
            spec = ''.join(lines[index + 1:end])
            if count > 6 or len(spec) > 6000 or end == len(lines):
                raise ValueError('最多 6 张结构图，每块最多 6000 字符，且必须闭合围栏')
            value = json.loads(spec)
            size = figure_size(value)
            kind, view, _ = parse(value)
            canonical = json.dumps({k: v for k, v in value.items() if k != 'size'}, sort_keys=True).encode()
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / (hashlib.sha256(version + canonical).hexdigest() + '.png')
            digest = png_hash(path)
            if not digest:
                draw(value, path)
                digest = png_hash(path)
            if not digest:
                raise ValueError('PNG 校验失败')
        except (ValueError, RecursionError) as exc:
            raise ValueError(f'第 {count} 幅结构图（草稿第 {index + 1} 行）：{exc}') from None
        label = CELLS[kind][1] + {'cell': '', 'projection': '投影', 'coordination': '配位图'}[view]
        output.append(f'\n![{{figure:{size}}} {label}]({path.as_posix()})\n\n')
        expected[digest] += 1
        index = end + 1
    return ''.join(output), expected
