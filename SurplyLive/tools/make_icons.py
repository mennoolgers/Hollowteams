"""Makes the Stream Deck button icons (144x144 PNG) in your colours.

Run again after changing colours in config.yaml:
    .venv/bin/python tools/make_icons.py
The icons land in the  stream-deck-icons  folder.

A key for one of your presentations (its name on the button):
    .venv/bin/python tools/make_icons.py --presentation "TVVL Keynote"
"""
import math
import random
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from settings import load_config  # noqa: E402

S = 4                    # draw 4x bigger, then shrink: smooth edges
SIZE = 144
OUT = HERE / "stream-deck-icons"


def rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def font(px, weight="SemiBold"):
    return ImageFont.truetype(str(HERE / "fonts" / f"Inter-{weight}.ttf"), px * S)


def base(colours, top=None):
    """Rounded Marine Blue tile with a soft top-to-bottom gradient."""
    n = SIZE * S
    top = rgb(top or colours["primary"])
    bottom = rgb(colours["deep"])
    grad = Image.new("RGB", (1, n))
    for y in range(n):
        t = y / (n - 1)
        grad.putpixel((0, y), tuple(int(a + (b - a) * t) for a, b in zip(top, bottom)))
    return grad.resize((n, n)).convert("RGBA")


def label(img, text, colour):
    d = ImageDraw.Draw(img)
    d.text((SIZE * S / 2, 118 * S), text, font=font(17), fill=colour, anchor="mm")


def glow_spot(img, box, colour, blur=14, alpha=150):
    """A soft coloured light behind a symbol, for a bit of depth."""
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse([v * S for v in box], fill=(*colour, alpha))
    return Image.alpha_composite(img, layer.filter(ImageFilter.GaussianBlur(blur * S)))


def fit_lines(text, max_w, sizes=(22, 19, 16, 14, 12)):
    """Split a name over at most two lines (three for small text), as big as fits."""
    for size in sizes:
        f = font(size, "Bold")
        words, lines, line = text.split(), [], ""
        for w in words:
            trial = (line + " " + w).strip()
            if f.getlength(trial) <= max_w * S or not line:
                line = trial
            else:
                lines.append(line)
                line = w
        lines.append(line)
        if len(lines) <= (2 if size > 14 else 3) and all(f.getlength(l) <= max_w * S for l in lines):
            return f, lines
    f = font(sizes[-1], "Bold")             # still too long: keep what fits, end with …
    lines = []
    for word in text.split():
        if lines and f.getlength(lines[-1] + " " + word) <= max_w * S:
            lines[-1] += " " + word
        elif len(lines) < 3:
            lines.append(word)
    lines = [l if f.getlength(l) <= max_w * S else l[:9] + "…" for l in lines[:3]]
    if " ".join(lines) != " ".join(text.split()):
        lines[-1] = lines[-1][:max(1, len(lines[-1]) - 1)] + "…"
    return f, lines


def presentation_icon(c, name):
    """A key that switches to one named presentation."""
    white, accent = rgb(c["text"]), rgb(c["accent"])
    img = glow_spot(base(c), (20, 14, 124, 100), accent, blur=18, alpha=90)
    d = ImageDraw.Draw(img)
    k = S
    d.rounded_rectangle((22 * k, 18 * k, 122 * k, 96 * k), 12 * k, fill=white)
    d.rounded_rectangle((22 * k, 18 * k, 122 * k, 34 * k), 12 * k, fill=accent)
    d.rectangle((22 * k, 28 * k, 122 * k, 34 * k), fill=accent)
    for i, x in enumerate((32, 42, 52)):
        d.ellipse(((x - 3) * k, 23 * k, (x + 3) * k, 29 * k), fill=white if i else rgb(c["primary"]))
    f, lines = fit_lines(name, 88)
    line_h = f.size * 1.08
    top = (65 * k) - line_h * len(lines) / 2 + line_h / 2
    for i, line in enumerate(lines):
        d.text((72 * k, top + i * line_h), line, font=f, fill=rgb(c["deep"]), anchor="mm")
    label(img, "Switch talk", white)
    return img


def finish(img, name):
    img = img.resize((SIZE, SIZE), Image.LANCZOS)
    img.save(OUT / f"{name}.png")


