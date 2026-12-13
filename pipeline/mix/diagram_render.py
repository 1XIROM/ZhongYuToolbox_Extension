"""Compile bounded 2D diagram descriptions into static JSXGraph PNGs."""
from collections import Counter
import hashlib
from html import escape
import json
import math
from pathlib import Path
import re
import tempfile

from PIL import Image, ImageChops

from chem_render import png_hash
from cloudnotes import CloudError
from plot_render import FENCE, expression, interval
from task_deadline import remaining

BASE = Path(__file__).resolve().parent
VENDOR = BASE / 'vendor' / 'jsxgraph' / 'jsxgraphcore.js'
SCRIPT = BASE / 'diagram_board.js'
COLORS = dict(blue='#185899', red='#a92e40', green='#267452', purple='#704293',
              gray='#566579', black='#202d40', orange='#9c4d0c')
FIELDS = {
    'point': ('xy',), 'midpoint': ('points',), 'intersection': ('lines',),
    'foot': ('point', 'line'), 'segment': ('points',), 'line': ('points',),
    'perpendicular': ('point', 'line'), 'circle': ('center', 'through'),
    'circumcircle': ('points',), 'polygon': ('points',), 'angle': ('points',),
    'function': ('expr', 'domain', 'ends'), 'tangent': ('function', 'at'),
    'area': ('function', 'domain'), 'label': ('xy', 'text'),
}


def number(value):
    if type(value) not in (float, int) or not -1e8 <= value <= 1e8:
        raise ValueError('Expected a finite number between -1e8 and 1e8')
    return float(value)


def text(value, limit=80):
    if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 for c in value):
        raise ValueError(f'Labels must be plain text, up to {limit} characters')
    return value


