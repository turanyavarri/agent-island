"""pixel_avatars.py - little pixel-art faces for everyone on the island.

    contestant_svg("Villain")   -> SVG for Selena
    caesar_svg()                -> SVG for Caesar, the host
    player_svg(look)            -> SVG for the human, from the look picked at casting

A face is drawn on a 14 x 15 grid of letters, one colour per letter, and gets a
dark outline automatically. The background is left clear, so the coloured tile
behind each face still shows.
"""

import colorsys
import random

WIDTH, HEIGHT = 14, 15
INK = "#2A1A0C"

# ---------- what the player can pick at casting ----------

HAIR_COLORS = ["Black", "Brown", "Blonde", "Red", "White", "Rainbow"]  # step 1
RAINBOW = {"Red": 0, "Orange": 28, "Yellow": 50, "Green": 120, "Teal": 175, "Blue": 215, "Purple": 275,
           "Pink": 330}  # picked on a slider when the colour is Rainbow (hue in degrees)
HAIR_SHADES = ["Lightest", "Lighter", "Light", "Medium", "Dark", "Darker", "Darkest"]  # step 2, any colour
# (hue, saturation %, lightness % from lightest to darkest) for each natural colour; Rainbow uses its hue.
NATURAL = {
    "Black": (25, 15, [30, 26, 22, 18, 14, 11, 8]),  # charcoal to jet black
    "Brown": (24, 50, [55, 48, 41, 34, 27, 21, 15]),  # light brown to espresso
    "Blonde": (43, 65, [85, 78, 70, 62, 55, 48, 41]),  # platinum to dark blonde
    "Red": (14, 65, [62, 55, 48, 42, 36, 30, 24]),  # strawberry to auburn
    "White": (40, 8, [97, 91, 85, 79, 73, 67, 61]),  # white to silver
}
RAINBOW_SATURATION, RAINBOW_LIGHTNESS = 60, [85, 74, 62, 50, 40, 30, 20]
# Saves from before the shade bar: old colour -> (colour, rainbow colour, shade)
OLD_HAIR_COLORS = {"Black": ("Black", None, 6), "Brown": ("Brown", None, 5), "Blonde": ("Blonde", None, 5),
                   "Red": ("Red", None, 4), "Pink": ("Rainbow", "Pink", 3), "Blue": ("Rainbow", "Blue", 4),
                   "Silver": ("White", None, 6)}


def hair_hex(color, shade, rainbow="Purple"):
    """#RRGGBB for a hair colour at a shade (1 lightest .. 7 darkest)."""
    if color == "Rainbow":
        hue, saturation, lightness = RAINBOW.get(rainbow, RAINBOW["Purple"]), RAINBOW_SATURATION, RAINBOW_LIGHTNESS
    else:
        hue, saturation, lightness = NATURAL[color]
    red, green, blue = colorsys.hls_to_rgb(hue / 360, lightness[shade - 1] / 100, saturation / 100)
    return "#%02X%02X%02X" % (round(red * 255), round(green * 255), round(blue * 255))
HAIR_STYLES = ["Short", "Medium", "Long", "Bun"]  # length
HAIR_TEXTURES = ["Straight", "Wavy", "Curly"]  # a scale, picked separately from length
SKIN_TONES = ["#F6D7B8", "#F2C9A0", "#E0A878", "#C68B5E", "#8D5A3B", "#5E3A24"]
FACES = ["Smiling", "Silly", "Cool", "Surprised"]
EXTRAS = ["None", "Glasses", "Flower", "Headband"]
PLAYER_SHIRT = "#447BAA"

DEFAULT_LOOK = {"hair_color": "Brown", "hair_rainbow": "Purple", "hair_shade": 5, "hair": "Medium",
                "texture": "Straight", "skin": 3, "face": "Smiling", "extra": "None"}


