"""The SurplyLive glass look (from the poll card): a dark, see-through card tinted with the accent
colour, a glowing accent border, a soft shadow, a light wave in the bottom corner, and a small
label with a bar icon in letter-spaced capitals. Shared by the poll, quiz, rating, map, guessing
game and wheel. Not an effect itself (the name starts with _).
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from fx import font, mix, rgb

TEAL = (63, 224, 208)


def accent_of(cfg, default="#3FE0D0"):
    return rgb((cfg or {}).get("accent_colour", default))


_FRAMES = {}


def glass_frame(w, h, u, deep, accent, radius=None, body_alpha=214, wave=True, glow=True, s=2):
    """A glass card of w x h with room around it for the glow and the shadow. Returns
    (PIL RGBA image, margin): the card's top left is at (margin, margin). The same card is made
    only once (drawing the glow takes a moment): a copy is handed out, to write on."""
    key = (int(w), int(h), round(u, 3), tuple(deep), tuple(accent), radius, body_alpha, wave, glow, s)
    if key not in _FRAMES:
        if len(_FRAMES) > 48:
            _FRAMES.pop(next(iter(_FRAMES)))
        _FRAMES[key] = _glass_frame(int(w), int(h), u, deep, accent, radius, body_alpha, wave, glow, s)
    img, m = _FRAMES[key]
    return img.copy(), m


def _glass_frame(w, h, u, deep, accent, radius, body_alpha, wave, glow, s):
    radius = int(24 * u) if radius is None else int(radius)
    m = int(56 * u)
    size1 = (w + 2 * m, h + 2 * m)
    box1 = (m, m, m + w, m + h)
    # the soft parts (glow, shadow, wave) at normal size: they are blurred anyway
    soft = Image.new("RGBA", size1, (0, 0, 0, 0))
    if glow:
        g = Image.new("RGBA", size1, (0, 0, 0, 0))
        ImageDraw.Draw(g).rounded_rectangle(box1, radius, outline=(*accent, 150), width=max(2, int(8 * u)))
        soft = Image.alpha_composite(soft, g.filter(ImageFilter.GaussianBlur(14 * u)))
    sh = Image.new("RGBA", size1, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((m, m + 10 * u, m + w, m + h + 10 * u), radius, fill=(0, 0, 0, 110))
    soft = Image.alpha_composite(soft, sh.filter(ImageFilter.GaussianBlur(18 * u)))
    # the card itself, twice as big for smooth edges
    W, H = size1[0] * s, size1[1] * s
    box = (m * s, m * s, (m + w) * s, (m + h) * s)
    body = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(body).rounded_rectangle(box, radius * s, fill=(*mix(deep, accent, 0.12), body_alpha),
                                           outline=(*accent, 235), width=max(2, int(2.2 * u * s)))
    body = body.resize(size1, Image.LANCZOS) if s != 1 else body
    img = Image.alpha_composite(soft, body)
    if wave and h > 260 * u:                         # only on bigger cards: never through the text
        wv = Image.new("RGBA", size1, (0, 0, 0, 0))
        wd = ImageDraw.Draw(wv)
        for k in range(3):
            wd.arc((m + w * 0.35, m + h - 70 * u + k * 9 * u, m + w * 1.6, m + h + 120 * u),
                   185, 265, fill=(*accent, 110 - 30 * k), width=max(1, int(3 * u)))
        mask = Image.new("L", size1, 0)
        ImageDraw.Draw(mask).rounded_rectangle((m + 2, m + 2, m + w - 2, m + h - 2), max(1, radius - 2), fill=255)
        wv.putalpha(Image.fromarray(np.minimum(np.asarray(wv.getchannel("A")), np.asarray(mask))))
        img = Image.alpha_composite(img, wv.filter(ImageFilter.GaussianBlur(1)))
    return img, m


def draw_label(d, x, y, text, u, accent, size=13):
    """The small label: three bars and letter-spaced capitals, vertically centred on y.
    Returns the x where it ends."""
    for i, hgt in enumerate((7, 12, 9)):
        bx = x + i * 6 * u
        d.rounded_rectangle((bx, y + 7 * u - hgt * u, bx + 3.6 * u, y + 7 * u), 1.5 * u, fill=(*accent, 255))
    fl = font(int(size * u), "bold")
    tx = x + 24 * u
    for ch in text.upper():
        d.text((tx, y), ch, font=fl, fill=(*accent, 255), anchor="lm")
        tx += fl.getlength(ch) + 2.2 * u
    return tx


def glass_pill(text, size, u, deep, accent, fg=(255, 255, 255), dot=None, s=2):
    """A small glass pill with text (and a dot): for tags and counters."""
    f = font(int(size), "bold")
    pad, h = int(size * 0.95), int(size * 2.3)
    dot_w = int(size * 1.1) if dot else 0
    w = int(f.getlength(text) + 2 * pad + dot_w)
    img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, w * s - 1, h * s - 1), h * s // 2, fill=(*mix(deep, accent, 0.12), 222),
                                          outline=(*accent, 220), width=max(2, int(1.6 * u * s)))
    img = img.resize((w, h), Image.LANCZOS)
    d = ImageDraw.Draw(img)
    x = pad
    if dot:
        r = size * 0.3
        d.ellipse((x - r, h / 2 - r, x + r, h / 2 + r), fill=(*dot, 255))
        x += dot_w
    d.text((x, h / 2), text, font=f, fill=(*fg, 255), anchor="lm")
    return img
