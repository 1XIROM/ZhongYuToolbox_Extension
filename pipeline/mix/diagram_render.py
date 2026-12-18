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
    'ellipse': ('center', 'a', 'b', 'major_axis'),
    'ellipse_point': ('ellipse', 'at', 'degrees'),
    'ellipse_intersection': ('ellipse', 'line', 'branch'),
    'foot': ('point', 'line'), 'segment': ('points',), 'line': ('points', 'visible'),
    'perpendicular': ('point', 'line'), 'circle': ('center', 'through'),
    'circumcircle': ('points',), 'polygon': ('points',), 'angle': ('points',),
    'arc': ('center', 'radius', 'start', 'sweep'),
    'function': ('expr', 'domain', 'ends', 'holes'), 'asymptote': ('axis', 'at'), 'tangent': ('function', 'at'),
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



def ellipse_xy(ellipse, along, across):
    center, _, _, axis = ellipse
    offsets = (along, across) if axis == 'x' else (across, along)
    return [number(value + offset) for value, offset in zip(center, offsets)]


def ellipse_intersection(ellipse, line, branch):
    center, a, b, axis = ellipse
    start, end = line
    # Map the ellipse to the unit circle. The signed direction preserves the
    # defining order of the line points, even for a vertical major axis.
    radii = (a, b) if axis == 'x' else (b, a)
    origin = [(point - middle) / radius for point, middle, radius in zip(start, center, radii)]
    # Use the original direction directly to avoid cancellation in a translated frame.
    direction = vector([0, 0], [(q - p) / r for p, q, r in zip(start, end, radii)])
    signed_distance = cross(direction, origin)
    if abs(signed_distance) > 1 + 1e-12:
        raise ValueError('Line does not intersect the ellipse')
    half_chord = math.sqrt(max(0., 1 - signed_distance**2))
    if branch == 'last':
        offset = half_chord
    elif branch == 'first':
        offset = -half_chord
    else:
        raise ValueError('branch must be first or last in the line point order')
    normal = [-direction[1], direction[0]]
    return [number(middle + radius * (signed_distance * normal_component + offset * direction_component))
            for middle, radius, normal_component, direction_component in zip(center, radii, normal, direction)]

def arc_points(center, radius, start, sweep, segments):
    return [[number(center[0] + radius * math.cos(start + sweep * i / segments)),
             number(center[1] + radius * math.sin(start + sweep * i / segments))]
            for i in range(segments + 1)]


def sample(fn, lo, hi, yrange):
    paths, current = [], []
    span = yrange[1] - yrange[0]
    for i in range(801):
        x = hi if i == 800 else lo + (hi - lo) * i / 800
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


def denominator_zeros(denominators, lo, hi):
    def evaluate(fn, x):
        try:
            return fn(x)
        except (ArithmeticError, ValueError):
            return math.nan

    roots = set()
    xs = [lo + (hi - lo) * i / 400 for i in range(401)]
    for fn in denominators:
        remaining()
        values = [evaluate(fn, x) for x in xs]
        for i, (fa, fb) in enumerate(zip(values, values[1:])):
            if not (math.isfinite(fa) and math.isfinite(fb)):
                continue
            left, right = xs[i:i + 2]
            if fa == 0 and fb != 0:
                roots.add(left)
            elif fb == 0 and fa != 0:
                roots.add(right)
            elif (fa < 0) != (fb < 0) and fa and fb:
                for _ in range(48):
                    mid = (left + right) / 2
                    fm = evaluate(fn, mid)
                    if not math.isfinite(fm) or fm == 0 or mid in (left, right):
                        break
                    if (fm < 0) == (fa < 0):
                        left = mid
                    else:
                        right = mid
                # A sign change across a jump does not establish a denominator zero.
                if abs(fm) <= min(abs(fa), abs(fb)) * 1e-5:
                    roots.add(mid)
        for i in range(1, len(xs) - 1):
            before, center, after = map(abs, values[i - 1:i + 2])
            if not (0 < center < min(before, after) and math.isfinite(max(before, after))):
                continue
            # An even-multiplicity root can be a local minimum without a sign change.
            left, right = xs[i - 1], xs[i + 1]
            if any(left <= root <= right for root in roots):
                continue
            for _ in range(42):
                m1, m2 = (2 * left + right) / 3, (left + 2 * right) / 3
                if abs(evaluate(fn, m1)) <= abs(evaluate(fn, m2)):
                    right = m2
                else:
                    left = m1
            mid = (left + right) / 2
            if abs(evaluate(fn, mid)) <= center * 1e-10:
                roots.add(mid)
    return roots


