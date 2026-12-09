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

    def test_saves_from_before_texture_keep_their_curls(self):
        old = pa.clean_look({"hair": "Curly", "hair_color": "Black"})
        self.assertEqual((old["hair"], old["texture"]), ("Medium", "Curly"))
        self.assertEqual(pa.clean_look({"hair": "Curly", "texture": "Wavy"})["texture"], "Wavy")


if __name__ == "__main__":
    unittest.main()
