"""Validated, bounded geometry for static Hofmann figures."""
from collections import Counter
from fractions import Fraction as Q
from itertools import product
from math import dist, gcd, isfinite

CELLS = {
    'sc': ('Simple cubic (SC)', '简单立方'),
    'bcc': ('Body-centered cubic (BCC)', '体心立方'),
    'fcc': ('Face-centered cubic (FCC)', '面心立方'),
    'nacl': ('Rock salt (NaCl)', '氯化钠晶胞'),
    'cscl': ('Cesium chloride (CsCl)', '氯化铯晶胞'),
    'diamond': ('Diamond cubic', '金刚石晶胞'),
    'mixed': ('Mixed occupancy', '混合占位晶胞'),
    'molecule': ('Molecular structure', '分子球棍图'),
}
TYPES = {'Corner': ('#2875b5', Q(1, 8)), 'Face center': ('#db7624', Q(1, 2)),
         'Body center': ('#298660', Q(1))}
O = (0, 0, 0)
H = Q(1, 2)
B = (H, H, H)
FCC = (O, (0, H, H), (H, 0, H), (H, H, 0))
BASIS = {
    'sc': [('X', O)], 'bcc': [('X', O), ('X', B)], 'fcc': [('X', p) for p in FCC],
    'nacl': [('Cl', p) for p in FCC] + [('Na', ((x + H) % 1, y, z)) for x, y, z in FCC],
    'cscl': [('Cl', O), ('Cs', B)],
    'diamond': [('C', p) for p in FCC] + [('C', tuple(x + Q(1, 4) for x in p)) for p in FCC],
}
CENTRES = {'sc': 'X', 'bcc': 'X', 'fcc': 'X', 'nacl': 'Na', 'cscl': 'Cs', 'diamond': 'C'}
SHAPES = {4: 'Tetrahedral', 6: 'Octahedral', 8: 'Cubic', 12: 'Cuboctahedral'}
# Schematic Cartesian coordinates; explicit bonds only, no guessed connectivity.
MOLECULES = {
    'h2o': ('H2O', ('O', 'H', 'H'), ((0, 0, 0), (0.76, 0.59, 0), (-0.76, 0.59, 0)), ((0, 1), (0, 2))),
    'co2': ('CO2', ('C', 'O', 'O'), ((0, 0, 0), (-1.16, 0, 0), (1.16, 0, 0)), ((0, 1), (0, 2))),
    'nh3': ('NH3', ('N', 'H', 'H', 'H'), ((0, 0, 0.38), (0.94, 0, 0), (-0.47, 0.814, 0),
                                        (-0.47, -0.814, 0)), ((0, 1), (0, 2), (0, 3))),
    'ch4': ('CH4', ('C', 'H', 'H', 'H', 'H'), ((0, 0, 0), (0.63, 0.63, 0.63), (0.63, -0.63, -0.63),
                                             (-0.63, 0.63, -0.63), (-0.63, -0.63, 0.63)),
            ((0, 1), (0, 2), (0, 3), (0, 4))),
}
MIXED_DEFAULT = [({'Na': Q(1, 2), 'K': Q(1, 4)}, O), ('Cl', B)]


def boundary_sites(basis):
    return [(species, p) for species, xyz in basis
            for p in product(*[(0, 1) if x == 0 else (x,) for x in xyz])]


def sharing(xyz):
    return Q(1, 2 ** sum(x in (0, 1) for x in xyz))


def composition_totals(positions):
    totals = Counter()
    for species, xyz in positions:
        pairs = species.items() if isinstance(species, dict) else [(species, 1)]
        for symbol, fraction in pairs:
            totals[symbol] += fraction * sharing(xyz)
    return totals


def sites(kind):
    if not isinstance(kind, str) or kind not in BASIS:
        raise ValueError('无对应晶胞模板')
    positions = boundary_sites(BASIS[kind])
    if kind in ('sc', 'bcc', 'fcc'):
        types = {3: 'Corner', 1: 'Face center', 0: 'Body center'}
        return [(types[sum(x in (0, 1) for x in xyz)], xyz) for _, xyz in positions]
    return positions


def neighbours(kind, centre):
    """Find exactly the nearest shell in neighbouring conventional cells."""
    basis = BASIS[kind]
    origin = next(xyz for label, xyz in basis if label == centre)
    distances = []
    for species, xyz in basis:
        for offset in product((-1, 0, 1), repeat=3):
            p = tuple(x + d - c for x, d, c in zip(xyz, offset, origin))
            squared = sum(x*x for x in p)
            if squared:
                distances.append((squared, species, p))
    minimum = min(d for d, _, _ in distances)
    return [(label, p) for d, label, p in distances if d == minimum]


def projection_groups(positions, direction):
    """Cross products give exact coincident columns for the specified cubic direction."""
    u, v, w = direction
    groups = {}
    for species, (x, y, z) in positions:
        key = (y*w-z*v, z*u-x*w, x*v-y*u)
        depth = x*u + y*v + z*w
        groups.setdefault(key, []).append((depth, species, (x, y, z)))
    return [sorted(group, key=lambda item: item[0]) for group in groups.values()]


