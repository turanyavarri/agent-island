"""Pixel avatars: every face draws, and a bad saved look can't break a screen."""
import random
import unittest

import agents
import pixel_avatars as pa


class PixelAvatarTests(unittest.TestCase):
    def test_every_contestant_and_caesar_has_a_face(self):
        for role in agents.SHOW_NAMES:
            svg = pa.contestant_svg(role, agents.SHOW_NAMES[role])
            self.assertTrue(svg.startswith("<svg") and svg.endswith("</svg>"), role)
            self.assertIn(agents.SHOW_NAMES[role], svg)
        self.assertIn("Caesar", pa.caesar_svg())
        self.assertIsNone(pa.contestant_svg("Nobody"))

    def test_every_look_combination_draws(self):
        for color in pa.HAIR_COLORS:
            for hair in pa.HAIR_STYLES:
                for texture in pa.HAIR_TEXTURES:
                    for face in pa.FACES:
                        for extra in pa.EXTRAS:
                            for skin in range(1, len(pa.SKIN_TONES) + 1):
                                look = {"hair_color": color, "hair": hair, "texture": texture, "skin": skin,
                                        "face": face, "extra": extra}
                                self.assertIn("<rect", pa.player_svg(look))

    def test_bad_or_missing_looks_fall_back_to_the_default(self):
        for bad in (None, {}, {"hair": "Mohawk", "skin": 99, "face": None}, {"skin": "3"}):
            self.assertEqual(set(pa.clean_look(bad)), set(pa.DEFAULT_LOOK))
            self.assertIn("<svg", pa.player_svg(bad))
        self.assertEqual(pa.clean_look({"hair": "Bun"})["hair"], "Bun")

    def test_random_looks_are_valid(self):
        rng = random.Random(7)
        for _ in range(50):
            look = pa.random_look(rng)
            self.assertEqual(pa.clean_look(look), look)

    def test_faces_change_with_the_choices(self):
        plain = pa.player_svg(pa.DEFAULT_LOOK)
        self.assertNotEqual(plain, pa.player_svg({**pa.DEFAULT_LOOK, "face": "Silly"}))
        self.assertNotEqual(plain, pa.player_svg({**pa.DEFAULT_LOOK, "skin": 6}))
        self.assertNotEqual(plain, pa.player_svg({**pa.DEFAULT_LOOK, "hair": "Long"}))

    def test_texture_is_a_scale_separate_from_length(self):
        for length in pa.HAIR_STYLES:
            drawn = [pa.player_svg({**pa.DEFAULT_LOOK, "hair": length, "texture": t}) for t in pa.HAIR_TEXTURES]
            self.assertEqual(len(set(drawn)), len(pa.HAIR_TEXTURES), length)
        self.assertEqual(pa.clean_look({"texture": "Frizzy"})["texture"], "Straight")

    def test_hair_is_a_colour_then_a_shade(self):
        brightness = lambda hex_color: sum(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))
        for color in pa.HAIR_COLORS:
            for rainbow in (pa.RAINBOW if color == "Rainbow" else ["Purple"]):
                shades = [pa.hair_hex(color, shade, rainbow) for shade in range(1, len(pa.HAIR_SHADES) + 1)]
                self.assertEqual(len(set(shades)), len(pa.HAIR_SHADES), (color, rainbow))
                levels = [brightness(shade) for shade in shades]
                self.assertEqual(levels, sorted(levels, reverse=True), (color, rainbow))  # light to dark
        self.assertLess(brightness(pa.hair_hex("Black", 7)), 80)
        self.assertGreater(brightness(pa.hair_hex("White", 1)), 700)
        rainbow = {pa.player_svg({**pa.DEFAULT_LOOK, "hair_color": "Rainbow", "hair_rainbow": name})
                   for name in pa.RAINBOW}
        self.assertEqual(len(rainbow), len(pa.RAINBOW))
        self.assertEqual(pa.clean_look({"hair_shade": 9})["hair_shade"], pa.DEFAULT_LOOK["hair_shade"])
        self.assertEqual(pa.clean_look({"hair_rainbow": "Gold"})["hair_rainbow"], "Purple")

    def test_old_hair_colours_still_load(self):
        for old, (color, rainbow, shade) in pa.OLD_HAIR_COLORS.items():
            look = pa.clean_look({"hair_color": old})
            self.assertEqual((look["hair_color"], look["hair_shade"]), (color, shade), old)
            if rainbow:
                self.assertEqual(look["hair_rainbow"], rainbow)
        picked = pa.clean_look({"hair_color": "Red", "hair_shade": 1})
        self.assertEqual((picked["hair_color"], picked["hair_shade"]), ("Red", 1))  # new saves keep their shade

    def test_saves_from_before_texture_keep_their_curls(self):
        old = pa.clean_look({"hair": "Curly", "hair_color": "Black"})
        self.assertEqual((old["hair"], old["texture"]), ("Medium", "Curly"))
        self.assertEqual(pa.clean_look({"hair": "Curly", "texture": "Wavy"})["texture"], "Wavy")


if __name__ == "__main__":
    unittest.main()