def clean_look(look):
    """Any missing or unknown choice falls back to the default, so a bad save can't break a screen."""
    look = dict(look or {})
    tidy = dict(DEFAULT_LOOK)
    shade = look.get("hair_shade")
    has_shade = isinstance(shade, int) and 1 <= shade <= len(HAIR_SHADES)
    if not has_shade and look.get("hair_color") in OLD_HAIR_COLORS:  # a save from before the shade bar
        color, rainbow, old_shade = OLD_HAIR_COLORS[look["hair_color"]]
        tidy["hair_color"], tidy["hair_shade"] = color, old_shade
        if rainbow:
            tidy["hair_rainbow"] = rainbow
    elif look.get("hair_color") in HAIR_COLORS:
        tidy["hair_color"] = look["hair_color"]
    if has_shade:
        tidy["hair_shade"] = shade
    if look.get("hair_rainbow") in RAINBOW:
        tidy["hair_rainbow"] = look["hair_rainbow"]
    if look.get("hair") == "Curly":  # saves from before texture was its own choice
        tidy["hair"], tidy["texture"] = "Medium", "Curly"
    if look.get("hair") in HAIR_STYLES:
        tidy["hair"] = look["hair"]
    if look.get("texture") in HAIR_TEXTURES:
        tidy["texture"] = look["texture"]
    if isinstance(look.get("skin"), int) and 1 <= look["skin"] <= len(SKIN_TONES):
        tidy["skin"] = look["skin"]
    if look.get("face") in FACES:
        tidy["face"] = look["face"]
    if look.get("extra") in EXTRAS:
        tidy["extra"] = look["extra"]
    return tidy


def random_look(rng=random):
    return {
        "hair_color": rng.choice(HAIR_COLORS),
        "hair_rainbow": rng.choice(list(RAINBOW)),
        "hair_shade": rng.randint(1, len(HAIR_SHADES)),
        "hair": rng.choice(HAIR_STYLES),
        "texture": rng.choice(HAIR_TEXTURES),
        "skin": rng.randint(1, len(SKIN_TONES)),
        "face": rng.choice(FACES),
        "extra": rng.choice(EXTRAS),
    }


# ---------- drawing helpers ----------

def _span(row, first, last):
    return [(row, col) for col in range(first, last + 1)]


def _put(grid, letter, cells):
    for cell in cells:
        grid[cell] = letter


def _base():
    """Head, neck and shirt."""
    grid = {}
    rows = {3: (3, 10), 4: (2, 11), 5: (2, 11), 6: (2, 11), 7: (2, 11), 8: (2, 11), 9: (2, 11),
            10: (3, 10), 11: (4, 9), 12: (6, 7)}
    for row, (first, last) in rows.items():
        _put(grid, "S", _span(row, first, last))
    for row in (13, 14):
        _put(grid, "C", _span(row, 2, 11))
    return grid


def _short_hair(grid, letter="H"):
    _put(grid, letter, _span(1, 4, 9) + _span(2, 3, 10) + _span(3, 2, 11) + [(4, 2), (4, 11)])


def _eyes(grid):
    _put(grid, "E", [(6, 5), (7, 5), (6, 8), (7, 8)])


def _smile(grid):
    _put(grid, "E", [(8, 4), (8, 9)] + _span(9, 5, 8))


def _glasses(grid):
    _put(grid, "G", _span(5, 3, 6) + _span(5, 7, 10) + _span(7, 3, 6) + _span(7, 7, 10)
         + [(6, 3), (6, 6), (6, 7), (6, 10)])
    _put(grid, "L", [(6, 4), (6, 9)])
    _put(grid, "E", [(6, 5), (6, 8)])