def main():
    presentations = ["TVVL Keynote"]
    if "--presentation" in sys.argv:
        i = sys.argv.index("--presentation")
        presentations = [n for n in sys.argv[i + 1:] if n] or presentations
    c = load_config()["colours"]
    white, accent = rgb(c["text"]), rgb(c["accent"])
    gold, coral = (233, 196, 106), (224, 122, 95)
    OUT.mkdir(exist_ok=True)
    k = S  # shorthand for "points"

    # Countdown: progress ring with "5:00"
    img = base(c); d = ImageDraw.Draw(img)
    box = (34 * k, 18 * k, 110 * k, 94 * k)
    d.ellipse(box, outline=rgb(c["deep"]), width=7 * k)
    d.arc(box, -90, 200, fill=accent, width=7 * k)
    d.text((72 * k, 56 * k), "5:00", font=font(21, "SemiBold"), fill=white, anchor="mm")
    label(img, "Countdown", white); finish(img, "countdown")

    # Logo: a frame with a small mark in the top-left corner
    img = base(c); d = ImageDraw.Draw(img)
    d.rounded_rectangle((26 * k, 26 * k, 118 * k, 90 * k), 8 * k, outline=white, width=4 * k)
    d.rounded_rectangle((34 * k, 34 * k, 56 * k, 56 * k), 5 * k, fill=accent)
    label(img, "Logo", white); finish(img, "logo")

    # Back in a moment: three calm dots under a pause bar pair
    img = base(c, top=c["deep"]); d = ImageDraw.Draw(img)
    d.rounded_rectangle((56 * k, 28 * k, 66 * k, 66 * k), 4 * k, fill=white)
    d.rounded_rectangle((78 * k, 28 * k, 88 * k, 66 * k), 4 * k, fill=white)
    for i, shade in enumerate((0.45, 0.75, 1.0)):
        col = tuple(int(a * shade + b * (1 - shade)) for a, b in zip(accent, rgb(c["deep"])))
        d.ellipse(((60 + i * 12) * k - 4 * k, 82 * k, (60 + i * 12) * k + 4 * k, 90 * k), fill=col)
    label(img, "Back soon", white); finish(img, "brb")

    # Clear all: a soft coral tile with a cross
    img = base(c, top="#E07A5F"); d = ImageDraw.Draw(img)
    for a, b in (((50, 32), (94, 76)), ((94, 32), (50, 76))):
        d.line((a[0] * k, a[1] * k, b[0] * k, b[1] * k), fill=white, width=9 * k)
    for x, y in ((50, 32), (94, 76), (94, 32), (50, 76)):
        d.ellipse(((x - 4.5) * k, (y - 4.5) * k, (x + 4.5) * k, (y + 4.5) * k), fill=white)
    label(img, "Clear all", white); finish(img, "clear")

    # Slides: a slide card beside a small person
    img = base(c); d = ImageDraw.Draw(img)
    d.ellipse((22 * k, 40 * k, 40 * k, 58 * k), fill=white)
    d.rounded_rectangle((16 * k, 62 * k, 46 * k, 92 * k), 10 * k, fill=white)
    d.rounded_rectangle((54 * k, 30 * k, 126 * k, 82 * k), 6 * k, fill=white)
    d.rectangle((54 * k + 5 * k, 30 * k + 5 * k, 76 * k, 82 * k - 5 * k), fill=accent)
    d.rounded_rectangle((82 * k, 46 * k, 118 * k, 51 * k), 2 * k, fill=rgb(c["primary"]))
    d.rounded_rectangle((82 * k, 57 * k, 108 * k, 61 * k), 2 * k, fill=accent)
    label(img, "Slides", white); finish(img, "slides")

    # Next / previous slide: a big chevron
    for name, text, pts in (("slide-next", "Next slide", ((58, 30), (86, 58), (58, 86))),
                            ("slide-prev", "Prev slide", ((86, 30), (58, 58), (86, 86)))):
        img = base(c); d = ImageDraw.Draw(img)
        d.line([(x * k, y * k) for x, y in pts], fill=white, width=11 * k, joint="curve")
        for x, y in (pts[0], pts[2]):
            d.ellipse(((x - 5.5) * k, (y - 5.5) * k, (x + 5.5) * k, (y + 5.5) * k), fill=white)
        label(img, text, white); finish(img, name)

    # Poll: green and red result bars
    for name, text in (("poll", "Poll"), ("poll-next", "Next poll")):
        img = base(c); d = ImageDraw.Draw(img)
        d.rounded_rectangle((30 * k, 26 * k, 70 * k, 54 * k), 7 * k, fill=(62, 158, 100))
        d.rounded_rectangle((74 * k, 26 * k, 114 * k, 54 * k), 7 * k, fill=(214, 76, 69))
        d.text((50 * k, 40 * k), "JA", font=font(13, "Bold"), fill=white, anchor="mm")
        d.text((94 * k, 40 * k), "NEE", font=font(13, "Bold"), fill=white, anchor="mm")
        d.rounded_rectangle((30 * k, 68 * k, 114 * k, 73 * k), 2 * k, fill=(214, 76, 69))
        d.rounded_rectangle((30 * k, 68 * k, 82 * k, 73 * k), 2 * k, fill=(62, 158, 100))
        d.ellipse((76 * k, 64 * k, 88 * k, 76 * k), fill=white)
        if name == "poll-next":
            d.line((100 * k, 84 * k, 110 * k, 92 * k, 100 * k, 100 * k), fill=white, width=4 * k, joint="curve")
        label(img, text, white); finish(img, name)

    # Poll looks: one key per look (each switches the poll to that look)
    yes, no, deep = (62, 200, 120), (242, 103, 94), rgb(c["deep"])

    # Tug of war: a green and red bar pushing against each other, with a glowing seam
    img = glow_spot(base(c), (52, 26, 104, 88), (255, 255, 255), blur=10, alpha=70)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((18 * k, 44 * k, 126 * k, 72 * k), 14 * k, fill=no)
    d.rounded_rectangle((18 * k, 44 * k, 92 * k, 72 * k), 14 * k, fill=yes)
    d.rectangle((70 * k, 44 * k, 92 * k, 72 * k), fill=yes)
    d.rounded_rectangle((89 * k, 36 * k, 95 * k, 80 * k), 3 * k, fill=white)
    d.text((44 * k, 58 * k), "64%", font=font(13, "Bold"), fill=white, anchor="mm")
    for i, col in enumerate(((143, 211, 168), (244, 166, 198), (233, 196, 106))):
        x = 24 + i * 11
        d.ellipse((x * k, 80 * k, (x + 12) * k, 92 * k), fill=col, outline=white, width=k)
    d.ellipse((110 * k, 80 * k, 122 * k, 92 * k), fill=(183, 156, 237), outline=white, width=k)
    label(img, "Tug of war", white); finish(img, "poll-tug")

    # Live gauge: a half circle meter from red to green, with a needle
    img = base(c); d = ImageDraw.Draw(img)
    cx, cy, r = 72, 78, 46
    box = ((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k)
    d.arc(box, 180, 360, fill=deep, width=13 * k)
    steps = 60
    for i in range(steps):
        t = i / (steps - 1)
        col = tuple(int(a + (b - a) * min(1, t * 2)) for a, b in zip(no, (233, 196, 106))) if t < 0.5 else \
            tuple(int(a + (b - a) * (t - 0.5) * 2) for a, b in zip((233, 196, 106), yes))
        d.arc(box, 180 + i * 3, 180 + i * 3 + 4, fill=col, width=13 * k)
    ang = math.radians(180 + 0.66 * 180)
    d.line((cx * k, cy * k, (cx + 36 * math.cos(ang)) * k, (cy + 36 * math.sin(ang)) * k), fill=white, width=5 * k)
    d.ellipse(((cx - 8) * k, (cy - 8) * k, (cx + 8) * k, (cy + 8) * k), fill=white)
    d.ellipse(((cx - 3) * k, (cy - 3) * k, (cx + 3) * k, (cy + 3) * k), fill=deep)
    label(img, "Live gauge", white); finish(img, "poll-gauge")

    # Ballot jars: two glass jars with coloured balls, one ball dropping in
    img = base(c)
    glass = Image.new("RGBA", img.size, (0, 0, 0, 0))
    for x0 in (30, 78):
        ImageDraw.Draw(glass).rounded_rectangle((x0 * k, 30 * k, (x0 + 36) * k, 98 * k), 9 * k, fill=(255, 255, 255, 34))
    img = Image.alpha_composite(img, glass)
    d = ImageDraw.Draw(img)
    for x0, col, rows in ((30, yes, (3, 2, 3, 2)), (78, no, (3, 2))):
        d.rounded_rectangle((x0 * k, 30 * k, (x0 + 36) * k, 98 * k), 9 * k, outline=(225, 235, 245), width=3 * k)
        for row, n in enumerate(rows):
            for i in range(n):
                bx, by = x0 + 5 + i * 9 + (0 if n == 3 else 4.5), 85 - row * 8
                d.ellipse((bx * k, by * k, (bx + 9) * k, (by + 9) * k), fill=col)
    d.ellipse((42 * k, 14 * k, 53 * k, 25 * k), fill=yes, outline=white, width=k)
    label(img, "Ballot jars", white); finish(img, "poll-jars")

    # Scoreboard: flip digits between a green and a red team block
    img = base(c); d = ImageDraw.Draw(img)
    d.text((72 * k, 24 * k), "YES  ·  NO", font=font(11, "Bold"), fill=(255, 200, 97), anchor="mm")
    d.rounded_rectangle((10 * k, 36 * k, 134 * k, 86 * k), 9 * k, fill=(6, 18, 31))
    d.rounded_rectangle((10 * k, 36 * k, 24 * k, 86 * k), 6 * k, fill=yes)
    d.rounded_rectangle((120 * k, 36 * k, 134 * k, 86 * k), 6 * k, fill=no)
    for x, ch in ((29, "1"), (48, "6"), (81, "0"), (100, "9")):
        d.rounded_rectangle((x * k, 43 * k, (x + 16) * k, 79 * k), 4 * k, fill=(26, 45, 68))
        d.text(((x + 8) * k, 61 * k), ch, font=font(21, "Bold"), fill=white, anchor="mm")
        d.line((x * k, 61 * k, (x + 16) * k, 61 * k), fill=(6, 18, 31), width=2 * k)
    d.text((72 * k, 59 * k), ":", font=font(22, "Bold"), fill=(255, 200, 97), anchor="mm")
    label(img, "Scoreboard", white); finish(img, "poll-score")

    # Swipe: two name cards, one flying left (No) and one flying right (Yes)
    img = base(c)
    for angle, cx, cy, col, side in ((14, 54, 42, no, "right"), (-14, 90, 70, yes, "left")):
        card = Image.new("RGBA", (64 * k, 26 * k), (0, 0, 0, 0))
        cd = ImageDraw.Draw(card)
        cd.rounded_rectangle((0, 0, 64 * k - 1, 26 * k - 1), 7 * k, fill=(*deep, 255), outline=(255, 255, 255, 90), width=k)
        ex = 4 if side == "left" else 56
        cd.rounded_rectangle((ex * k, 5 * k, (ex + 4) * k, 21 * k), 2 * k, fill=col)
        ax = 18 if side == "left" else 14
        cd.ellipse(((ax - 7) * k, 6 * k, (ax + 7) * k, 20 * k), fill=(244, 166, 198) if side == "left" else (183, 156, 237))
        tx = 30 if side == "left" else 25
        cd.rounded_rectangle((tx * k, 10 * k, (tx + 22) * k, 15 * k), 2 * k, fill=(255, 255, 255, 220))
        card = card.rotate(angle, resample=Image.BICUBIC, expand=True)
        img.alpha_composite(card, (int(cx * k - card.width / 2), int(cy * k - card.height / 2)))
    d = ImageDraw.Draw(img)
    d.line((22 * k, 16 * k, 16 * k, 22 * k, 22 * k, 28 * k), fill=no, width=4 * k, joint="curve")
    d.line((122 * k, 86 * k, 128 * k, 92 * k, 122 * k, 98 * k), fill=yes, width=4 * k, joint="curve")
    d.rounded_rectangle((34 * k, 98 * k, 110 * k, 102 * k), 2 * k, fill=yes)
    d.rounded_rectangle((34 * k, 98 * k, 62 * k, 102 * k), 2 * k, fill=no)
    label(img, "Swipe", white); finish(img, "poll-swipe")

    # Spin the wheel: the top of a big wheel with a gold slice under the pointer
    for name, text in (("wheel", "Wheel"), ("wheel-spin", "Spin"), ("wheel-remove", "Winner off"),
                       ("wheel-names", "Get names")):
        img = base(c)
        layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        cx, cy, r, ri = 72, 112, 74, 40
        cols = [rgb(c["primary"]), (12, 44, 78), (38, 88, 138), (16, 52, 90)]
        n, step = 12, 30
        for i in range(n):
            a0 = -90 - step / 2 + i * step
            fill = (255, 200, 97) if i == 0 else cols[i % 4]
            ld.pieslice(((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k), a0, a0 + step, fill=fill,
                        outline=(255, 255, 255, 90), width=k)
        ld.ellipse(((cx - ri) * k, (cy - ri) * k, (cx + ri) * k, (cy + ri) * k), fill=rgb(c["deep"]),
                   outline=(255, 255, 255, 120), width=2 * k)
        ld.ellipse(((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k), outline=(255, 255, 255, 170), width=2 * k)
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).rectangle((0, 0, SIZE * k, 100 * k), fill=255)
        layer.putalpha(Image.composite(layer.getchannel("A"), Image.new("L", img.size, 0), mask))
        img = Image.alpha_composite(img, layer)
        d = ImageDraw.Draw(img)
        d.polygon([(63 * k, 28 * k), (81 * k, 28 * k), (72 * k, 44 * k)], fill=(255, 200, 97), outline=white, width=2 * k)
        if name == "wheel-spin":
            d.arc((88 * k, 10 * k, 126 * k, 48 * k), 200, 470, fill=white, width=5 * k)
            d.polygon([(118 * k, 8 * k), (128 * k, 20 * k), (114 * k, 22 * k)], fill=white)
        if name == "wheel-names":
            d.ellipse((94 * k, 6 * k, 132 * k, 44 * k), fill=rgb(c["accent"]), outline=white, width=2 * k)
            d.ellipse((107 * k, 13 * k, 119 * k, 25 * k), fill=white)
            d.pieslice((101 * k, 25 * k, 125 * k, 49 * k), 180, 360, fill=white)
        if name == "wheel-remove":
            d.ellipse((96 * k, 8 * k, 130 * k, 42 * k), fill=(224, 122, 95), outline=white, width=2 * k)
            d.line((105 * k, 25 * k, 121 * k, 25 * k), fill=white, width=5 * k)
        label(img, text, white); finish(img, name)

    # Stand-up deck: a fan of face-down cards, one flipped to a name card
    for name, text in (("sprint-standup", "Stand-up"), ("sprint-draw", "Draw"), ("sprint-everyone", "All back")):
        img = base(c)
        acc = rgb(c["accent"])
        for i in range(5):
            card = Image.new("RGBA", (46 * k, 66 * k), (0, 0, 0, 0)); cd = ImageDraw.Draw(card)
            cd.rounded_rectangle((k, k, 45 * k, 65 * k), 6 * k, fill=(16, 52, 90), outline=acc, width=2 * k)
            cd.text((23 * k, 33 * k), "?", font=font(26, "Bold"), fill=acc, anchor="mm")
            card = card.rotate(24 - i * 12, expand=True, resample=Image.BICUBIC)
            img.alpha_composite(card, ((18 + i * 14) * k, (34 + abs(i - 2) * 3) * k))
        d = ImageDraw.Draw(img)
        if name == "sprint-standup":
            d.rounded_rectangle((86 * k, 10 * k, 132 * k, 74 * k), 7 * k, fill=rgb(c["deep"]), outline=white, width=2 * k)
            d.text((109 * k, 34 * k), "A", font=font(24, "Bold"), fill=white, anchor="mm")
            d.rounded_rectangle((99 * k, 52 * k, 119 * k, 55 * k), k, fill=acc)
        if name == "sprint-draw":
            d.arc((90 * k, 8 * k, 128 * k, 46 * k), 200, 470, fill=white, width=5 * k)
            d.polygon([(118 * k, 6 * k), (128 * k, 18 * k), (114 * k, 20 * k)], fill=white)
        if name == "sprint-everyone":
            d.arc((90 * k, 8 * k, 128 * k, 46 * k), 30, 330, fill=acc, width=5 * k)
            d.polygon([(124 * k, 4 * k), (132 * k, 18 * k), (117 * k, 16 * k)], fill=acc)
        label(img, text, white); finish(img, name)

    # Guess the number: a measuring tape with dots for guesses and a coral pin for the answer
    for name, text in (("guess", "Guess"), ("guess-next", "Reveal"), ("guess-lock", "Lock in"),
                       ("guess-hide", "Hide"), ("guess-round", "New round")):
        img = base(c); d = ImageDraw.Draw(img)
        tape, ink = (255, 200, 97), (40, 30, 10)
        d.rectangle((14 * k, 66 * k, 130 * k, 92 * k), fill=tape)
        d.rectangle((9 * k, 62 * k, 15 * k, 96 * k), fill=(150, 120, 60))
        for i, x in enumerate(range(20, 130, 9)):
            d.line((x * k, 66 * k, x * k, (66 + (10 if i % 2 == 0 else 5)) * k), fill=ink, width=2 * k)
        if name != "guess-hide":
            for x, lv in ((34, 0), (58, 0), (66, 1 if name in ("guess", "guess-next") else 0), (90, 0), (112, 0)):
                y = 56 - lv * 12
                d.ellipse(((x - 5) * k, (y - 5) * k, (x + 5) * k, (y + 5) * k), fill=white, outline=rgb(c["deep"]), width=k)
        if name == "guess":
            d.text((96 * k, 28 * k), "?", font=font(34, "Bold"), fill=(255, 200, 97), anchor="mm")
        if name == "guess-next":
            d.line((78 * k, 24 * k, 78 * k, 92 * k), fill=(242, 103, 94), width=4 * k)
            d.ellipse((70 * k, 16 * k, 86 * k, 32 * k), fill=(242, 103, 94), outline=white, width=2 * k)
        if name == "guess-lock":
            d.rounded_rectangle((60 * k, 22 * k, 84 * k, 42 * k), 3 * k, fill=white)
            d.arc((63 * k, 8 * k, 81 * k, 32 * k), 180, 360, fill=white, width=4 * k)
        if name == "guess-hide":
            d.ellipse((48 * k, 28 * k, 96 * k, 52 * k), outline=white, width=4 * k)
            d.ellipse((66 * k, 34 * k, 78 * k, 46 * k), fill=white)
            d.line((50 * k, 56 * k, 94 * k, 24 * k), fill=white, width=4 * k)
        if name == "guess-round":
            d.arc((56 * k, 12 * k, 88 * k, 44 * k), 30, 320, fill=white, width=4 * k)
            d.polygon([(84 * k, 10 * k), (92 * k, 22 * k), (80 * k, 24 * k)], fill=white)
        label(img, text, white); finish(img, name)

    # Hold: pause the stage timer (pause bars over a small clock)
    img = base(c); d = ImageDraw.Draw(img)
    d.ellipse((40 * k, 18 * k, 104 * k, 82 * k), outline=(247, 201, 149), width=5 * k)
    d.rounded_rectangle((60 * k, 34 * k, 68 * k, 66 * k), 3 * k, fill=white)
    d.rounded_rectangle((76 * k, 34 * k, 84 * k, 66 * k), 3 * k, fill=white)
    label(img, "Hold", white); finish(img, "hold")

    # Poll with answer options: option pills with the leading one filled
    for name, text in (("choice", "Poll"), ("choice-close", "Close poll")):
        img = base(c); d = ImageDraw.Draw(img)
        teal = (63, 224, 208)
        for i, w in enumerate((70, 34, 22)):
            y = 22 + i * 24
            d.rounded_rectangle((24 * k, y * k, 120 * k, (y + 18) * k), 9 * k, outline=(255, 255, 255), width=2 * k)
            d.rounded_rectangle((24 * k, y * k, (24 + w) * k, (y + 18) * k), 9 * k, fill=(*teal, 255) if i == 0 else (40, 120, 120))
        if name == "choice-close":
            d.rounded_rectangle((96 * k, 4 * k, 128 * k, 30 * k), 5 * k, fill=(247, 201, 149))
            d.rectangle((105 * k, 13 * k, 119 * k, 21 * k), fill=(26, 18, 6))
        label(img, text, white); finish(img, name)

    # Road to success (sprints): a road along the ideal line to a chequered flag, the team as a dot
    green, amber_c = (75, 211, 138), (245, 165, 90)
    for name, text in (("sprint", "Sprint road"), ("sprint-checkin", "Check-in"), ("sprint-next", "Next story"),
                       ("sprint-celebrate", "Celebrate"), ("sprint-gallery", "Gallery"), ("sprint-stats", "Team stats"), ("sprint-confidence", "Confidence"), ("sprint-value", "Value cards"), ("sprint-jira", "From Jira"), ("sprint-mode", "Burn up/down"),
                       ("sprint-fullscreen", "Full screen"), ("sprint-save", "Save check-in")):
        img = glow_spot(base(c), (30, 14, 114, 98), green, alpha=55)
        d = ImageDraw.Draw(img)
        if name == "sprint-jira":                                 # a cloud with an arrow down into a list
            d.ellipse((30 * k, 22 * k, 70 * k, 58 * k), fill=white)
            d.ellipse((54 * k, 12 * k, 100 * k, 56 * k), fill=white)
            d.ellipse((84 * k, 28 * k, 114 * k, 58 * k), fill=white)
            d.rectangle((48 * k, 40 * k, 100 * k, 58 * k), fill=white)
            d.line((72 * k, 30 * k, 72 * k, 74 * k), fill=(38, 132, 255), width=7 * k)
            d.polygon([(60 * k, 66 * k), (84 * k, 66 * k), (72 * k, 82 * k)], fill=(38, 132, 255))
            for i, y in enumerate((86, 96)):
                d.rounded_rectangle((34 * k, y * k, 110 * k, (y + 6) * k), 3 * k, fill=green if i == 0 else (111, 168, 220))
        elif name == "sprint-confidence":                           # a gauge with a needle
            d.arc((26 * k, 22 * k, 118 * k, 114 * k), 180, 360, fill=(255, 255, 255, 70), width=12 * k)
            d.arc((26 * k, 22 * k, 118 * k, 114 * k), 180, 315, fill=green, width=12 * k)
            d.line((72 * k, 68 * k, 101 * k, 39 * k), fill=white, width=5 * k)
            d.ellipse((64 * k, 60 * k, 80 * k, 76 * k), fill=white)
            d.text((72 * k, 92 * k), "1-5", font=font(13, "Bold"), fill=gold, anchor="mm")
        elif name == "sprint-value":                              # two cards with a tick
            for i, (x, y) in enumerate(((18, 14), (38, 40))):
                d.rounded_rectangle((x * k, y * k, (x + 86) * k, (y + 50) * k), 9 * k, fill=(*rgb(c["deep"]), 255), outline=(63, 224, 208), width=2 * k)
                d.ellipse(((x + 8) * k, (y + 13) * k, (x + 32) * k, (y + 37) * k), fill=green)
                d.line([((x + 14) * k, (y + 25) * k), ((x + 19) * k, (y + 30) * k), ((x + 27) * k, (y + 19) * k)], fill=(14, 40, 26), width=3 * k)
                d.line(((x + 40) * k, (y + 20) * k, (x + 76) * k, (y + 20) * k), fill=white, width=3 * k)
                d.line(((x + 40) * k, (y + 31) * k, (x + 66) * k, (y + 31) * k), fill=(160, 175, 190), width=3 * k)
        elif name == "sprint-stats":                                # bars, the best one gold
            for i, (hgt, col) in enumerate(((34, (111, 168, 220)), (52, (111, 168, 220)), (78, gold), (44, green))):
                x = 24 + i * 24
                d.rounded_rectangle((x * k, (98 - hgt) * k, (x + 16) * k, 98 * k), 4 * k, fill=col)
            d.line((18 * k, 99 * k, 122 * k, 99 * k), fill=white, width=2 * k)
            for x in range(18, 122, 10):                          # the average, dashed
                d.line((x * k, 60 * k, (x + 5) * k, 60 * k), fill=white, width=2 * k)
        elif name == "sprint-gallery":                            # three small roads side by side
            for i, x in enumerate((20, 56, 92)):
                d.rounded_rectangle((x * k, 22 * k, (x + 32) * k, 96 * k), 7 * k, outline=white, width=2 * k)
                d.line(((x + 6) * k, 34 * k, (x + 26) * k, 84 * k), fill=(34, 42, 54), width=8 * k)
                d.line(((x + 6) * k, (38 + 4 * i) * k, (x + 26) * k, 84 * k), fill=green if i != 1 else amber_c, width=3 * k)
            d.rounded_rectangle((60 * k, 8 * k, 84 * k, 20 * k), 6 * k, fill=gold)
        else:
            d.line((22 * k, 26 * k, 112 * k, 90 * k), fill=(34, 42, 54), width=18 * k)
            for t in (0.12, 0.34, 0.56, 0.78):                    # the dashed middle line
                x0, y0 = 22 + 90 * t, 26 + 64 * t
                d.line((x0 * k, y0 * k, (x0 + 9) * k, (y0 + 6.4) * k), fill=white, width=2 * k)
            d.line((112 * k, 90 * k, 112 * k, 58 * k), fill=white, width=3 * k)   # the finish flag
            for cx in range(3):
                for cy in range(2):
                    d.rectangle(((112 + cx * 7) * k, (58 + cy * 7) * k, (119 + cx * 7) * k, (65 + cy * 7) * k),
                                fill=white if (cx + cy) % 2 == 0 else (20, 24, 30))
            dot = green if name != "sprint-mode" else amber_c
            d.ellipse((42 * k, 30 * k, 64 * k, 52 * k), fill=dot, outline=white, width=3 * k)
            if name in ("sprint-checkin", "sprint-next"):        # a story card flying to the team
                d.rounded_rectangle((68 * k, 10 * k, 124 * k, 38 * k), 7 * k, fill=(*rgb(c["deep"]), 255), outline=(63, 224, 208), width=2 * k)
                d.rounded_rectangle((100 * k, 17 * k, 120 * k, 31 * k), 7 * k, fill=gold)
                d.text((110 * k, 24 * k), "+5", font=font(9, "Bold"), fill=(40, 26, 4), anchor="mm")
                d.line((76 * k, 20 * k, 94 * k, 20 * k), fill=(63, 224, 208), width=2 * k)
                d.line((76 * k, 28 * k, 90 * k, 28 * k), fill=white, width=2 * k)
                if name == "sprint-next":
                    d.line((16 * k, 70 * k, 26 * k, 80 * k, 16 * k, 90 * k), fill=gold, width=5 * k, joint="curve")
            elif name == "sprint-celebrate":
                rnd = random.Random(7)
                for _ in range(16):
                    x, y = rnd.randint(16, 128), rnd.randint(8, 60)
                    col = rnd.choice([gold, coral, (111, 168, 220), (143, 211, 200), white])
                    d.rectangle((x * k, y * k, (x + 5) * k, (y + 8) * k), fill=col)
            elif name == "sprint-mode":                           # down and up arrows
                d.line((18 * k, 62 * k, 18 * k, 92 * k), fill=white, width=4 * k)
                d.polygon([(11 * k, 86 * k), (25 * k, 86 * k), (18 * k, 97 * k)], fill=white)
                d.line((32 * k, 66 * k, 32 * k, 96 * k), fill=gold, width=4 * k)
                d.polygon([(25 * k, 71 * k), (39 * k, 71 * k), (32 * k, 60 * k)], fill=gold)
            elif name == "sprint-fullscreen":
                for (x, y, dx, dy) in ((10, 8, 1, 1), (134, 8, -1, 1), (10, 102, 1, -1), (134, 102, -1, -1)):
                    d.line([(x * k, (y + 14 * dy) * k), (x * k, y * k), ((x + 14 * dx) * k, y * k)], fill=gold, width=5 * k, joint="curve")
            elif name == "sprint-save":
                d.ellipse((84 * k, 8 * k, 124 * k, 48 * k), fill=green)
                d.line((94 * k, 28 * k, 102 * k, 36 * k, 116 * k, 20 * k), fill=white, width=5 * k, joint="curve")
        label(img, text, white); finish(img, name)

    # Live map: a pin on a little map with dots; Reset shows a circular arrow
    for name, text in (("map", "Map"), ("map-reset", "Reset map"), ("map-europe", "Europe"),
                       ("map-world", "World"), ("map-netherlands", "Netherlands")):
        img = glow_spot(base(c), (34, 14, 110, 90), (255, 200, 97), alpha=60)
        d = ImageDraw.Draw(img)
        for x, y in ((38, 66), (54, 58), (96, 70), (106, 50), (44, 40)):
            d.ellipse(((x - 4) * k, (y - 4) * k, (x + 4) * k, (y + 4) * k), fill=(*rgb(c["accent"]), 255))
        cx, top = 72, 18
        d.ellipse(((cx - 20) * k, top * k, (cx + 20) * k, (top + 40) * k), fill=(255, 200, 97))
        d.polygon([((cx - 17) * k, (top + 28) * k), ((cx + 17) * k, (top + 28) * k), (cx * k, (top + 64) * k)],
                  fill=(255, 200, 97))
        d.ellipse(((cx - 8) * k, (top + 12) * k, (cx + 8) * k, (top + 28) * k), fill=(*rgb(c["deep"]), 255))
        if name == "map-reset":
            d.arc((88 * k, 66 * k, 116 * k, 94 * k), 40, 330, fill=white, width=5 * k)
            d.polygon([(112 * k, 66 * k), (118 * k, 78 * k), (106 * k, 78 * k)], fill=white)
        label(img, text, white); finish(img, name)

    # Word cloud: a few words in different sizes; Next adds an arrow, Reset a circular arrow
    for name, text in (("words", "Word cloud"), ("words-next", "Next words"), ("words-reset", "Empty cloud")):
        img = glow_spot(base(c), (30, 18, 114, 90), (255, 200, 97), alpha=55)
        d = ImageDraw.Draw(img)
        d.text((72 * k, 50 * k), "team", font=font(28, "Bold"), fill=(255, 200, 97), anchor="mm")
        d.text((44 * k, 26 * k), "joy", font=font(15, "SemiBold"), fill=white, anchor="mm")
        d.text((100 * k, 28 * k), "focus", font=font(13, "SemiBold"), fill=(*rgb(c["accent"]), 255), anchor="mm")
        d.text((48 * k, 76 * k), "trust", font=font(14, "SemiBold"), fill=(143, 211, 200), anchor="mm")
        d.text((98 * k, 75 * k), "AI", font=font(17, "Bold"), fill=(244, 166, 160), anchor="mm")
        if name == "words-next":
            d.line((104 * k, 84 * k, 114 * k, 92 * k, 104 * k, 100 * k), fill=white, width=4 * k, joint="curve")
        if name == "words-reset":
            d.arc((90 * k, 66 * k, 118 * k, 94 * k), 40, 330, fill=white, width=5 * k)
            d.polygon([(114 * k, 66 * k), (120 * k, 78 * k), (108 * k, 78 * k)], fill=white)
        label(img, text, white); finish(img, name)

    # Quiz: four answer bars with letters; Reveal shows the green one with a check
    for name, text in (("quiz", "Quiz"), ("quiz-reveal", "Reveal"), ("quiz-next", "Next quiz")):
        img = base(c); d = ImageDraw.Draw(img)
        widths = (34, 52, 70, 26)
        for i, (letter, bw) in enumerate(zip("ABCD", widths)):
            y = 18 + i * 19
            right = name == "quiz-reveal" and letter == "C"
            d.rounded_rectangle((26 * k, y * k, 118 * k, (y + 15) * k), 4 * k, fill=(*rgb(c["deep"]), 255))
            d.rounded_rectangle((26 * k, y * k, (40 + bw) * k, (y + 15) * k), 4 * k,
                                fill=(62, 200, 120) if right else (*rgb(c["accent"]), 255))
            d.text((33 * k, (y + 7.5) * k), "✓" if right else letter, font=font(11, "Bold"), fill=white, anchor="mm")
        if name == "quiz-next":
            d.line((104 * k, 84 * k, 114 * k, 92 * k, 104 * k, 100 * k), fill=white, width=4 * k, joint="curve")
        label(img, text, white); finish(img, name)

    # Rating: a coloured slider with a knob; Again shows a faint "before" knob too
    for name, text in (("rating", "Rating"), ("rating-again", "Ask again")):
        img = base(c); d = ImageDraw.Draw(img)
        d.text((72 * k, 34 * k), "7.4", font=font(26, "Bold"), fill=white, anchor="mm")
        for i in range(84):
            t = i / 83
            col = tuple(int(a + (b - a) * min(1, t * 2)) for a, b in zip((224, 122, 95), (233, 196, 106))) if t < 0.5 else \
                tuple(int(a + (b - a) * (t - 0.5) * 2) for a, b in zip((233, 196, 106), (62, 200, 120)))
            d.line(((30 + i) * k, 66 * k, (30 + i) * k, 72 * k), fill=col, width=k + 1)
        if name == "rating-again":
            d.ellipse((50 * k, 62 * k, 64 * k, 76 * k), fill=(*rgb(c["deep"]), 255), outline=(170, 190, 210), width=2 * k)
        d.ellipse((84 * k, 61 * k, 100 * k, 77 * k), fill=white)
        d.ellipse((88 * k, 65 * k, 96 * k, 73 * k), fill=(120, 200, 110))
        label(img, text, white); finish(img, name)

    # Record: a red dot in a soft ring ("REC")
    img = glow_spot(base(c), (34, 14, 110, 90), (242, 85, 90), alpha=70)
    d = ImageDraw.Draw(img)
    d.ellipse((48 * k, 26 * k, 96 * k, 74 * k), outline=(255, 255, 255), width=4 * k)
    d.ellipse((58 * k, 36 * k, 86 * k, 64 * k), fill=(242, 85, 90))
    label(img, "Record", white); finish(img, "record")

    # People in the call: live dot, two heads and a number
    img = glow_spot(base(c), (30, 18, 114, 90), (62, 220, 129), alpha=45)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((22 * k, 28 * k, 122 * k, 78 * k), 25 * k, fill=(*rgb(c["deep"]), 255),
                        outline=(*rgb(c["accent"]), 255), width=2 * k)
    d.ellipse((32 * k, 47 * k, 44 * k, 59 * k), fill=(62, 220, 129))
    d.text((84 * k, 53 * k), "128", font=font(26, "Bold"), fill=white, anchor="mm")
    label(img, "People", white); finish(img, "people")

    # Chat question: show the latest question / hide it (blue, like the other effects)
    for name, text, hide in (("chat-question", "Question", False), ("chat-hide", "Hide question", True)):
        img = glow_spot(base(c), (30, 16, 114, 92), accent, alpha=70)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((28 * k, 24 * k, 116 * k, 80 * k), 16 * k, fill=white)
        d.polygon([(46 * k, 78 * k), (40 * k, 96 * k), (62 * k, 79 * k)], fill=white)
        if hide:
            for y, w in ((40, 56), (54, 40)):
                d.rounded_rectangle((44 * k, y * k, (44 + w) * k, (y + 7) * k), 3 * k, fill=(*rgb(c["deep"]), 90))
            d.line((32 * k, 98 * k, 112 * k, 18 * k), fill=coral, width=8 * k)
        else:
            d.text((72 * k, 52 * k), "?", font=font(40, "Bold"), fill=rgb(c["primary"]), anchor="mm")
        label(img, text, white); finish(img, name)

    # Next selected question: speech bubble with "?" and a gold forward arrow
    img = glow_spot(base(c), (30, 16, 114, 92), accent, alpha=70)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((22 * k, 24 * k, 100 * k, 78 * k), 16 * k, fill=white)
    d.polygon([(38 * k, 76 * k), (32 * k, 94 * k), (54 * k, 77 * k)], fill=white)
    d.text((61 * k, 51 * k), "?", font=font(36, "Bold"), fill=rgb(c["primary"]), anchor="mm")
    d.ellipse((92 * k, 60 * k, 124 * k, 92 * k), fill=gold)
    d.line((100 * k, 76 * k, 114 * k, 76 * k), fill=rgb(c["deep"]), width=4 * k)
    d.line((109 * k, 70 * k, 115 * k, 76 * k, 109 * k, 82 * k), fill=rgb(c["deep"]), width=4 * k, joint="curve")
    label(img, "Next question", white); finish(img, "chat-next")

    # Pre-show: a countdown ring with a music note
    img = glow_spot(base(c), (28, 14, 116, 96), accent, alpha=80)
    d = ImageDraw.Draw(img)
    box = (30 * k, 18 * k, 96 * k, 84 * k)
    d.ellipse(box, outline=rgb(c["deep"]), width=7 * k)
    d.arc(box, -90, 160, fill=white, width=7 * k)
    d.text((63 * k, 51 * k), "5:00", font=font(16, "Bold"), fill=white, anchor="mm")
    d.ellipse((96 * k, 62 * k, 110 * k, 74 * k), fill=gold)
    d.line((108 * k, 68 * k, 108 * k, 38 * k), fill=gold, width=4 * k)
    d.line((108 * k, 38 * k, 120 * k, 44 * k), fill=gold, width=4 * k)
    label(img, "Pre-show", white); finish(img, "preshow")

    # ---- Timeline keys: all hot pink, so they stand apart from the blue effect keys ----
    tc = {"primary": "#FF2E88", "deep": "#5C0632", "accent": "#FFC1DC", "text": "#FFFFFF"}
    pink, blush, plum = rgb(tc["primary"]), rgb(tc["accent"]), rgb(tc["deep"])

    def chevrons(d, xs, back, top=30, mid=52, bottom=74):
        for j, x in enumerate(xs):
            lead = j == (0 if back else len(xs) - 1)
            colour = white if lead else blush
            pts = ((x + 22, top), (x, mid), (x + 22, bottom)) if back else ((x, top), (x + 22, mid), (x, bottom))
            d.line([(px * k, py * k) for px, py in pts], fill=colour, width=10 * k, joint="curve")
            for px, py in (pts[0], pts[2]):
                d.ellipse(((px - 5) * k, (py - 5) * k, (px + 5) * k, (py + 5) * k), fill=colour)

    def progress(d, lit):
        for i in range(4):
            x = 52 + i * 13
            on = i == lit
            d.rounded_rectangle(((x - (6 if on else 3)) * k, 88 * k, (x + (6 if on else 3)) * k, 94 * k), 3 * k,
                                fill=white if on else (*blush, 255))

    # Next / previous scene: bold chevrons with a soft glow and a little progress bar
    for name, text, back in (("scene-next", "Next scene", False), ("scene-prev", "Prev scene", True)):
        img = glow_spot(base(tc), (30, 16, 114, 92), (255, 255, 255), blur=16, alpha=60)
        d = ImageDraw.Draw(img)
        chevrons(d, (38, 62), back, top=28, mid=52, bottom=76)
        progress(d, 1 if back else 2)
        label(img, text, white); finish(img, name)

    # Switch presentation: two cards with swap arrows
    img = glow_spot(base(tc), (24, 16, 120, 96), (255, 255, 255), blur=16, alpha=50)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((26 * k, 22 * k, 84 * k, 64 * k), 8 * k, fill=blush)
    d.rounded_rectangle((26 * k, 22 * k, 84 * k, 32 * k), 8 * k, fill=(*plum, 255))
    d.rectangle((26 * k, 28 * k, 84 * k, 32 * k), fill=(*plum, 255))
    d.rounded_rectangle((52 * k, 44 * k, 112 * k, 88 * k), 8 * k, fill=white, outline=pink, width=3 * k)
    d.rounded_rectangle((52 * k, 44 * k, 112 * k, 55 * k), 8 * k, fill=pink)
    d.rectangle((52 * k, 50 * k, 112 * k, 55 * k), fill=pink)
    for y, w in ((66, 40), (76, 28)):
        d.rounded_rectangle((60 * k, y * k, (60 + w) * k, (y + 5) * k), 2 * k, fill=(*blush, 255))
    d.arc((94 * k, 14 * k, 122 * k, 42 * k), 200, 340, fill=white, width=4 * k)
    d.polygon([(118 * k, 22 * k), (124 * k, 30 * k), (113 * k, 30 * k)], fill=white)
    label(img, "Switch talk", white); finish(img, "presentation-switch")

    # Back to scene 1: rewind to the start, with a small "1"
    img = glow_spot(base(tc), (34, 22, 110, 90), (255, 255, 255), blur=16, alpha=55)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((24 * k, 33 * k, 34 * k, 81 * k), 4 * k, fill=white)
    chevrons(d, (42, 64), True, top=34, mid=57, bottom=80)
    d.ellipse((100 * k, 12 * k, 124 * k, 36 * k), fill=gold)
    d.text((112 * k, 24.5 * k), "1", font=font(15, "Bold"), fill=plum, anchor="mm")
    label(img, "Scene 1", white); finish(img, "scene-first")

    # Jump to scene N (1 to 9): a scene card with a big number
    for n in range(1, 10):
        img = glow_spot(base(tc), (30, 14, 114, 98), (255, 255, 255), blur=16, alpha=45)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((28 * k, 20 * k, 116 * k, 94 * k), 14 * k, outline=white, width=4 * k,
                            fill=(*plum, 255))
        d.text((44 * k, 33 * k), "SCENE", font=font(11, "Bold"), fill=blush, anchor="lm")
        d.text((72 * k, 64 * k), str(n), font=font(44, "Bold"), fill=white, anchor="mm")
        d.line((92 * k, 82 * k, 104 * k, 82 * k), fill=gold, width=4 * k)
        d.line((99 * k, 77 * k, 104 * k, 82 * k, 99 * k, 87 * k), fill=gold, width=4 * k, joint="curve")
        label(img, f"Go to {n}", white); finish(img, f"scene-{n}")

    # One named presentation (more with --presentation "Name")
    for name in presentations:
        finish(presentation_icon(tc, name), "presentation-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-"))

    # "Me": clear every effect, back to just the camera. Emerald, its own colour.
    mc = {"primary": "#14B88C", "deep": "#053F33", "accent": "#B9F2E0", "text": "#FFFFFF"}
    mint, forest = rgb(mc["accent"]), rgb(mc["deep"])
    img = glow_spot(base(mc), (36, 12, 108, 84), (255, 255, 255), blur=14, alpha=90)
    d = ImageDraw.Draw(img)
    # camera frame corners
    for (x, y, dx, dy) in ((26, 20, 1, 1), (118, 20, -1, 1), (26, 98, 1, -1), (118, 98, -1, -1)):
        d.line([(x * k, (y + 14 * dy) * k), (x * k, y * k), ((x + 14 * dx) * k, y * k)],
               fill=mint, width=5 * k, joint="curve")
    # you
    d.ellipse((56 * k, 30 * k, 88 * k, 62 * k), fill=white)
    d.pieslice((40 * k, 66 * k, 104 * k, 130 * k), 180, 360, fill=white)
    label(img, "Me", white); finish(img, "me")

    print(f"Icons saved in {OUT}")


if __name__ == "__main__":
    main()
