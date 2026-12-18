import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import diagram_render


GEOMETRY = dict(x=[-4, 4], y=[-3, 6], equal=True, axes=False, objects=[
    dict(id='A', type='point', xy=[0, 3]), dict(id='B', type='point', xy=[-2, 0]),
    dict(id='C', type='point', xy=[2, 0]), dict(id='triangle', type='polygon', points=['A', 'B', 'C']),
    dict(id='bc', type='segment', points=['B', 'C']), dict(id='H', type='foot', point='A', line='bc'),
    dict(id='height', type='segment', points=['A', 'H'], dashed=True),
    dict(id='circle', type='circumcircle', points=['A', 'B', 'C']),
    dict(id='angle', type='angle', points=['A', 'B', 'C'], label='angle'),
])
FUNCTION = dict(x=[-4, 5], y=[-1, 10], objects=[
    dict(id='f', type='function', expr='x^2', domain=[-2, 0], ends=['closed', 'open']),
    dict(id='g', type='function', expr='x+2', domain=[0, 4], ends=['closed', None]),
    dict(id='t', type='tangent', function='f', at=-1, dashed=True),
])
VELOCITY = dict(x=[-1, 6], y=[-1, 9], x_label='t (s)', y_label='v (m/s)', objects=[
    dict(id='v', type='function', expr='x+2', domain=[0, 5]),
    dict(id='S', type='area', function='v', domain=[1, 4], color='green'),
])


def fence(value):
    return '```diagram\n' + json.dumps(value) + '\n```\n'


