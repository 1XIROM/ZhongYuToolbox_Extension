import json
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
