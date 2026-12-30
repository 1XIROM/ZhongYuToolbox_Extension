import importlib.util
import unittest

from PIL import Image, ImageChops, ImageDraw

from chem_render import DRAW_SCRIPT


spec = importlib.util.spec_from_file_location("chem_draw", DRAW_SCRIPT)
draw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(draw)


def ink(image):
    return ImageChops.invert(image.convert("L")).getbbox()


class ChemicalCaptionTests(unittest.TestCase):
    def test_water_caption_preserves_all_ink_on_narrow_molecule(self):
        molecule = Image.new("RGBA", (50, 30), "white")
        result = draw._add_caption(molecule, "水分子")
        reference = Image.new("RGB", (300, 100), "white")
        ImageDraw.Draw(reference).text((25, 25), "水分子",
                                       font=draw._font(draw.CAPTION_SIZE), fill="black")
        expected = reference.crop(ink(reference)).convert("L")
        footer = result.crop((0, molecule.height, result.width, result.height))
        bounds = ink(footer)
        self.assertGreaterEqual(bounds[0], 8)
        self.assertLessEqual(bounds[2], result.width - 8)
        self.assertGreaterEqual(bounds[1], 8)
        self.assertLessEqual(bounds[3], footer.height - 8)
        self.assertEqual(footer.crop(bounds).convert("L").tobytes(), expected.tobytes())

    def test_long_caption_wraps_instead_of_making_tiny_molecule_unreadable(self):
        molecule = Image.new("RGBA", (50, 30), "white")
        result = draw._add_caption(molecule, "水分子的组成和结构" * 6)
        short = draw._add_caption(molecule, "水分子")
        self.assertLessEqual(result.width, 496)
        self.assertGreaterEqual(result.height - short.height, draw.CAPTION_SIZE)
        self.assertGreater(ink(result)[0], 0)
        self.assertLess(ink(result)[2], result.width)

    def test_grid_grows_rows_for_wrapped_labels_without_crossing_cell_boundaries(self):
        result = draw.compose_grid(
            ["O", "CC", "O"], ["水分子的组成和结构" * 5, "乙烷", "水"],
            cell=(240, 180), draw_molecule=lambda _: Image.new("RGBA", (50, 30), "white"),
        )
        self.assertEqual(result.width, 480)
        self.assertGreater(result.height, 360)
        left_first_row = result.crop((0, 0, 240, result.height - 180))
        bounds = ink(left_first_row)
        self.assertGreaterEqual(bounds[0], 16)
        self.assertLessEqual(bounds[2], 224)
        self.assertLessEqual(bounds[3], left_first_row.height - 8)
