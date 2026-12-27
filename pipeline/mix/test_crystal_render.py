import importlib.util
import json
import tempfile
import unittest
from collections import Counter
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import crystal_render as c
import crystal_data as d


def fence(kind, size='normal'):
    return '```crystal\n{"type":"%s","size":"%s"}\n```\n' % (kind, size)


class CrystalTests(unittest.TestCase):
    def test_coordinates_and_shared_atom_counts(self):
        for kind, drawn, total in [('sc', 8, 1), ('bcc', 9, 2), ('fcc', 14, 4)]:
            with self.subTest(kind=kind):
                sites = c.sites(kind)
                self.assertEqual(len({xyz for _, xyz in sites}), drawn)
                self.assertEqual(sum(c.TYPES[label][1] for label, _ in sites), total)
                for label, xyz in sites:
                    self.assertEqual(xyz.count(0.5), {'Corner': 0, 'Face center': 2, 'Body center': 3}[label])
                    self.assertTrue(all(x in (0, 0.5, 1) for x in xyz))

    def test_multielement_counts_and_nearest_shells(self):
        for kind, totals in (('nacl', {'Na': 4, 'Cl': 4}), ('cscl', {'Cs': 1, 'Cl': 1}),
                             ('diamond', {'C': 8})):
            self.assertEqual(d.composition_totals(d.sites(kind)), totals)
        for kind, count in zip(d.BASIS, (6, 8, 12, 6, 8, 4)):
            for center in {label for label, _ in d.BASIS[kind]}:
                with self.subTest(kind=kind, center=center):
                    shell = d.neighbours(kind, center)
                    self.assertEqual(len(shell), count)
                    self.assertEqual(len({sum(x*x for x in p) for _, p in shell}), 1)
                    self.assertEqual(len({p for _, p in shell}), count)
                    if kind in ('nacl', 'cscl'):
                        self.assertNotIn(center, {label for label, _ in shell})
        with self.assertRaises(ValueError):
            d.parse({'type': 'nacl', 'view': 'coordination', 'center': 'C'})

    def test_projection_columns_and_directions(self):
        positions = d.sites('fcc')
        columns = d.projection_groups(positions, d.hkl([0, 0, 2]))
        self.assertEqual(sorted(map(len, columns)), [1, 1, 1, 1, 2, 2, 2, 2, 2])
        forward = d.projection_groups(positions, d.hkl([1, 1, 0]))
        reverse = d.projection_groups(positions, d.hkl([-1, -1, 0]))
        self.assertEqual([[row[2] for row in group] for group in reverse],
                         [[row[2] for row in reversed(group)] for group in forward])
        for direction in ([0, 0, 0], [7, 0, 0], [True, 0, 0], [1, 1]):
            with self.assertRaises(ValueError):
                d.parse({'type': 'fcc', 'view': 'projection', 'direction': direction})

    def test_mixed_occupancy_and_vacancy(self):
        result = d.mixed_basis([{'xyz': [0, 0, 0], 'occupancy': {'Na': .5, 'K': .25}},
                                {'xyz': [.5, .5, .5], 'occupancy': {'Cl': 1}}])
        self.assertEqual(1 - sum(result[0][0].values()), Fraction(1, 4))
        self.assertEqual(d.composition_totals(d.boundary_sites(result)),
                         {'Na': Fraction(1, 2), 'K': Fraction(1, 4), 'Cl': 1})
        for occupancy in ({'Na': .5, 'K': .51}, {'Na': -0.1}, {'Na': float('nan')},
                          {'not-an-element': .5}, {'Na': True}, {'Na': 1}):
            with self.assertRaises(ValueError):
                d.mixed_basis([{'xyz': [0, 0, 0], 'occupancy': occupancy}])
        for xyz in ([1, 0, 0], [-.2, 0, 0], [0, 0]):
            with self.assertRaises(ValueError):
                d.mixed_basis([{'xyz': xyz, 'occupancy': {'Na': .5}}])

    def test_molecules_require_explicit_bonds_for_custom_coordinates(self):
        for preset, count in [('h2o', 2), ('co2', 2), ('nh3', 3), ('ch4', 4)]:
            _, _, data = d.parse({'type': 'molecule', 'preset': preset})
            self.assertEqual(len(data[1]), count + 1)
            self.assertEqual(len(data[3]), count)
        atoms = [{'element': 'O', 'xyz': [0, 0, 0]}, {'element': 'H', 'xyz': [1, 0, 0]},
                 {'element': 'H', 'xyz': [0, 1, 0]}]
        base = {'type': 'molecule', 'atoms': atoms}
        _, _, data = d.parse(dict(base, bonds=[[2, 0]]))
        self.assertEqual(data[3], [(0, 2)])
        for options in ({}, {'bonds': [[0, 3]]}, {'bonds': [[0, 1], [1, 0]]},
                        {'bonds': [[1, 1]]}, {'preset': 'h2o'}):
            with self.assertRaises(ValueError):
                d.parse(dict(base, **options))

    @unittest.skipUnless(importlib.util.find_spec('hofmann'), 'Hofmann requires Python 3.11+')
    def test_extended_specs_render_png_and_preserve_order(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            specs = [{'type': 'nacl', 'coordination': True, 'center': 'Cl', 'size': 'page'},
                     {'type': 'cscl', 'view': 'coordination', 'size': 'large'},
                     {'type': 'diamond'}, {'type': 'fcc', 'view': 'projection', 'direction': [1, 1, 0]},
                     {'type': 'mixed'}, {'type': 'molecule', 'preset': 'co2'}]
            md = ''.join(f'```crystal\n{json.dumps(spec)}\n```\n' for spec in specs)
            out, hashes = c.prepare(md, root)
            paths = [Path(line.partition('](')[2][:-1]) for line in out.splitlines() if line.startswith('![')]
            self.assertEqual(len(paths), 6)
            self.assertEqual(hashes, Counter(c.png_hash(path) for path in paths))
            self.assertEqual(len(hashes), 6)
            for path in paths:
                with Image.open(path) as image:
                    self.assertEqual(image.format, 'PNG')
                    image.verify()
            self.assertIn('{figure:page}', out)
            self.assertIn('{figure:large}', out)
            with patch.object(c, 'draw', side_effect=AssertionError('cache should be reused')):
                self.assertEqual(c.prepare(md, root), (out, hashes))

    def test_invalid_specs_report_draft_line_and_nested_sample_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for spec in (fence('unknown'), fence('sc', 'auto'), fence('sc').replace('"type"', '"file"'),
                         '```crystal\n{"type":"sc"}\n'):
                with self.assertRaisesRegex(ValueError, '草稿第 2 行'):
                    c.prepare('# test\n' + spec, root)
            wrapped = '````markdown\n' + fence('sc') + '````\n'
            self.assertEqual(c.prepare(wrapped, root), (wrapped, Counter()))
            self.assertEqual(list(root.iterdir()), [])

    @unittest.skipUnless(importlib.util.find_spec('hofmann'), 'Hofmann requires Python 3.11+')
    def test_png_geometry_colors_and_cached_reuse(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for kind, size in [('sc', 'normal'), ('bcc', 'large'), ('fcc', 'page')]:
                md = fence(kind, size)
                out, hashes = c.prepare(md, root)
                self.assertIn(f'{{figure:{size}}}', out)
                path = Path(out.strip().partition('](')[2][:-1])
                with Image.open(path) as image:
                    self.assertEqual((image.format, image.size), ('PNG', (1280, 720)))
                    image.verify()
                with Image.open(path) as image:
                    left = image.convert('RGB').crop((0, 100, 720, 610))
                    colors = {rgb for _, rgb in left.getcolors(left.width * left.height)}
                    for label, (color, _) in c.TYPES.items():
                        rgb = tuple(bytes.fromhex(color[1:]))
                        self.assertEqual(rgb in colors, label in dict(c.sites(kind)))
                self.assertEqual(hashes, Counter({c.png_hash(path): 1}))
                with patch.object(c, 'draw', side_effect=AssertionError('cache should be reused')):
                    self.assertEqual(c.prepare(md, root), (out, hashes))
