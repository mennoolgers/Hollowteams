"""Highlighted chat message: a calm card at the bottom with the person's name, photo
(or initials) and their question. Chosen from the Chat panel in the SurplyLive window.

Photos: put pictures in the  people  folder, named like the person in the chat,
e.g.  people/Ana Ribeiro.jpg . Without a photo, a coloured circle with initials is shown.
"""
import re

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

from fx import (HERE, Effect, blend, ease_in_cubic, ease_out_cubic, font, mix, rgb, to_array,
                wrap_text)

PEOPLE = HERE / "people"
IN, OUT = 0.5, 0.4
AVATAR_COLOURS = ["#6FA8DC", "#E9C46A", "#E07A5F", "#8FD3A8", "#B79CED", "#F4A6C6", "#7FD1D9"]


def colour_for(name: str) -> str:
    """The same colour for the same person (the SurplyLive window uses the same rule)."""
    h = 0
    for ch in name:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return AVATAR_COLOURS[h % len(AVATAR_COLOURS)]


def plain(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def initials(name: str) -> str:
    parts = [p for p in re.split(r"[\s,._-]+", name) if p]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


class Highlight(Effect):
    # what carries over when the Settings page changes this effect's settings
    keep_on_reload = ("current", "leaving", "last")
    title = "Chat question"
    kind = "toggle"
    layer = 95             # above everything, also the pre-show (questions during the pre-show)
    scene_option = False        # shown from the Chat panel; timeline scenes leave it alone

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.label = str(self.cfg.get("label", "Question from"))
        self.preshow_label = str(self.cfg.get("preshow_label", "From the chat"))
        # Slightly see-through card (1.0 = solid). Blends the card into the picture.
        self.card_opacity = max(0.5, min(1.0, float(self.cfg.get("opacity", 0.85))))
        self.current = None        # (sprite, shown at)
        self.leaving = None        # (sprite, hide started at)
        self.last = None           # last {"name", "text"} shown
        self._photos = None

    # ---- controls -----------------------------------------------------------
    def handle(self, action, now, options):
        if action == "show":
            self.show(str(options.get("name") or "Guest"), str(options.get("text") or ""), now)

    def press(self, now, options):
        if self.current is not None:
            self.clear(now)
        elif self.last:
            self.show(self.last["name"], self.last["text"], now)

    def set(self, on, now, options=None):
        if not on:
            self.clear(now)
        elif options and options.get("text"):
            self.show(str(options.get("name") or "Guest"), str(options["text"]), now)

    def clear(self, now):
        if self.current is not None:
            self.leaving = self.current[:1] + (now,) + self.current[2:]
            self.current = None

    def is_on(self):
        return self.current is not None

    def active(self, now):
        return self.current is not None or self.leaving is not None

    def show(self, name, text, now):
        text = " ".join(text.split())
        if not text:
            return
        if self.current is not None:
            self.leaving = self.current[:1] + (now,) + self.current[2:]   # the old card fades out
        spot = self._spot()
        self.current = (self._card(name, text, spot), now, spot)
        self.last = {"name": name, "text": text}

    def _spot(self):
        """During the pre-show: its free spot for a chat card (see PreShow.chat_spot)."""
        pre = self.ctx.get("effects", {}).get("preshow")
        try:
            return pre.chat_spot() if pre is not None else None
        except Exception:  # noqa: BLE001
            return None

    # ---- drawing --------------------------------------------------------------
    def _photo(self, name):
        if self._photos is None:
            self._photos = {}
            if PEOPLE.is_dir():
                for f in PEOPLE.iterdir():
                    if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                        self._photos[plain(f.stem)] = f
        wanted = plain(name)
        parts = [p for p in re.split(r"[\s,]+", name) if p]
        swapped = plain(" ".join(reversed(parts))) if len(parts) == 2 else None
        path = self._photos.get(wanted) or (self._photos.get(swapped) if swapped else None)
        if path is None:
            return None
        try:
            return Image.open(path).convert("RGB")
        except OSError:
            return None

    def _avatar(self, name, size):
        big = size * 3
        mask = Image.new("L", (big, big), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
        photo = self._photo(name)
        if photo is not None:
            face = ImageOps.fit(photo, (big, big), Image.LANCZOS)
        else:
            colour = colour_for(name)
            face = Image.new("RGB", (big, big), rgb(colour))
            ImageDraw.Draw(face).text((big / 2, big / 2), initials(name), font=font(int(big * 0.38), "bold"),
                                      fill=self.colours["deep"], anchor="mm")
        out = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        out.paste(face, (0, 0), mask)
        ring = ImageDraw.Draw(out)
        ring.ellipse((2, 2, big - 3, big - 3), outline=(255, 255, 255, 220), width=max(3, big // 40))
        return out.resize((size, size), Image.LANCZOS)

    def _card(self, name, text, spot=None):
        c = self.colours
        H = self.H
        av = int(H * 0.105)
        pad = int(H * 0.03)
        text_font = font(int(H * 0.04), "semibold")
        name_font = font(int(H * 0.022), "bold")
        max_text_w = int(self.W * 0.56)
        if spot is not None:                   # during the pre-show: a smaller card in its free spot
            max_text_w = int(min(max_text_w, spot[3] - (3 * pad + av + int(H * 0.01))))
        lines = wrap_text(text, text_font, max_text_w)
        if len(lines) > 3:
            lines = lines[:3]
            while text_font.getlength(lines[2] + "…") > max_text_w and len(lines[2]) > 1:
                lines[2] = lines[2][:-1]
            lines[2] = lines[2].rstrip() + "…"
        line_h = int(text_font.size * 1.28)
        label = f"{(self.preshow_label if spot is not None else self.label).upper()}  ·  {name.upper()}"
        while self._tracked_width(label, name_font) > max_text_w and len(label) > 12:
            label = label[:-2].rstrip() + "…"      # a very long name: shorten it neatly
        text_w = max([int(text_font.getlength(l)) for l in lines] + [self._tracked_width(label, name_font)])
        text_w = max(text_w, min(int(self.W * 0.26), max_text_w))   # short questions: a calm, balanced card
        w = pad + av + pad + text_w + pad + int(H * 0.01)
        h = max(av + 2 * pad, pad + int(name_font.size * 1.6) + line_h * len(lines) + pad)
        img, (ox, oy) = self._glass_card(w, h, mix(c["deep"], (0, 0, 0), 0.25), int(H * 0.03),
                                         opacity=0.96 if spot is not None else None)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((ox + int(H * 0.03), oy, ox + w - int(H * 0.03), oy + 4), 2, fill=(*c["accent"], 255))
        img.alpha_composite(self._avatar(name, av), (ox + pad, oy + (h - av) // 2))
        tx = ox + pad + av + pad
        block_h = int(name_font.size * 1.6) + line_h * len(lines)
        ty = oy + (h - block_h) // 2                # name and question centred next to the photo
        self._tracked(d, (tx, ty + name_font.size * 0.6), label, name_font, (*c["accent"], 255))
        ty += int(name_font.size * 1.6)
        for i, line in enumerate(lines):
            d.text((tx, ty + i * line_h + line_h / 2), line, font=text_font, fill=(*c["text"], 255), anchor="lm")
        return to_array(img)

    def _glass_card(self, w, h, colour, radius, blur=22, offset=10, shadow=0.42, opacity=None):
        """A slightly see-through card. Its shadow sits only around it (not underneath),
        so the picture itself shines through the card."""
        m = blur * 2 + offset
        size = (w + 2 * m, h + 2 * m)
        card_mask = Image.new("L", size, 0)
        ImageDraw.Draw(card_mask).rounded_rectangle((m, m, m + w, m + h), radius, fill=255)
        shadow_mask = Image.new("L", size, 0)
        ImageDraw.Draw(shadow_mask).rounded_rectangle((m, m + offset, m + w, m + h + offset), radius,
                                                      fill=int(255 * shadow))
        shadow_mask = ImageChops.subtract(shadow_mask.filter(ImageFilter.GaussianBlur(blur)), card_mask)
        img = Image.new("RGBA", size, (0, 0, 0, 0))
        img.putalpha(shadow_mask)
        card = Image.new("RGBA", size, (*colour, 0))
        alpha = self.card_opacity if opacity is None else opacity
        card.putalpha(card_mask.point(lambda v: int(v * alpha)))
        return Image.alpha_composite(img, card), (m, m)

    @staticmethod
    def _tracked_width(text, fnt, spacing=1.5) -> int:
        """Width of letter-spaced text, exactly as _tracked draws it."""
        return int(sum(fnt.getlength(ch) + spacing for ch in text) + 2)

    @staticmethod
    def _tracked(draw, xy, text, fnt, fill, spacing=1.5):
        x, y = xy
        for ch in text:
            draw.text((x, y), ch, font=fnt, fill=fill, anchor="lm")
            x += fnt.getlength(ch) + spacing

    def render(self, frame, now):
        if self.current is not None and self.last and (self._spot() is None) != (self.current[2] is None):
            # the pre-show started or ended while a card shows: move it to the right place
            self.leaving = self.current[:1] + (now,) + self.current[2:]
            spot = self._spot()
            self.current = (self._card(self.last["name"], self.last["text"], spot), now, spot)
        if self.leaving is not None:
            sprite, t0, spot = self.leaving
            p = (now - t0) / OUT
            if p >= 1:
                self.leaving = None
            else:
                self._place(frame, sprite, 1 - ease_in_cubic(p), 10 * ease_in_cubic(p), spot)
        if self.current is not None:
            sprite, t0, spot = self.current
            p = ease_out_cubic((now - t0) / IN)
            self._place(frame, sprite, p, 28 * (1 - p), spot)
        return frame

    def _place(self, frame, sprite, opacity, dy, spot=None):
        h, w = sprite.shape[:2]
        m = 22 * 2 + 10                         # the shadow margin around the card (see _glass_card)
        if spot is None:
            x = (self.W - w) / 2
            y = self.H - h + int(self.H * 0.0) - int(self.H * 0.02) + dy
        else:
            cx, sy, edge, _widest, align = spot
            x = cx - w + m if align == "right" else cx - w / 2
            y = (sy - m if edge == "top" else sy - h + m) + (dy if edge == "bottom" else -dy * 0.5)
        blend(frame, sprite, x, y, opacity)
