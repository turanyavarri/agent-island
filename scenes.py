"""The show's scenery: small pixel-art backdrops drawn as SVG, and one scene component that stands
the game's existing avatars in front of them.

Presentation only. Nothing here reads or changes the game: app.py passes in the avatar tiles and
the one line (if any) to show in a speech bubble, always a line the player has already heard.

Backdrops are 160 x 64 "pixels" (an SVG viewBox), drawn with plain rectangles so they stay crisp
and tiny. They're scaled to fill the scene and cropped evenly top and bottom (or left and right),
so the middle of each picture, where the important things are drawn, is always in view.
"""

from html import escape

W, H = 160, 64


def _r(x, y, w, h, color, extra=""):
    return f"<rect x='{x}' y='{y}' width='{w}' height='{h}' fill='{color}'{extra}/>"


def _bands(colors, top=0, bottom=40):
    """A pixel sky: horizontal bands from top to bottom."""
    step = (bottom - top) / len(colors)
    return "".join(_r(0, round(top + i * step, 2), W, round(step + .5, 2), c) for i, c in enumerate(colors))


def _palm(x, base, lean=1, trunk="#5a3a1c", leaf="#2f6b3c", height=22):
    out = "".join(_r(round(x + lean * (i // 5), 1), base - i * 2, 2, 2, trunk) for i in range(height // 2))
    tx, ty = x + lean * (height // 10), base - height
    for dx, rise in ((-1, -0.6), (-1, 0.1), (1, -0.6), (1, 0.1), (0.4, -1.1), (-0.4, -1.1)):
        out += "".join(_r(round(tx + dx * k * 1.6, 1), round(ty + rise * k + 0.18 * k * k, 1), 2, 2, leaf) for k in range(1, 7))
    return out


def _bush(x, y, color="#3f7d45", dark="#2f6136"):
    return _r(x, y + 2, 10, 4, dark) + _r(x + 1, y, 8, 4, color) + _r(x + 3, y - 2, 4, 3, color)


def _torch(x, base):
    return _r(x, base - 14, 2, 14, "#5a3a1c") + _r(x - 1, base - 17, 4, 3, "#f1a33a") + _r(x, base - 19, 2, 2, "#ffe08a")


def _fire(x, base, big=False):
    s = 2 if big else 1
    return (_r(x - 6 * s, base - 2, 12 * s, 2, "#6b4a2b") + _r(x - 5 * s, base - 3, 10 * s, 1, "#8a8a8a")
            + _r(x - 3 * s, base - 7 * s, 6 * s, 5 * s, "#e8572a") + _r(x - 2 * s, base - 10 * s, 4 * s, 4 * s, "#f1a33a")
            + _r(x - 1 * s, base - 12 * s, 2 * s, 3 * s, "#ffe08a"))


def _bonfire(x, base):
    """A big gathering bonfire: a warm glow on the ground, a ring of stones, crossed logs, tall layered
    flames and a few sparks."""
    glow = ("<ellipse cx='%d' cy='%d' rx='46' ry='9' fill='#ffb347' opacity='.28'/>"
            "<ellipse cx='%d' cy='%d' rx='28' ry='6' fill='#ffd36b' opacity='.30'/>") % (x, base - 1, x, base - 1)
    stones = "".join(_r(x + dx, base - 3 + (1 if i % 2 else 0), 4, 3, c) for i, (dx, c) in enumerate(
        [(-17, "#8a8a8a"), (-13, "#a0a0a0"), (-9, "#7a7a7a"), (-5, "#9a9a9a"), (-1, "#8a8a8a"),
         (3, "#a0a0a0"), (7, "#7a7a7a"), (11, "#9a9a9a"), (15, "#8a8a8a")]))
    logs = (_r(x - 12, base - 6, 24, 3, "#6b4a2b") + _r(x - 9, base - 8, 18, 2, "#7a5533")
            + _r(x - 2, base - 10, 4, 6, "#5a3a1c"))
    flames = (_r(x - 10, base - 14, 20, 7, "#d9431f") + _r(x - 8, base - 19, 16, 6, "#e8572a")
              + _r(x - 6, base - 24, 12, 6, "#f1a33a") + _r(x - 4, base - 28, 8, 5, "#ffd36b")
              + _r(x - 2, base - 31, 4, 4, "#fff2b0") + _r(x - 11, base - 18, 3, 5, "#e8572a")
              + _r(x + 8, base - 20, 3, 6, "#f1a33a"))
    sparks = "".join(_r(x + dx, base - dy, 1, 1, "#ffe08a") for dx, dy in ((-7, 35), (5, 37), (9, 33), (-3, 40), (1, 43)))
    return glow + stones + logs + flames + sparks


def _log_bench(x, y, w=26):
    return _r(x, y, w, 4, "#7a4f2a") + _r(x, y, w, 1, "#9a6a3a") + _r(x + 1, y + 4, 3, 2, "#5a3a1c") + _r(x + w - 4, y + 4, 3, 2, "#5a3a1c")


def _lights(y, colors=("#ffd36b", "#f08aa8", "#8fd3c9")):
    wire = "".join(_r(x, y + (1 if (x // 8) % 2 else 0), 4, 1, "#3b2a1a") for x in range(0, W, 4))
    bulbs = "".join(_r(x, y + 2 + (1 if (x // 8) % 2 else 0), 2, 2, colors[(x // 10) % len(colors)]) for x in range(4, W, 10))
    return wire + bulbs


def _planks(top, color="#8a5a33", line="#6e4626"):
    return _r(0, top, W, H - top, color) + "".join(_r(0, y, W, 1, line) for y in range(top + 4, H, 5))


def _stars(n=26):
    return "".join(_r((i * 37) % W, (i * 13) % 26, 1, 1, "#fff6d8") for i in range(n))


def _curtains(color="#9c2f3a", fold="#7a2230", width=22):
    out = ""
    for left in (0, W - width):
        out += _r(left, 0, width, 50, color) + "".join(_r(left + i, 0, 1, 50, fold) for i in range(2, width, 5))
    return out + _r(0, 0, W, 4, fold)


def _sign(text, x=80, y=17, size=9, color="#ffd36b"):
    return (f"<text x='{x}' y='{y}' text-anchor='middle' font-family=\"Silkscreen, 'Pixelify Sans', monospace\" "
            f"font-size='{size}' font-weight='700' fill='{color}' stroke='#3b1d10' stroke-width='.6' paint-order='stroke'>"
            f"{escape(text)}</text>")


# ---------- the backdrops ----------

def stage():
    """Caesar's stage: dusk sky, palms, curtains, spotlights, the show's sign."""
    sky = _bands(["#3b2a5e", "#5b3570", "#8a3f6f", "#c2566a", "#e88a5a"], 0, 44)
    spot = ("<polygon points='44,0 36,0 20,52 52,52' fill='#fff2b0' opacity='.18'/>"
            "<polygon points='116,0 124,0 140,52 108,52' fill='#fff2b0' opacity='.18'/>")
    return (sky + _palm(30, 46, 1) + _palm(128, 46, -1) + _curtains() + spot + _sign("AGENT ISLAND", 80, 27, 10)
            + _torch(30, 50) + _torch(128, 50) + _planks(48, "#9a6a3a", "#7a4f2a") + _r(0, 48, W, 1, "#c99a5c"))


def backstage():
    """Dressing room: a mirror ringed with bulbs, a counter, a rail of outfits."""
    wall = _r(0, 0, W, 50, "#7a4c6b") + "".join(_r(x, 0, 1, 50, "#6b405d") for x in range(0, W, 12))
    mirror = _r(18, 8, 34, 26, "#d9c39b") + _r(21, 11, 28, 20, "#9ec7d1") + _r(24, 13, 6, 12, "#c3e2e8")
    bulbs = "".join(_r(x, 6, 2, 2, "#ffe08a") for x in range(18, 54, 5)) + "".join(_r(16, y, 2, 2, "#ffe08a") for y in range(9, 34, 5)) \
        + "".join(_r(52, y, 2, 2, "#ffe08a") for y in range(9, 34, 5))
    counter = _r(10, 36, 50, 4, "#c48b52") + _r(12, 40, 3, 10, "#8a5a33") + _r(55, 40, 3, 10, "#8a5a33")
    rail = _r(110, 8, 40, 2, "#3b2a1a") + "".join(_r(112 + i * 7, 10, 5, 18, c) for i, c in
                                                  enumerate(["#e8572a", "#3d7f78", "#f1c26a", "#b05a9a", "#6a8fd0"]))
    board = _r(70, 10, 30, 20, "#c9a06a") + _r(72, 12, 26, 16, "#f3e3c3") + "".join(_r(74 + i * 6, 14, 4, 5, "#8a5a33") for i in range(4))
    return wall + mirror + bulbs + counter + rail + board + _bush(138, 44) + _planks(50, "#5e3b2a", "#4a2e20")


def lounge():
    """The Lounge: a sunset deck with a big sofa and two lamps."""
    sky = _bands(["#f2b46a", "#ef9a63", "#e07a62", "#b95e6e"], 0, 36)
    sofa = (_r(40, 30, 80, 8, "#c96a8a") + _r(36, 34, 88, 8, "#e48aa8") + _r(36, 30, 6, 14, "#a84f6e")
            + _r(118, 30, 6, 14, "#a84f6e") + _r(48, 31, 12, 6, "#f3d07a") + _r(100, 31, 12, 6, "#8fd3c9"))
    lamps = _r(22, 18, 6, 5, "#ffe08a") + _r(24, 23, 2, 20, "#3b2a1a") + _r(132, 18, 6, 5, "#ffe08a") + _r(134, 23, 2, 20, "#3b2a1a")
    return sky + _palm(10, 40, 1) + _palm(150, 40, -1) + _lights(12) + _planks(42, "#9a6a3a", "#7a4f2a") + sofa + lamps


def confessional():
    """The confessional: a purple curtain, an armchair, the camera's REC light."""
    curtain = _r(0, 0, W, 64, "#5b3a7a") + "".join(_r(x, 0, 2, 64, "#4a2d66") for x in range(3, W, 7))
    chair = _r(56, 24, 48, 22, "#d98aa0") + _r(50, 32, 10, 18, "#c06f88") + _r(100, 32, 10, 18, "#c06f88") + _r(54, 46, 52, 4, "#a8586f")
    # the REC light sits above the chair, inside every crop of the picture (at the far left it was cut to "EC")
    rec = _r(68, 11, 4, 4, "#e23b3b") + _sign("REC", 84, 15, 6, "#f3e3c3")
    frame = "".join(_r(x, y, w, h, "#f3e3c3") for x, y, w, h in (
        (12, 13, 10, 1), (12, 13, 1, 8), (W - 22, 13, 10, 1), (W - 13, 13, 1, 8),
        (12, 50, 10, 1), (12, 43, 1, 8), (W - 22, 50, 10, 1), (W - 13, 43, 1, 8)))
    return curtain + chair + _r(0, 52, W, 12, "#3b2346") + rec + frame


def ceremony():
    """The Fire Pit at night, for the vote: stars, torches, a big fire, benches."""
    sky = _bands(["#14203a", "#1c2c4a", "#26385a", "#2f4466"], 0, 40) + _stars()
    benches = _r(10, 46, 40, 3, "#6b4a2b") + _r(110, 46, 40, 3, "#6b4a2b")
    return (sky + _palm(8, 42, 1, "#2a1a0c", "#1f3b2a") + _palm(152, 42, -1, "#2a1a0c", "#1f3b2a")
            + _r(0, 40, W, 24, "#4a3524") + _r(0, 40, W, 1, "#6b4a2b") + benches
            + _torch(30, 46) + _torch(128, 46) + _log_bench(16, 50) + _log_bench(118, 50) + _bonfire(80, 54))


def jury_deck():
    """The jury deck at sunset: a rail, benches, the sea."""
    sky = _bands(["#3b2a5e", "#8a3f6f", "#e07a62", "#f2b46a"], 0, 34)
    sea = _r(0, 34, W, 8, "#3d7f78") + _r(0, 37, W, 1, "#5aa39a")
    rail = _r(0, 42, W, 2, "#5a3a1c") + "".join(_r(x, 42, 2, 8, "#5a3a1c") for x in range(4, W, 14))
    return sky + _r(68, 26, 24, 8, "#ffd36b") + sea + _palm(12, 42, 1) + _palm(148, 42, -1) + _planks(50) + rail


def studio():
    """Behind the scenes: the production room, a wall of monitors."""
    wall = _r(0, 0, W, 64, "#1f2a2e")
    screens = "".join(_r(8 + col * 26, 6 + row * 16, 22, 12, "#0e1416") + _r(10 + col * 26, 8 + row * 16, 18, 8, c)
                      for row in range(2) for col, c in enumerate(["#2f6b64", "#3d7f78", "#7e3a1d", "#2f6b64", "#3d7f78", "#5b3570"]))
    desk = _r(0, 44, W, 20, "#3b2a1a") + _r(0, 44, W, 2, "#5a3a1c") + "".join(_r(20 + i * 30, 40, 10, 4, "#6b6b6b") for i in range(5))
    return wall + screens + desk


# ---------- the island's rooms ----------

def fire_pit():
    """The Fire Pit: golden hour, string lights between the palms, and a big bonfire with log benches
    around it: the island's gathering place."""
    sky = _bands(["#f2b46a", "#f6c98a", "#f8dcae", "#bfe0e8"], 0, 30)
    ground = _r(0, 30, W, 34, "#e4c48a") + _r(0, 30, W, 1, "#cfa96b") + "".join(
        _r((i * 29) % W, 36 + (i * 11) % 26, 2, 1, "#d2ad6e") for i in range(26))
    benches = _log_bench(18, 49) + _log_bench(116, 49) + _log_bench(40, 55, 22) + _log_bench(98, 55, 22)
    return (sky + _palm(8, 36, 1) + _palm(152, 36, -1) + _bush(22, 28) + _bush(128, 28) + _lights(10)
            + ground + _torch(30, 46) + _torch(130, 46) + benches + _bonfire(80, 54))


def beach():
    sky = _bands(["#7fc4e6", "#9fd3ec", "#c2e4ef"], 0, 26)
    sea = _r(0, 26, W, 10, "#3d8fa8") + _r(0, 29, W, 1, "#6fb6c8") + _r(0, 33, W, 1, "#6fb6c8") + _r(0, 36, W, 2, "#f3e7c8")
    umbrella = (_r(24, 14, 26, 3, "#e8572a") + _r(28, 12, 18, 2, "#f6f0e0") + _r(30, 11, 14, 1, "#e8572a")
                + _r(36, 17, 2, 22, "#6b4a2b"))
    towel = _r(108, 44, 22, 5, "#f1c26a") + _r(108, 46, 22, 1, "#e8572a")
    return sky + _r(68, 20, 12, 6, "#ffe08a") + sea + _r(0, 38, W, 26, "#efd9a6") + umbrella + towel \
        + _palm(144, 40, -1) + _palm(6, 40, 1) + _bush(150, 50)


def hot_tub():
    sky = _bands(["#2c3d5e", "#3b4a72", "#5b4a7a"], 0, 30) + _stars(12)
    deck = _planks(34, "#9a6a3a", "#7a4f2a")
    tub = (_r(46, 36, 68, 14, "#6e4626") + _r(50, 38, 60, 8, "#5fc0c8") + _r(50, 38, 60, 1, "#a6e3e6")
           + "".join(_r(56 + i * 9, 40 + (i % 2), 2, 2, "#e6fbff") for i in range(6)))
    plants = _bush(10, 30) + _bush(140, 30) + _bush(26, 32, "#4a8a4f")
    return sky + _palm(6, 36, 1, leaf="#2a5a35") + _palm(154, 36, -1, leaf="#2a5a35") + _lights(14) + deck + tub + plants


def hammocks():
    sky = _bands(["#9fd3ec", "#bfe2ee"], 0, 22)
    ground = _r(0, 30, W, 34, "#7fb36a") + "".join(_r((i * 23) % W, 32 + (i * 7) % 28, 2, 1, "#5e9150") for i in range(30))
    hammock = ("<path d='M40 26 Q80 46 120 26' stroke='#e8c27a' stroke-width='3' fill='none'/>"
               "<path d='M40 26 Q80 42 120 26' stroke='#c99a5c' stroke-width='1' fill='none'/>")
    return (sky + _r(0, 18, W, 14, "#4a8a4f") + ground + _palm(36, 50, -1, height=28) + _palm(122, 50, 1, height=28)
            + hammock + _bush(4, 44) + _bush(146, 46) + _bush(70, 52, "#4a8a4f"))


def kitchen():
    """The outdoor kitchen, kept for recordings made before it became the Hot Tub."""
    sky = _bands(["#9fd3ec", "#c2e4ef"], 0, 26)
    hut = _r(20, 10, 120, 6, "#c48b52") + _r(24, 16, 2, 22, "#6b4a2b") + _r(134, 16, 2, 22, "#6b4a2b")
    counter = _r(30, 34, 100, 6, "#d9c39b") + _r(30, 40, 100, 8, "#a8774a") + _r(50, 30, 8, 4, "#6b6b6b") + _r(96, 29, 10, 5, "#8a8a8a")
    return sky + _palm(8, 40, 1) + _palm(152, 40, -1) + _r(0, 38, W, 26, "#e4c48a") + hut + counter


BACKDROPS = {"stage": stage, "backstage": backstage, "lounge": lounge, "confessional": confessional,
             "ceremony": ceremony, "jury": jury_deck, "studio": studio,
             "Fire Pit": fire_pit, "Beach": beach, "Hot Tub": hot_tub, "Hammocks": hammocks, "Kitchen": kitchen}


def backdrop_svg(kind):
    draw = BACKDROPS.get(kind, stage)
    return (f"<svg class='ai-scene-bg' viewBox='0 0 {W} {H}' preserveAspectRatio='xMidYMid slice' aria-hidden='true' "
            f"xmlns='http://www.w3.org/2000/svg' shape-rendering='crispEdges'>{draw()}</svg>")


AROUND_FIRE = ("Fire Pit", "ceremony")


PARTNER_TAG = "Your partner"


def mark_partner(tile):
    """Your partner's face, with a small dark-teal star badge on its corner (the styles live in the app's CSS)."""
    return f"<div class='ai-partner-mark'>{tile}<span class='ai-star' aria-hidden='true'>★</span></div>"


def scene_html(kind, cast=(), say=None, label="", height=170, sign="", spread=False):
    """A scene: the backdrop, the cast standing on it, and at most one speech bubble.
    cast: (tile_html, name, tag, speaking) per person, left to right. tag: a small line under the
    name ("Your partner", "Winner"). say: (speaker_name, words, side) with side "left" or "right",
    always a line the player has already heard. spread: Caesar on the left and the rest on the
    right (an interview, a ceremony), instead of everyone together in the middle."""
    people = []
    for tile, name, tag, speaking in cast:
        if tag == PARTNER_TAG:
            tile = mark_partner(tile)
        people.append(f"<div class='ai-scene-person{' speaking' if speaking else ''}'>{tile}"
                      f"<div class='ai-scene-name'>{escape(name)}</div>"
                      + (f"<div class='ai-scene-tag'>{escape(tag)}</div>" if tag else "") + "</div>")
    crowd = " crowd" if len(people) > 5 else ""
    if kind in AROUND_FIRE and len(people) > 1:  # everyone gathers on both sides of the fire
        half = (len(people) + 1) // 2
        row = (f"<div class='ai-scene-cast around{crowd}'><div class='ai-scene-group'>{''.join(people[:half])}</div>"
               f"<div class='ai-scene-group'>{''.join(people[half:])}</div></div>")
    elif spread and len(people) > 1:
        row = f"<div class='ai-scene-cast spread{crowd}'><div>{people[0]}</div><div class='ai-scene-group'>{''.join(people[1:])}</div></div>"
    else:  # (an empty scene still gets its row, so the layout never changes shape)
        row = f"<div class='ai-scene-cast{crowd}'>{''.join(people)}</div>"
    bubble = ""
    if say:
        speaker, words, side = say
        bubble = (f"<div class='ai-scene-say {side}'><div class='ai-bub-name'>{escape(speaker)}</div>"
                  f"<div class='ai-bub-text'>{escape(words)}</div></div>")
    tag = f"<div class='ai-scene-label'>{escape(label)}</div>" if label else ""
    big = f"<div class='ai-scene-sign'>{escape(sign)}</div>" if sign else ""
    return (f"<div class='ai-scene ai-scene-{escape(kind.replace(' ', '-').lower())}' style='height:{int(height)}px'>"
            f"{backdrop_svg(kind)}{tag}{big}{bubble}{row}</div>")


SCENE_CSS = """
.ai-scene { position: relative; overflow: hidden; border: 3px solid var(--line); box-shadow: 4px 4px 0 var(--teal-deep);
  margin: 0 0 10px; background: #1f4a43; }
.ai-scene-bg { position: absolute; inset: 0; width: 100%; height: 100%; image-rendering: pixelated; }
.ai-scene-cast { position: absolute; left: 0; right: 0; bottom: 4px; display: flex; justify-content: center; align-items: flex-end;
  gap: 14px; padding: 0 12px; }
.ai-scene-cast.spread { justify-content: space-between; padding: 0 9%; }
.ai-scene-group { display: flex; gap: 12px; align-items: flex-end; }
.ai-scene-person { position: relative; display: flex; flex-direction: column; align-items: center; transition: transform .2s; }
.ai-scene-person .ai-bub-tile { width: 46px; height: 46px; flex-basis: 46px; box-shadow: 3px 3px 0 rgba(20,42,37,.55); }
/* whoever is talking glows (no solid outline: the only solid gold box in a scene is yours) */
.ai-scene-person.speaking .ai-bub-tile { box-shadow: 0 0 6px 3px #ffe08a, 0 0 18px 6px rgba(255,224,138,.7); }
.ai-scene-person.speaking { transform: translateY(-3px); }
.ai-scene-name { margin-top: 3px; font-family: 'Pixelify Sans', sans-serif; font-size: .74rem; color: var(--ink);
  background: var(--cream); border: 2px solid var(--line); padding: 0 6px; line-height: 1.3; white-space: nowrap; }
.ai-scene-tag { font-size: .6rem; font-family: 'Pixelify Sans', sans-serif; color: var(--ink); background: var(--gold);
  border: 1.5px solid var(--line); padding: 0 4px; white-space: nowrap;
  /* floats above the head, so a tagged person stands on the same line as everyone else */
  position: absolute; bottom: calc(100% + 3px); left: 50%; transform: translateX(-50%); z-index: 1; }
.ai-scene-person:has(.ai-partner-mark) .ai-scene-tag { bottom: calc(100% + 8px); }  /* clear of the partner's star */
.ai-scene-say { position: absolute; top: 8px; max-width: 58%; background: #fffaf0; border: 2px solid var(--line);
  box-shadow: 2px 2px 0 rgba(42,26,12,.35); padding: 4px 9px 5px; z-index: 2; }
.ai-scene-say.left { left: 10px; } .ai-scene-say.right { right: 10px; } .ai-scene-say.center { left: 50%; transform: translateX(-50%); }
/* a long line is cut after three lines of its words (the name sits above); the cut is inside the
   text itself, so no half-line ever shows under the bubble. The whole line is in the list below. */
.ai-scene-say .ai-bub-text { font-size: .8rem; line-height: 1.35;
  display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
.ai-scene-label { position: absolute; top: 6px; left: 8px; font-family: 'Pixelify Sans', sans-serif; font-size: .7rem;
  letter-spacing: 1px; text-transform: uppercase; color: var(--ink); background: var(--cream); border: 2px solid var(--line);
  padding: 0 6px; z-index: 1; }
.ai-scene-say.left ~ .ai-scene-label, .ai-scene-label:has(~ .ai-scene-say.left) { display: none; }
.ai-scene-sign { position: absolute; left: 50%; bottom: 72px; transform: translateX(-50%); font-family: 'Silkscreen', monospace;
  font-weight: 700; font-size: 1.05rem; color: var(--ink); background: var(--gold); border: 3px solid var(--line);
  box-shadow: 3px 3px 0 var(--line); padding: 2px 12px; z-index: 2; white-space: nowrap; }
/* Where people stand or sit. The picture is centred and scaled by --s (screen pixels per picture pixel),
   so the row of people is placed with its feet at a picture height --y (0 = top, 64 = bottom of the
   drawing): the stage floor, the sofa, the confessional armchair, in the hot tub, on the benches
   round the fire, whatever the size of the scene. */
.ai-scene { container-type: size; --s: max(100cqw / 160, 100cqh / 64); }
.ai-scene .ai-scene-cast { bottom: max(2px, calc(50cqh + (32 - var(--y, 60)) * var(--s))); }
.ai-scene-stage { --y: 53; } .ai-scene-backstage { --y: 52; } .ai-scene-jury { --y: 52; }
.ai-scene-fire-pit { --y: 57; } .ai-scene-ceremony { --y: 56; } .ai-scene-beach { --y: 56; }
.ai-scene-hammocks { --y: 57; } .ai-scene-kitchen { --y: 56; }
.ai-scene-hot-tub { --y: 45; } .ai-scene-lounge { --y: 40; } .ai-scene-confessional { --y: 46; }
.ai-scene-person .ai-bub-tile { width: clamp(34px, calc(var(--s) * 12), 86px); height: clamp(34px, calc(var(--s) * 12), 86px);
  flex-basis: auto; }
.ai-scene-confessional .ai-scene-person .ai-bub-tile { width: clamp(44px, calc(var(--s) * 17), 120px);
  height: clamp(44px, calc(var(--s) * 17), 120px); }
.ai-scene-cast.around, .ai-scene-cast.around.crowd { display: grid; grid-template-columns: 1fr calc(var(--s) * 34) 1fr;
  align-items: end; gap: 0; }
.ai-scene-cast.around > .ai-scene-group:first-child { grid-column: 1; justify-self: end; }
.ai-scene-cast.around > .ai-scene-group:last-child { grid-column: 3; justify-self: start; }
.ai-scene-cast.around .ai-scene-group { gap: calc(var(--s) * 2.5); }
.ai-scene-cast.crowd { gap: 6px; } .ai-scene-cast.crowd .ai-scene-group { gap: 6px; }
.ai-scene-cast.crowd .ai-bub-tile { width: clamp(28px, calc(var(--s) * 9), 64px); height: clamp(28px, calc(var(--s) * 9), 64px); }
.ai-scene-cast.crowd .ai-scene-name { font-size: .64rem; padding: 0 4px; }
/* A narrow scene has no room either side of the fire: everyone sits on the front bench instead. */
@container (max-aspect-ratio: 2/1) {
  .ai-scene-cast.around, .ai-scene-cast.around.crowd { display: flex; justify-content: center; gap: 6px; }
  .ai-scene-ceremony .ai-scene-cast, .ai-scene-fire-pit .ai-scene-cast { --y: 63; }
}
.ai-scene-cast.spread .ai-scene-say.left, .ai-scene-say.left { max-width: 52%; }
@media (prefers-reduced-motion: reduce) { .ai-scene-person { transition: none; } .ai-scene-person.speaking { transform: none; } }
"""