def to_svg(grid, colors, label):
    """Turn a letter grid into an SVG, with a dark outline round the shape."""
    colors = {"E": INK, "G": INK, "P": "#E9A08A", "W": "#FBF4E1", "L": "#FBF4E1", **colors}
    filled = set(grid)
    outline = []
    for row in range(-1, HEIGHT + 1):
        for col in range(-1, WIDTH + 1):
            if (row, col) in filled:
                continue
            if any((row + dr, col + dc) in filled for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                outline.append((row, col))
    rects = [f'<rect x="{col + 1}" y="{row + 1}" width="1" height="1" fill="{colors[letter]}"/>'
             for (row, col), letter in sorted(grid.items())]
    rects += [f'<rect x="{col + 1}" y="{row + 1}" width="1" height="1" fill="{INK}"/>' for row, col in outline]
    width, height = WIDTH + 2, HEIGHT + 2
    return (f'<svg class="ai-face" role="img" aria-label="{label}" viewBox="0 0 {width} {height}" '
            f'xmlns="http://www.w3.org/2000/svg" shape-rendering="crispEdges">{"".join(rects)}</svg>')


# ---------- the seven contestants and Caesar ----------

def _abel():
    g = _base(); _short_hair(g); _put(g, "H", [(0, 5), (0, 8), (1, 3), (1, 10)])
    _put(g, "E", [(7, 4), (7, 5), (6, 8), (7, 8)]); _smile(g); _put(g, "P", [(8, 3), (8, 10)])
    return g, {"S": "#F2C9A0", "H": "#6B3B1E", "C": "#F7DCCF"}


def _selena():
    g = _base()
    _put(g, "H", _span(1, 4, 9) + _span(2, 3, 10) + _span(3, 2, 11)
         + [(r, c) for r in range(4, 13) for c in (1, 2, 11, 12)])
    _put(g, "E", [(5, 4), (4, 4), (5, 9), (6, 5), (7, 5), (6, 8), (7, 8)])
    _put(g, "R", _span(9, 5, 8) + [(8, 8)])
    return g, {"S": "#E0A878", "H": "#2A1A0C", "C": "#25463F", "R": "#A5512C"}


def _dylan():
    g = _base(); _short_hair(g); _put(g, "H", _span(0, 4, 9)); _eyes(g); _smile(g)
    _put(g, "R", [(13, 8), (13, 10), (14, 9)])
    return g, {"S": "#F6D7B8", "H": "#C9922E", "C": "#DCEBD6", "R": "#A5512C"}


def _hailey():
    g = _base(); _short_hair(g, "K")
    _put(g, "K", [(0, 2), (0, 5), (0, 8), (0, 11), (1, 1), (1, 2), (1, 11), (1, 12)])
    _eyes(g); _put(g, "E", _span(9, 5, 8)); _put(g, "R", [(10, 6), (10, 7)]); _put(g, "Y", [(2, 0), (3, 13)])
    return g, {"S": "#C68B5E", "K": "#E06B8B", "C": "#F1C26A", "R": "#A5512C", "Y": "#F1C26A"}


def _justin():
    g = _base(); _short_hair(g); _put(g, "H", [(0, 4), (0, 7), (0, 9), (1, 2), (1, 11)])
    _put(g, "W", [(6, 4), (6, 5), (7, 4), (6, 8), (6, 9), (7, 9)]); _put(g, "E", [(7, 5), (7, 8)])
    _put(g, "E", [(9, 5), (10, 6), (9, 7), (10, 8)]); _put(g, "B", [(4, 12), (5, 12), (5, 13)])
    return g, {"S": "#F2C9A0", "H": "#3A2A1A", "C": "#F6CFA6", "B": "#9FD3E0"}


def _zayn():
    g = _base(); _short_hair(g); _put(g, "H", _span(0, 5, 9) + [(1, 10), (4, 3)])
    _glasses(g); _put(g, "E", _span(9, 5, 8))
    return g, {"S": "#8D5A3B", "H": "#1E1410", "C": "#DCEBD6"}


def _taylor():
    g = _base()
    _put(g, "H", _span(0, 5, 8) + _span(1, 5, 8) + _span(2, 3, 10) + _span(3, 2, 11)
         + [(4, 2), (4, 11), (5, 2), (5, 11)])
    _put(g, "E", [(5, 4), (5, 5), (5, 8), (5, 9), (6, 5), (6, 8), (7, 5), (7, 8)])
    _put(g, "E", _span(9, 6, 8) + [(8, 9)])
    return g, {"S": "#E0A878", "H": "#4A2A16", "C": "#F7DCCF"}


CONTESTANTS = {
    "Charmer": _abel, "Villain": _selena, "Loyalist": _dylan, "Chaos Agent": _hailey,
    "Paranoid": _justin, "Observer": _zayn, "Strategist": _taylor,
}


# Faces belong to names, not personalities: Selena looks like Selena whoever she is this game.
BY_NAME = {"Abel": _abel, "Selena": _selena, "Dylan": _dylan, "Hailey": _hailey,
           "Justin": _justin, "Zayn": _zayn, "Taylor": _taylor}


def contestant_svg(role, name=None):
    """The face for one AI contestant: by show name, else by role key. None if there's no drawing."""
    draw = BY_NAME.get(name) or CONTESTANTS.get(role)
    if draw is None:
        return None
    grid, colors = draw()
    return to_svg(grid, colors, f"{name or role}'s avatar")


def caesar_svg():
    """The host: tall silver pompadour, teal tux, gold bow tie, headset mic and a little sparkle."""
    g = _base()
    _put(g, "H", _span(0, 6, 10) + _span(1, 4, 11) + _span(2, 3, 11) + _span(3, 2, 11) + [(4, 2), (4, 11), (1, 12)])
    _eyes(g); _put(g, "E", [(5, 4), (5, 5), (5, 8), (5, 9)])
    _smile(g); _put(g, "W", [(9, 6), (9, 7)])
    _put(g, "Y", [(12, 5), (12, 6), (12, 7), (12, 8)]); _put(g, "K", [(13, 6), (13, 7), (14, 6), (14, 7)])
    _put(g, "M", [(6, 12), (7, 12), (8, 12), (9, 11), (9, 10)])
    _put(g, "Y", [(0, 1), (5, 13), (11, 0)])
    return to_svg(g, {"S": "#E0A878", "H": "#C9C3B6", "C": "#25463F", "Y": "#F1C26A",
                      "K": "#FBF4E1", "M": INK}, "Caesar, the host")


# ---------- the human's own avatar ----------

SIDE_ROWS = {"Short": range(4, 5), "Medium": range(4, 10), "Long": range(4, 14), "Bun": range(4, 6)}


def _player_hair(g, length, texture):
    """Length sets how far the hair falls; texture (Straight, Wavy, Curly) sets how it falls."""
    rows = SIDE_ROWS[length]
    if length == "Bun":
        _put(g, "H", _span(0, 5, 8) + _span(1, 5, 8) + _span(2, 3, 10) + _span(3, 2, 11)
             + [(4, 2), (4, 11), (5, 2), (5, 11)])
        if texture == "Curly":
            _put(g, "H", [(0, 4), (0, 9), (1, 4), (1, 9)])
        elif texture == "Wavy":
            _put(g, "H", [(1, 4), (1, 9)])
        return
    if texture == "Straight":
        _short_hair(g)
        if length != "Short":
            _put(g, "H", [(r, c) for r in rows for c in (1, 2, 11, 12)])
        return
    # wavy and curly hair is fuller on top and frames the face from the outer edge
    _put(g, "H", _span(1, 3, 10) + _span(2, 2, 11) + _span(3, 1, 12) + [(4, 2), (4, 11)])
    if length != "Short":
        _put(g, "H", [(r, c) for r in rows for c in (1, 12)])
    if texture == "Wavy":
        _put(g, "H", [(0, 5), (0, 8)] + [(r, c) for r in rows if r % 3 == 2 for c in (0, 13)])
    else:  # Curly: a bumpy crown and curls all down the sides
        _put(g, "H", [(0, 3), (0, 5), (0, 8), (0, 10), (1, 2), (1, 11), (2, 1), (2, 12)]
             + [(r, c) for r in rows if r % 3 != 1 for c in (0, 13)])
        if length == "Short":
            _put(g, "H", [(5, 1), (5, 12)])


def player_svg(look=None, label="Your avatar"):
    look = clean_look(look)
    g = _base()
    _player_hair(g, look["hair"], look["texture"])

    face = look["face"]
    if face == "Smiling":
        _eyes(g); _smile(g); _put(g, "P", [(8, 3), (8, 10)])
    elif face == "Silly":
        _put(g, "E", [(7, 4), (7, 5), (6, 8), (7, 8)] + _span(9, 5, 8)); _put(g, "R", [(10, 6), (10, 7)])
    elif face == "Cool":
        _put(g, "E", _span(6, 3, 6) + _span(6, 7, 10) + _span(7, 4, 5) + _span(7, 8, 9) + _span(9, 6, 8) + [(8, 9)])
    else:  # Surprised
        _put(g, "W", [(6, 4), (6, 5), (7, 4), (6, 8), (6, 9), (7, 9)]); _put(g, "E", [(7, 5), (7, 8)])
        _put(g, "E", [(9, 6), (9, 7), (10, 6), (10, 7)])

    extra = look["extra"]
    if extra == "Glasses":
        _glasses(g)
    elif extra == "Flower":
        _put(g, "F", [(1, 11), (2, 12), (3, 11), (2, 10)]); _put(g, "Y", [(2, 11)])
    elif extra == "Headband":
        _put(g, "Y", _span(3, 2, 11))

    colors = {"S": SKIN_TONES[look["skin"] - 1], "H": hair_hex(look["hair_color"], look["hair_shade"], look["hair_rainbow"]), "C": PLAYER_SHIRT,
              "R": "#A5512C", "F": "#E06B8B", "Y": "#F1C26A"}
    return to_svg(g, colors, label)