def removable_height(fn, point, distance, yrange):
    # The two one-sided estimates must agree and converge at a visible height.
    span = yrange[1] - yrange[0]
    estimates = []
    for sign in (-1, 1):
        a, b, c = (fn(point + sign * distance * factor) for factor in (1, .5, .25))
        if None in (a, b, c):
            return None
        coarse, fine = 2 * b - a, 2 * c - b
        if abs(coarse - fine) > span * 1e-4:
            return None
        estimates.append(fine)
    height = sum(estimates) / 2
    if abs(estimates[0] - estimates[1]) <= span * 1e-4 and yrange[0] <= height <= yrange[1]:
        return height
    return None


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
            label = text(item.get('label', name if kind in ('point', 'midpoint', 'intersection', 'foot', 'ellipse_point', 'ellipse_intersection') else ''))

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

            if kind in ('point', 'midpoint', 'intersection', 'foot', 'ellipse_point', 'ellipse_intersection'):
                if kind == 'point':
                    p = xy(item.get('xy'))
                elif kind == 'midpoint':
                    a, b = points('points', 2)
                    p = [(a[i] + b[i]) / 2 for i in range(2)]
                elif kind == 'intersection':
                    (a, b), (c, d) = points('lines', 2, expected='line')
                    p = intersect(a, b, c, d)
                elif kind == 'ellipse_point':
                    ellipse = ref(item.get('ellipse'), 'ellipse')
                    _, a, b, _ = ellipse
                    c = math.sqrt((a - b) * (a + b))
                    locations = {'focus-': (-c, 0), 'focus+': (c, 0), 'major-': (-a, 0),
                                 'major+': (a, 0), 'minor-': (0, -b), 'minor+': (0, b)}
                    location = item.get('at')
                    if 'degrees' in item and 'at' not in item:
                        t = math.radians(number(item['degrees']) % 360)
                        p = ellipse_xy(ellipse, a * math.cos(t), b * math.sin(t))
                    elif 'degrees' not in item and isinstance(location, str) and location in locations:
                        p = ellipse_xy(ellipse, *locations[location])
                    else:
                        raise ValueError('Use one named ellipse point (at) or a numeric degrees parameter')
                elif kind == 'ellipse_intersection':
                    ellipse = ref(item.get('ellipse'), 'ellipse')
                    line = ref(item.get('line'), 'line')
                    p = ellipse_intersection(ellipse, line, item.get('branch'))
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
                visible = item.get('visible', True)
                if type(visible) is not bool:
                    raise ValueError('visible must be a boolean')
                if visible:
                    add('segment' if kind == 'segment' else 'line', points=[a, b])
                    if kind != 'perpendicular':
                        mark([(a[i] + b[i]) / 2 for i in range(2)])
            elif kind == 'ellipse':
                a, b = number(item.get('a')), number(item.get('b'))
                axis = item.get('major_axis', 'x')
                if not 0 < b <= a or a / b > 1e8:
                    raise ValueError('Ellipse requires 0 < b <= a and a supported axis ratio')
                if axis not in ('x', 'y'):
                    raise ValueError('major_axis must be x or y')
                center_value = item.get('center', [0, 0])
                center = ref(center_value, 'point') if isinstance(center_value, str) else xy(center_value)
                ellipse = center, a, b, axis
                registry[name] = ('ellipse', ellipse)
                vertices = [ellipse_xy(ellipse, a * math.cos(math.tau * i / 360),
                                       b * math.sin(math.tau * i / 360)) for i in range(360)]
                add('curve', points=[*vertices, vertices[0]])
                mark(ellipse_xy(ellipse, 0, b))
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
            elif kind == 'arc':
                center_value = item.get('center')
                center = ref(center_value, 'point') if isinstance(center_value, str) else xy(center_value)
                radius = number(item.get('radius'))
                start, sweep = number(item.get('start')), number(item.get('sweep'))
                if radius <= 0 or not 0 < abs(sweep) <= 360:
                    raise ValueError('Arc requires a positive radius and a sweep in (0, 360] degrees by magnitude')
                arc = arc_points(center, radius, math.radians(start % 360), math.radians(sweep), 180)
                if abs(sweep) == 360:
                    arc[-1] = arc[0][:]
                add('curve', points=arc)
                mark(arc[90])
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
                if abs(abs(theta) - math.pi / 2) < 1e-9:
                    corner = [b[i] + radius * (u[i] + v[i]) for i in range(2)]
                    marker = [[b[i] + radius * direction[i] for i in range(2)] for direction in (u, v)]
                    add('curve', points=[marker[0], corner, marker[1]])
                    mark(corner)
                else:
                    arc = arc_points(b, radius, start, theta, 40)
                    add('curve', points=arc)
                    mark(arc[20])
            elif kind == 'asymptote':
                axis, at = item.get('axis'), number(item.get('at'))
                if axis not in ('x', 'y'):
                    raise ValueError('asymptote axis must be x or y')
                axis_range = x if axis == 'x' else y
                if not axis_range[0] <= at <= axis_range[1]:
                    raise ValueError('asymptote must be within the coordinate range')
                add('asymptote', axis=axis, at=at, label=label or f'{axis} = {at:g}')
            elif kind == 'function':
                denominators = []
                expr = item.get('expr')
                fn = expression(expr, denominators=denominators)
                lo, hi = interval(item.get('domain', list(x)))
                endpoint_values = {}
                for endpoint, toward in ((lo, hi), (hi, lo)) if 'domain' in item else ():
                    if fn(endpoint) is None and fn(endpoint + (toward - endpoint) * 1e-6) is not None:
                        # Correct only a few ULPs of negative radicand at a declared boundary.
                        endpoint_values[endpoint] = expression(expr, sqrt_roundoff=True)(endpoint)

                def curve_value(x):
                    return endpoint_values[x] if x in endpoint_values else fn(x)
                ends = item.get('ends', [None, None])
                if not isinstance(ends, list) or len(ends) != 2 or any(e not in (None, 'open', 'closed') for e in ends):
                    raise ValueError('ends must be two values: open, closed or null')
                visible_lo, visible_hi = max(lo, x[0]), min(hi, x[1])
                explicit = item.get('holes', [])
                if not isinstance(explicit, list) or len(explicit) > 16:
                    raise ValueError('holes must be a list of at most 16 [x,y] points')
                holes = dict(xy(point) for point in explicit)
                if any(not lo < point < hi for point in holes):
                    raise ValueError('hole must lie inside the function domain')
                roots = denominator_zeros(denominators, visible_lo, visible_hi) if visible_lo < visible_hi else set()
                tolerance = (visible_hi - visible_lo) * 1e-10
                breaks = sorted(point for point in roots if visible_lo < point < visible_hi
                                and not any(abs(point - hole) <= tolerance for hole in holes))
                breaks = [point for i, point in enumerate(breaks) if not i or point - breaks[i - 1] > tolerance]
                breaks = sorted(set(breaks) | {point for point in holes if visible_lo < point < visible_hi})
                if len(breaks) > 32:
                    raise ValueError('Too many function discontinuities')
                bounds = [visible_lo, *breaks, visible_hi]
                offsets = {point: min(point - bounds[i - 1], bounds[i + 1] - point) * 1e-4
                           for i, point in enumerate(breaks, 1)}
                for point in breaks:
                    if point not in holes:
                        height = removable_height(fn, point, offsets[point], y)
                        if height is not None:
                            holes[point] = height
                paths = []
                for a, b in zip(bounds, bounds[1:]):
                    left, right = a + offsets.get(a, 0), b - offsets.get(b, 0)
                    if left < right:
                        paths.extend(sample(curve_value, left, right, y))
                if not paths:
                    raise ValueError('Function has no visible, finite curve in the coordinate range')
                for path in paths:
                    add('curve', points=path)
                if len(primitives) > 160:
                    raise ValueError('Too many disconnected paths')
                for point, height in holes.items():
                    if visible_lo < point < visible_hi and y[0] <= height <= y[1]:
                        add('point', xy=[point, height], open=True, label='')
                for endpoint, style in zip((lo, hi), ends):
                    if style:
                        height = curve_value(endpoint)
                        if height is None:
                            raise ValueError('Marked endpoint is undefined')
                        add('point', xy=[endpoint, height], open=style == 'open', label='')
                mark(paths[-1][len(paths[-1]) * 2 // 3])
                registry[name] = ('function', (fn, lo, hi, breaks))
            elif kind in ('tangent', 'area'):
                fn, lo, hi, breaks = ref(item.get('function'), 'function')
                if kind == 'tangent':
                    at = number(item.get('at'))
                    d = min(max((hi - lo) * 1e-5, 1e-8), (at - lo) / 2, (hi - at) / 2)
                    if d <= 0 or any(abs(at - point) <= d for point in breaks) or (f := fn(at)) is None or (left := fn(at - d)) is None or (right := fn(at + d)) is None:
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
                    if any(start <= point <= stop for point in breaks) or len(coords) != 1 or len(coords[0]) != 801:
                        raise ValueError('Area requires a continuous finite interval')
                    add('fill', points=[[start, 0], *coords[0], [stop, 0]])
                    mark([(start + stop) / 2, fn((start + stop) / 2) / 2])
            else:
                add('label', xy=xy(item.get('xy')), label=text(item.get('text')))
            registry.setdefault(name, ('other', None))
        except (ValueError, ArithmeticError) as exc:
            raise ValueError(f'object {index} ({kind}): {exc}') from None
    return out



GEOMETRY_TOPICS = re.compile(r'椭圆(?!机|形的图标)|双曲线|抛物线|圆锥曲线|焦点弦|平面几何|解析几何|两圆.{0,8}位置', re.I)
GEOMETRY_RELATIONS = re.compile(r'垂直|平行|相交|相切|切点|垂足|证明|外接|内切|角平分|求.{0,12}(?:面积|角度)')
GEOMETRY_OBJECTS = re.compile(r'三角形|四边形|平行四边形|外接圆|内切圆|圆心|弦长')
GRAPH_TOPICS = re.compile(r'分段函数|函数.{0,12}图[像象]|图[像象].{0,12}(?:交点|对称|切线|渐近线|平移)|(?:竖直|水平|斜)渐近线')


def require_figures(markdown):
    """Check each recognizable geometry or graph-based answer block before rendering."""
    blocks = []
    heading = ''
    prose = []
    figures = set()
    fence = None
    for line in markdown.splitlines():
        if fence:
            closing, kind = fence
            if closing.fullmatch(line):
                figures.add(kind)
                fence = None
            continue
        opening = FENCE.fullmatch(line)
        if opening:
            marker, info = opening.groups()
            fence = (re.compile(r'^[ ]{0,3}' + re.escape(marker[0]) + '{' + str(len(marker)) + r',}[ \t]*$'), info.strip())
        elif re.match(r'^ {0,3}##[ \t]+', line):
            blocks.append((heading, prose, figures))
            heading, prose, figures = line.lstrip()[2:].strip(), [], set()
        else:
            prose.append(line)
    blocks.append((heading, prose, figures))
    missing = []
    intro = ''
    for index, (heading, prose, figures) in enumerate(blocks):
        if index == 0 and len(blocks) > 1:
            intro = next((line for line in prose if line.startswith('# ')), '')
            continue
        if any(line.strip() == '<!-- diagram: omit -->' for line in prose):
            continue
        topic = '\n'.join([intro if index == 1 else '', heading, *prose])
        geometry = GEOMETRY_TOPICS.search(topic) or (GEOMETRY_OBJECTS.search(topic) and GEOMETRY_RELATIONS.search(topic))
        if geometry and 'diagram' not in figures:
            missing.append(f'「{heading[:80] or "正文"}」涉及几何构造，请在该题解析中补上 diagram 围栏')
        elif not geometry and GRAPH_TOPICS.search(topic) and not figures.intersection(('plot', 'diagram')):
            missing.append(f'「{heading[:80] or "正文"}」涉及函数图像，请在该题解析中补上 plot 或 diagram 围栏')
    if missing:
        raise ValueError('Diagram missing: ' + '。'.join(missing))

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
                    (Path(__file__), BASE / 'plot_render.py', VENDOR, SCRIPT, BASE / 'chromium_render.cjs'))).digest()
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