class DiagramTests(unittest.TestCase):
    def test_scale_and_size_defaults_and_overrides(self):
        defaults = diagram_render.compile_spec(FUNCTION)
        self.assertTrue(defaults['equal'])
        self.assertEqual(defaults['size'], 'normal')
        custom = diagram_render.compile_spec(dict(FUNCTION, equal=False, size='page'))
        self.assertFalse(custom['equal'])
        self.assertEqual(custom['size'], 'page')
        with self.assertRaisesRegex(ValueError, 'size must be'):
            diagram_render.compile_spec(dict(FUNCTION, size=['large']))

    def test_ellipse_roundoff_at_declared_endpoints_keeps_both_vertices(self):
        expr = 'sqrt(1-x^2/0.16)'
        self.assertIsNone(diagram_render.expression(expr)(0.4))
        items = diagram_render.compile_spec(dict(x=[-1, 1], y=[-2, 2], objects=[
            dict(id='upper', type='function', expr=expr, domain=[-0.4, 0.4], ends=['closed', 'closed']),
            dict(id='lower', type='function', expr='-' + expr, domain=[-0.4, 0.4]),
        ]))['items']
        curves = [item['points'] for item in items if item['type'] == 'curve']
        self.assertEqual(len(curves), 2)
        for points in curves:
            self.assertEqual(points[0], [-0.4, 0.0])
            self.assertEqual(points[-1], [0.4, 0.0])
        self.assertIsNone(diagram_render.expression('sqrt(-1e-16)')(0))
        with self.assertRaisesRegex(ValueError, 'no visible, finite curve'):
            diagram_render.compile_spec(dict(x=[-1, 1], y=[-1, 1], objects=[
                dict(id='invalid', type='function', expr='sqrt(-1e-16)', domain=[-1, 1]),
            ]))

    def test_ellipse_focal_chord_uses_constructed_points_and_marks_right_angle(self):
        b = math.sqrt(2)
        objects = [
            dict(id='e', type='ellipse', a=2, b=b),
            dict(id='A', type='ellipse_point', ellipse='e', at='minor+'),
            dict(id='F1', type='ellipse_point', ellipse='e', at='focus-'),
            dict(id='F2', type='ellipse_point', ellipse='e', at='focus+'),
            dict(id='l', type='line', points=['A', 'F1'], visible=False),
            dict(id='B', type='ellipse_intersection', ellipse='e', line='l', branch='last'),
            dict(id='angle', type='angle', points=['F1', 'A', 'F2']),
        ]
        items = diagram_render.compile_spec(dict(x=[-3, 3], y=[-2, 2], objects=objects))['items']
        self.assertFalse(any(item['type'] == 'line' for item in items))
        curve = items[0]['points']
        self.assertEqual(curve[0], curve[-1])
        for x, y in curve:
            self.assertAlmostEqual(x*x + 2*y*y, 4)
        points = {item['label']: item['xy'] for item in items if item['type'] == 'point'}
        self.assertAlmostEqual(points['B'][0], -4*b/3)
        self.assertAlmostEqual(points['B'][1], -b/3)
        self.assertAlmostEqual(math.dist(points['A'], points['F1']), 2)
        self.assertAlmostEqual(math.dist(points['A'], points['F2']), 2)
        self.assertEqual(len(items[-1]['points']), 3)

    def test_translated_vertical_ellipse_intersections_and_diagnostics(self):
        e = ([3, 5], 4, 2, 'y')
        line = ([3, 0], [3, 10])
        self.assertEqual(diagram_render.ellipse_intersection(e, line, 'first'), [3, 1])
        self.assertEqual(diagram_render.ellipse_intersection(e, line, 'last'), [3, 9])
        self.assertEqual(diagram_render.ellipse_intersection(e, line[::-1], 'last'), [3, 1])
        self.assertEqual(diagram_render.ellipse_intersection(e, ([5, 0], [5, 10]), 'last'), [5, 5])
        with self.assertRaisesRegex(ValueError, 'does not intersect'):
            diagram_render.ellipse_intersection(e, ([6, 0], [6, 10]), 'first')
        invalid = dict(id='e', type='ellipse', a=1, b=2)
        with self.assertRaisesRegex(ValueError, 'object 1 .*Ellipse requires'):
            diagram_render.compile_spec(dict(x=[-3, 3], y=[-2, 2], objects=[invalid]))

    def test_required_figures_are_checked_per_question(self):
        draft = '# 数学\n## 椭圆焦点弦\n证明。\n' + fence(GEOMETRY) + '## 分段函数\n求交点。\n'
        with self.assertRaisesRegex(ValueError, '分段函数.*plot 或 diagram'):
            diagram_render.require_figures(draft)
        diagram_render.require_figures(draft + fence(FUNCTION))
        diagram_render.require_figures(draft + '<!-- diagram: omit -->\n')
        diagram_render.require_figures('# 数学\n## 计算\n求 $1+2$。\n')
        with self.assertRaisesRegex(ValueError, '椭圆焦点弦.*diagram 围栏'):
            diagram_render.require_figures('# 数学\n## 椭圆焦点弦\n~~~md\n```diagram\n{}\n```\n~~~\n')

    def test_arc_uses_degrees_direction_and_closes_full_turn(self):
        arc = dict(id='arc', type='arc', center='O', radius=2, start=0, sweep=-90)
        design = dict(x=[-3, 3], y=[-3, 3], objects=[dict(id='O', type='point', xy=[1, 0]), arc])
        points = diagram_render.compile_spec(design)['items'][1]['points']
        self.assertEqual(points[0], [3, 0])
        self.assertAlmostEqual(points[-1][0], 1)
        self.assertAlmostEqual(points[-1][1], -2)
        arc['sweep'] = 360
        points = diagram_render.compile_spec(design)['items'][1]['points']
        self.assertEqual(points[0], points[-1])
        for value in (0, 361, -361):
            arc['sweep'] = value
            with self.assertRaisesRegex(ValueError, 'sweep'):
                diagram_render.compile_spec(design)

    def test_geometry_uses_calculated_foot_and_circle(self):
        items = diagram_render.compile_spec(GEOMETRY)['items']
        foot = next(i for i in items if i.get('label') == 'H')
        self.assertAlmostEqual(foot['xy'][0], 0)
        self.assertAlmostEqual(foot['xy'][1], 0)
        circle = next(i for i in items if i['type'] == 'circle')
        self.assertAlmostEqual(circle['center'][1], 5 / 6)
        self.assertAlmostEqual(circle['radius'], 13 / 6)

    def test_endpoints_tangent_and_area(self):
        items = diagram_render.compile_spec(FUNCTION)['items']
        ends = [(i['xy'], i['open']) for i in items if i['type'] == 'point']
        self.assertEqual(ends, [([-2., 4.], False), ([0., 0.], True), ([0., 2.], False)])
        tangent = next(i for i in items if i['type'] == 'line')['points']
        self.assertAlmostEqual(tangent[1][1] - tangent[0][1], -2, places=6)
        region = next(i for i in diagram_render.compile_spec(VELOCITY)['items'] if i['type'] == 'fill')['points']
        self.assertEqual((region[0], region[1], region[-2], region[-1]), ([1., 0], [1., 3.], [4., 6.], [4., 0]))

    def test_removable_hole_is_split_and_open(self):
        value = dict(x=[-4, 4], y=[-3, 4], objects=[
            dict(id='f', type='function', expr='(x^2-2)/(x-sqrt(2))'),
        ])
        result = diagram_render.compile_spec(value)['items']
        left, right, hole = result
        root = math.sqrt(2)
        self.assertLess(left['points'][-1][0], root)
        self.assertGreater(right['points'][0][0], root)
        self.assertTrue(hole['open'])
        self.assertAlmostEqual(hole['xy'][0], root)
        self.assertAlmostEqual(hole['xy'][1], 2 * root, places=6)

        value['objects'][0].update(expr='x+1', holes=[[1, 2]])
        left, right, hole = diagram_render.compile_spec(value)['items']
        self.assertLess(left['points'][-1][0], 1)
        self.assertGreater(right['points'][0][0], 1)
        self.assertEqual(hole['xy'], [1, 2])
        self.assertTrue(hole['open'])

    def test_denominator_touch_and_sign_jump(self):
        value = dict(x=[-4, 4], y=[-5, 5], objects=[
            dict(id='f', type='function', expr='(x-.123)^2/(x-.123)^2'),
        ])
        result = diagram_render.compile_spec(value)['items']
        self.assertEqual([item['type'] for item in result], ['curve', 'curve', 'point'])
        self.assertTrue(result[-1]['open'])
        self.assertAlmostEqual(result[-1]['xy'][0], .123)
        self.assertAlmostEqual(result[-1]['xy'][1], 1)
        value['objects'][0]['expr'] = '(x-.123)/(floor(x-.123)+.5)'
        self.assertFalse(any(item['type'] == 'point' for item in diagram_render.compile_spec(value)['items']))

    def test_poles_are_split_without_finite_holes(self):
        for expression, poles in [('1/(x-.123)', [.123]), ('tan(x)', [-math.pi/2, math.pi/2])]:
            with self.subTest(expression=expression):
                result = diagram_render.compile_spec(dict(x=[-2.8, 3.3], y=[-3, 4], objects=[
                    dict(id='f', type='function', expr=expression),
                    dict(id='a', type='asymptote', axis='x', at=poles[0]),
                ]))['items']
                self.assertFalse(any(item['type'] == 'point' for item in result))
                paths = [item['points'] for item in result if item['type'] == 'curve']
                self.assertEqual(len(paths), len(poles) + 1)
                for pole in poles:
                    self.assertFalse(any(path[0][0] < pole < path[-1][0] for path in paths))
                self.assertEqual(result[-1]['label'], f'x = {poles[0]:g}')

    def test_invalid_specs_point_to_failed_object_and_do_not_render(self):
        with tempfile.TemporaryDirectory() as temp, patch('diagram_render.draw') as draw:
            for obj in (dict(id='a', type='function', expr='__import__("os")'),
                        dict(id='a', type='circle', center='Nope', through='A'),
                        dict(id='a', type=['point']), dict(id='a', type='point', xy=[0, 1], script='alert(1)')):
                with self.subTest(obj=obj), self.assertRaisesRegex(ValueError, r'Diagram 1, draft line 2: object 1'):
                    diagram_render.prepare('intro\n' + fence(dict(x=[-3, 3], y=[-3, 3], objects=[obj])),
                                           Path(temp), None)
            draw.assert_not_called()

    def test_prepare_cache_and_leave_other_fences(self):
        with tempfile.TemporaryDirectory() as temp, patch('diagram_render.draw') as draw:
            draw.side_effect = lambda spec, path, render: Image.new('RGB', (12, 12), 'blue').save(path)
            original = '```text\n```diagram\n```\n'
            text = original + fence(VELOCITY) + fence(VELOCITY)
            prepared, hashes = diagram_render.prepare(text, Path(temp), None)
            self.assertTrue(prepared.startswith(original))
            self.assertEqual(list(hashes.values()), [2])
            self.assertEqual(diagram_render.prepare(text, Path(temp), None), (prepared, hashes))
            draw.assert_called_once()