def vector(a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if not length:
        raise ValueError('A line requires two distinct points')
    return dx / length, dy / length


def cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def intersect(a, b, c, d):
    u, v = vector(a, b), vector(c, d)
    determinant = cross(u, v)
    if abs(determinant) < 1e-10:
        raise ValueError('Parallel lines do not have a unique intersection')
    t = cross((c[0] - a[0], c[1] - a[1]), v) / determinant
    return [number(a[0] + t * u[0]), number(a[1] + t * u[1])]


def sample(fn, lo, hi, yrange):
    paths, current = [], []
    span = yrange[1] - yrange[0]
    for i in range(801):
        x = lo + (hi - lo) * i / 800
        y = fn(x)
        if y is None or abs(y - yrange[0]) > 8 * span or (current and abs(y - current[-1][1]) > 2 * span):
            if len(current) >= 2:
                paths.append(current)
            current = []
        if y is not None and abs(y - yrange[0]) <= 8 * span:
            current.append([x, y])
    if len(current) >= 2:
        paths.append(current)
    return paths


def compile_spec(value):
    if not isinstance(value, dict) or set(value) - {'x', 'y', 'title', 'x_label', 'y_label', 'axes', 'equal', 'size', 'objects'}:
        raise ValueError('Expected x, y, objects and optional title, x_label, y_label, axes, equal, size')
    x, y = interval(value.get('x')), interval(value.get('y'))
    axes, equal = value.get('axes', True), value.get('equal', True)
    if type(axes) is not bool or type(equal) is not bool:
        raise ValueError('axes and equal must be booleans')
    objects = value.get('objects')
    if not isinstance(objects, list) or not 1 <= len(objects) <= 40:
        raise ValueError('Expected 1 to 40 objects')
    size = value.get('size', 'normal')
    if size not in ('normal', 'large', 'page'):
        raise ValueError('size must be normal, large, or page')
    out = dict(x=x, y=y, axes=axes, equal=equal, size=size,
               **{key: text(value.get(key, '')) for key in ('title', 'x_label', 'y_label')})
    primitives = out['items'] = []
    registry = {}

    def ref(name, expected):
        if isinstance(name, str) and name in registry and registry[name][0] == expected:
            return registry[name][1]
        raise ValueError(f'Reference must name an earlier {expected}')

    def xy(value):
        if not isinstance(value, list) or len(value) != 2:
            raise ValueError('Expected [x,y]')
        return [number(v) for v in value]

    for index, item in enumerate(objects, 1):
        kind = 'unknown'
        try:
            remaining()
            if not isinstance(item, dict) or not isinstance(item.get('type'), str) or item['type'] not in FIELDS:
                raise ValueError('Unknown object type')
            kind, name = item['type'], item.get('id')
            if not isinstance(name, str) or not re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,23}', name) or name in registry:
                raise ValueError('id must be a unique ASCII identifier')
            if set(item) - {'type', 'id', 'label', 'color', 'dashed', *FIELDS[kind]}:
                raise ValueError('Unexpected field for this object type')
            color, dashed = item.get('color', 'blue'), item.get('dashed', False)
            if not isinstance(color, str) or color not in COLORS or type(dashed) is not bool:
                raise ValueError('Use an allowed color and a boolean dashed value')
            label = text(item.get('label', name if kind in ('point', 'midpoint', 'intersection', 'foot') else ''))

            def add(type_, **data):
                primitives.append(dict(type=type_, color=COLORS[color], dashed=dashed, **data))

            def points(key, lo, hi=None, expected='point'):
                names = item.get(key)
                if not isinstance(names, list) or not lo <= len(names) <= (hi or lo):
                    raise ValueError(f'{key} requires {lo} to {hi or lo} references')
                return [ref(n, expected) for n in names]

            def mark(where):
                if label:
                    add('label', xy=where, label=label)

            if kind in ('point', 'midpoint', 'intersection', 'foot'):
                if kind == 'point':
                    p = xy(item.get('xy'))
                elif kind == 'midpoint':
                    a, b = points('points', 2)
                    p = [(a[i] + b[i]) / 2 for i in range(2)]
                elif kind == 'intersection':
                    (a, b), (c, d) = points('lines', 2, expected='line')
                    p = intersect(a, b, c, d)
                else:
                    a, b = ref(item.get('line'), 'line')
                    p = ref(item.get('point'), 'point')
                    u = vector(a, b)
                    t = sum((p[i] - a[i]) * u[i] for i in range(2))
                    p = [number(a[i] + t * u[i]) for i in range(2)]
                registry[name] = ('point', p)
                add('point', xy=p, open=False, label=label)
            elif kind in ('line', 'segment', 'perpendicular'):
                if kind == 'perpendicular':
                    c, d = ref(item.get('line'), 'line')
                    a = ref(item.get('point'), 'point')
                    u, v = vector(c, d)
                    scale = max(x[1] - x[0], y[1] - y[0])
                    b = [a[0] - v * scale, a[1] + u * scale]
                else:
                    a, b = points('points', 2)
                    vector(a, b)
                registry[name] = ('line', (a, b))
                add('segment' if kind == 'segment' else 'line', points=[a, b])
                if kind != 'perpendicular':
                    mark([(a[i] + b[i]) / 2 for i in range(2)])
            elif kind in ('circle', 'circumcircle'):
                if kind == 'circle':
                    c, a = ref(item.get('center'), 'point'), ref(item.get('through'), 'point')
                else:
                    a, b, d = points('points', 3)
                    u, v = vector(a, b), vector(a, d)
                    m = [(a[i] + b[i]) / 2 for i in range(2)]
                    n = [(a[i] + d[i]) / 2 for i in range(2)]
                    c = intersect(m, [m[0] - u[1], m[1] + u[0]], n, [n[0] - v[1], n[1] + v[0]])
                r = number(math.dist(c, a))
                if not r:
                    raise ValueError('Circle requires a positive radius')
                add('circle', center=c, radius=r)
                mark([c[0], c[1] + r])
            elif kind == 'polygon':
                vertices = points('points', 3, 16)
                if len(set(map(tuple, vertices))) != len(vertices) or abs(sum(
                        cross(a, b) for a, b in zip(vertices, vertices[1:] + vertices[:1]))) <= 1e-12:
                    raise ValueError('Polygon vertices must form a nondegenerate boundary')
                add('polygon', points=vertices)
                mark([sum(p[i] for p in vertices) / len(vertices) for i in range(2)])
            elif kind == 'angle':
                a, b, c = points('points', 3)
                u, v = vector(b, a), vector(b, c)
                theta = math.atan2(cross(u, v), sum(i*j for i, j in zip(u, v)))
                if not abs(theta) or abs(theta) >= math.pi - 1e-10:
                    raise ValueError('Angle requires two noncollinear rays')
                radius = min(x[1] - x[0], y[1] - y[0], math.dist(a,b)*3, math.dist(c,b)*3) * .10
                start = math.atan2(u[1], u[0])
                arc = [[b[0] + radius*math.cos(start+theta*i/40), b[1] + radius*math.sin(start+theta*i/40)]
                       for i in range(41)]
                add('curve', points=arc)
                mark(arc[20])
            elif kind == 'function':
                fn = expression(item.get('expr'))
                lo, hi = interval(item.get('domain', list(x)))
                ends = item.get('ends', [None, None])
                if not isinstance(ends, list) or len(ends) != 2 or any(e not in (None, 'open', 'closed') for e in ends):
                    raise ValueError('ends must be two values: open, closed or null')
                visible_lo, visible_hi = max(lo, x[0]), min(hi, x[1])
                paths = sample(fn, visible_lo, visible_hi, y) if visible_lo < visible_hi else []
                if not paths:
                    raise ValueError('Function has no visible, finite curve in the coordinate range')
                for path in paths:
                    add('curve', points=path)
                if len(primitives) > 160:
                    raise ValueError('Too many disconnected paths')
                for endpoint, style in zip((lo, hi), ends):
                    if style:
                        height = fn(endpoint)
                        if height is None:
                            raise ValueError('Marked endpoint is undefined')
                        add('point', xy=[endpoint, height], open=style == 'open', label='')
                mark(paths[-1][len(paths[-1]) * 2 // 3])
                registry[name] = ('function', (fn, lo, hi))
            elif kind in ('tangent', 'area'):
                fn, lo, hi = ref(item.get('function'), 'function')
                if kind == 'tangent':
                    at = number(item.get('at'))
                    d = min(max((hi - lo) * 1e-5, 1e-8), (at - lo) / 2, (hi - at) / 2)
                    if d <= 0 or (f := fn(at)) is None or (left := fn(at - d)) is None or (right := fn(at + d)) is None:
                        raise ValueError('Tangent requires a finite interior point')
                    m1, m2 = (f - left) / d, (right - f) / d
                    if abs(m1-m2) > .003 * max(1, min(abs(m1), abs(m2))):
                        raise ValueError('No stable finite derivative at this point')
                    a, b = [at, f], [at + 1, number(f + (m1 + m2) / 2)]
                    add('line', points=[a, b])
                    registry[name] = ('line', (a, b))
                    mark(a)
                else:
                    start, stop = interval(item.get('domain'))
                    if not max(lo, x[0]) <= start < stop <= min(hi, x[1]):
                        raise ValueError('Area interval must lie in the visible function domain')
                    coords = sample(fn, start, stop, y)
                    if len(coords) != 1 or len(coords[0]) != 801:
                        raise ValueError('Area requires a continuous finite interval')
                    add('fill', points=[[start, 0], *coords[0], [stop, 0]])
                    mark([(start + stop) / 2, fn((start + stop) / 2) / 2])
            else:
                add('label', xy=xy(item.get('xy')), label=text(item.get('text')))
            registry.setdefault(name, ('other', None))
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f'object {index} ({kind}): {exc}') from None
    return out


def draw(spec, path, render):
    if not VENDOR.is_file() or not SCRIPT.is_file():
        raise CloudError('Local JSXGraph runtime is missing', diagnostic='diagram_runtime_missing')
    template = '''<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src file:; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; base-uri 'none'">
<style>body{margin:0;background:white;color:#202d40;font:20px 'Microsoft YaHei',Arial,sans-serif}
#title{text-align:center;font-weight:bold;height:38px;padding-top:8px;box-sizing:border-box}
#board{position:relative;width:916px;height:536px;margin-left:57px;overflow:hidden;border:1px solid #e1e7ef}
#ylabel{margin-left:57px;height:25px}#xlabel{text-align:right;padding-right:28px;padding-top:8px}
.JXGtext{position:absolute;white-space:nowrap}</style></head><body><div id="title"></div><div id="ylabel"></div><div id="board"></div><div id="xlabel"></div>
<template id="data">{data}</template><script src="{library}"></script><script src="{script}"></script></body></html>'''
    # Use replacements instead of format() because the template includes CSS braces.
    html = (template.replace('{library}', VENDOR.as_uri()).replace('{script}', SCRIPT.as_uri())
            .replace('{data}', escape(json.dumps(spec, ensure_ascii=False, allow_nan=False))))
    with tempfile.TemporaryDirectory(prefix='diagram-', dir=path.parent, ignore_cleanup_errors=True) as tmp:
        source, pending = Path(tmp) / 'board.html', Path(tmp) / 'board.png'
        source.write_text(html, encoding='utf8')
        render(source, pending, Path(tmp) / 'browser')
        try:
            with Image.open(pending) as png:
                pixels = png.convert('RGB')
                if pixels.size != (2000, 1280) or not ImageChops.difference(
                        pixels, Image.new('RGB', pixels.size, 'white')).getbbox() or not png_hash(pending):
                    raise ValueError('invalid PNG or unexpected dimensions')
        except (ValueError, OSError):
            raise CloudError('JSXGraph output failed PNG validation', diagnostic='diagram_bad_png') from None
        pending.replace(path)


def prepare(markdown, directory, render):
    lines = markdown.splitlines(keepends=True)
    output, expected = [], Counter()
    index = count = 0
    version = None
    while index < len(lines):
        match = FENCE.fullmatch(lines[index].rstrip('\r\n'))
        if not match:
            output.append(lines[index]); index += 1
            continue
        marker, info = match.groups()
        end = index + 1
        closing = re.compile(r'^[ ]{0,3}' + re.escape(marker[0]) + '{' + str(len(marker)) + r',}[ \t]*$')
        while end < len(lines) and not closing.fullmatch(lines[end].rstrip('\r\n')):
            end += 1
        if info.strip() != 'diagram':
            output.extend(lines[index:end + 1]); index = end + 1
            continue
        count += 1
        try:
            raw = ''.join(lines[index + 1:end])
            if count > 6 or len(raw) > 12000 or end == len(lines):
                raise ValueError('Use at most six diagrams, each with a closed fence and at most 12000 characters')
            spec = compile_spec(json.loads(raw))
            if version is None:
                if not VENDOR.is_file() or not SCRIPT.is_file():
                    raise CloudError('Local JSXGraph runtime is missing', diagnostic='diagram_runtime_missing')
                version = hashlib.sha256(b''.join(p.read_bytes() for p in
                    (Path(__file__), VENDOR, SCRIPT, BASE / 'chromium_render.cjs'))).digest()
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / (hashlib.sha256(version + raw.encode('utf-8')).hexdigest() + '.png')
            if not (checksum := png_hash(path)):
                draw(spec, path, render)
                checksum = png_hash(path)
            expected[checksum] += 1
            output.append(f'\n![{{figure:{spec["size"]}}} JSXGraph diagram {count}]({path.as_posix()})\n\n')
        except (ValueError, RecursionError) as exc:
            raise ValueError(f'Diagram {count}, draft line {index + 1}: {exc}') from None
        index = end + 1
    return ''.join(output), expected