def finite(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high or not isfinite(value):
        raise ValueError('数值超出允许范围或不是有限数字')
    return value


def vector(raw, low, high):
    if not isinstance(raw, list) or len(raw) != 3:
        raise ValueError('坐标须为三个数字组成的数组')
    return tuple(finite(x, low, high) for x in raw)


def hkl(raw):
    if (not isinstance(raw, list) or len(raw) != 3 or any(type(x) != int or abs(x) > 6 for x in raw)
            or not any(raw)):
        raise ValueError('direction 须为三个 -6 到 6 的整数，且不全为零')
    divisor = gcd(gcd(raw[0], raw[1]), raw[2])
    return tuple(x // divisor for x in raw)


ELEMENTS = frozenset(('H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn '
    'Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd '
    'Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf '
    'Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og').split())


def symbol(raw):
    if not isinstance(raw, str) or raw not in ELEMENTS:
        raise ValueError('元素标记必须为有效的元素符号，如 Na、Cl')
    return raw


def mixed_basis(raw):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 8:
        raise ValueError('sites 须给出 1–8 个独立晶位')
    result, seen = [], set()
    for row in raw:
        if not isinstance(row, dict) or set(row) != {'xyz', 'occupancy'}:
            raise ValueError('每个晶位必须提供 xyz 和 occupancy')
        point = tuple(Q(str(x)) for x in vector(row['xyz'], 0, 1))
        if 1 in point or point in seen:
            raise ValueError('分数坐标须在 [0,1) 内且不能重复；边界等价位由程序补齐')
        seen.add(point)
        occupancy = row['occupancy']
        if not isinstance(occupancy, dict) or not 1 <= len(occupancy) <= 4:
            raise ValueError('occupancy 须包含 1–4 种元素及其占比')
        mixture = {symbol(k): Q(str(finite(v, 0.0001, 1))) for k, v in occupancy.items()}
        if sum(mixture.values()) > 1:
            raise ValueError('同一晶位的占比之和不得大于 1；不足 1 为缺位')
        result.append((mixture, point))
    if len({s for mixture, _ in result for s in mixture}) > 4:
        raise ValueError('混合占位图最多使用 4 种元素')
    if not any(len(mix) > 1 or sum(mix.values()) < 1 for mix, _ in result):
        raise ValueError('混合占位图须至少有一个混占或部分占位晶位')
    expanded = boundary_sites(result)
    if any(dist(x, y) < 0.09 for i, (_, x) in enumerate(expanded)
           for _, y in expanded[i+1:]):
        raise ValueError('存在距离过小的晶位，无法清楚绘图')
    return result


def molecule(value):
    if 'preset' in value:
        preset = value['preset']
        if set(value) & {'atoms', 'bonds'} or not isinstance(preset, str) or preset not in MOLECULES:
            raise ValueError('preset 只能是 h2o、co2、nh3 或 ch4，不能和 atoms/bonds 混用')
        return MOLECULES[preset]
    raw, edges = value.get('atoms'), value.get('bonds')
    if not isinstance(raw, list) or not 2 <= len(raw) <= 20 or not isinstance(edges, list) or not 1 <= len(edges) <= 40:
        raise ValueError('自定义分子须提供 2–20 个 atoms 和 1–40 条显式 bonds')
    species, coords = [], []
    for atom in raw:
        if not isinstance(atom, dict) or set(atom) != {'element', 'xyz'}:
            raise ValueError('每个 atom 只接受 element 和 xyz')
        species.append(symbol(atom['element']))
        coords.append(vector(atom['xyz'], -20, 20))
    if len(set(species)) > 6 or any(dist(x, y) < 0.16 for i, x in enumerate(coords) for y in coords[i+1:]):
        raise ValueError('最多 6 种元素，原子间距不得小于 0.16')
    bonds = set()
    for edge in edges:
        if (not isinstance(edge, list) or len(edge) != 2
                or any(type(i) != int or not 0 <= i < len(coords) for i in edge) or edge[0] == edge[1]):
            raise ValueError('bond 必须是两个不同的 0 起始原子下标')
        pair = tuple(sorted(edge))
        if pair in bonds:
            raise ValueError('bond 重复')
        bonds.add(pair)
    return 'Molecular structure', species, coords, sorted(bonds)


def parse(value):
    if not isinstance(value, dict):
        raise ValueError('须填写一个 JSON 对象')
    kind = value.get('type')
    if not isinstance(kind, str) or kind not in CELLS:
        raise ValueError('type 只能是 sc、bcc、fcc、nacl、cscl、diamond、mixed 或 molecule')
    view = value.get('view', 'cell')
    allowed = {'type', 'size', 'view'}
    if view == 'projection':
        allowed.add('direction')
    if kind == 'molecule':
        allowed.update(('preset', 'atoms', 'bonds'))
        if view != 'cell':
            raise ValueError('分子球棍图无需设置 view 或 direction')
        data = molecule(value)
    else:
        if view not in ('cell', 'projection', 'coordination'):
            raise ValueError('view 只能是 cell、projection 或 coordination')
        if kind == 'mixed':
            allowed.add('sites')
            data = mixed_basis(value['sites']) if 'sites' in value else MIXED_DEFAULT
        else:
            data = BASIS[kind]
        if view == 'coordination':
            if kind not in CENTRES:
                raise ValueError('配位图仅支持已知晶胞模板')
            allowed.add('center')
            centre = value.get('center', CENTRES[kind])
            if not any(label == centre for label, _ in data):
                raise ValueError('center 须为该模板中的元素符号；单组分立方模板省略 center')
        if view == 'cell' and 'coordination' in value:
            allowed.add('coordination')
            if type(value['coordination']) is not bool or (value['coordination'] and kind not in CENTRES):
                raise ValueError('coordination 只对已知晶胞模板接受布尔值')
            if value['coordination']:
                allowed.add('center')
                centre = value.get('center', CENTRES[kind])
                if not any(label == centre for label, _ in data):
                    raise ValueError('center 须为该模板中的元素符号')
    if value.keys() - allowed:
        raise ValueError('存在未知或不能与此图组合的字段')
    if view == 'projection':
        hkl(value.get('direction', [0, 0, 1]))
    return kind, view, data
