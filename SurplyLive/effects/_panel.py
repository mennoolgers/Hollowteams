"""Shared look for chat activities beside you (quiz, rating): a card on the right with a small
label, the question and a line under it, and a counter top right. The camera moves left and
darkens towards the card, like slides and the map.

Not an effect itself (the name starts with _), but a base for effects.
"""
import threading

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from effects.preshow import dfont, tracked
from fx import Effect, blend, blend_card, ease_out_cubic, font, mix, rgb, to_array


class SidePanel(Effect):
    kind = "toggle"
    layer = 24
    label = "Activity"
    prompt = ""

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.fade.seconds_in = self.cfg.get("fade_in", 0.7)
        self.fade.seconds_out = self.cfg.get("fade_out", 0.55)
        self.shade = float(self.cfg.get("shade", 0.75))
        self.camera_shift = float(self.cfg.get("camera_shift", 0.7))
        self.highlight = rgb(self.cfg.get("label_colour", "#FFC861"))
        self.u = self.H * 0.88 / 950
        self.w = int(self.W * float(self.cfg.get("width", 0.5)))
        self.h = int(self.H * 0.88)
        self.header = int(152 * self.u)
        self.m = int(self.H * 0.05)
        self._card = None
        self._card_key = None
        self._card_busy = False
        self._full_shade = None
        self._sprites = {}

    # ---- what a subclass provides ---------------------------------------------------
    def card_texts(self):
        """(label, question, prompt) for the header."""
        return self.label, "", self.prompt

    def counter_texts(self):
        """(big number, small line under it) top right, or None."""
        return None

    def draw_content(self, frame, x0, y0, opacity, now):
        """Draw the activity itself; (x0, y0) is the card's top left."""

    # ---- helpers ------------------------------------------------------------------------
    def text(self, text, size, weight="medium", colour=None, display=False, alpha=255):
        """A cached sprite of one line of text."""
        colour = colour or self.colours["text"]
        key = ("t", text, int(size), weight, tuple(colour), display, alpha)
        if key not in self._sprites:
            if len(self._sprites) > 600:
                self._sprites.clear()
            if display:
                f = dfont(int(size), weight if isinstance(weight, int) else
                          {"bold": 700, "semibold": 600}.get(weight, 500))
            else:
                f = font(int(size), weight if isinstance(weight, str) else "bold")
            l, t, r, b = f.getbbox(text or " ")
            pad = 4
            img = Image.new("RGBA", (max(1, r - l + 2 * pad), max(1, b - t + 2 * pad)), (0, 0, 0, 0))
            ImageDraw.Draw(img).text((pad - l, pad - t), text, font=f, fill=(*colour, alpha))
            self._sprites[key] = to_array(img)
        return self._sprites[key]

    def rounded(self, w, h, colour, alpha=255, radius=None, outline=None):
        w, h = max(2, int(w)), max(2, int(h))
        radius = h // 2 if radius is None else int(radius)
        key = ("r", w, h, tuple(colour), alpha, radius, outline and tuple(outline))
        if key not in self._sprites:
            if len(self._sprites) > 600:
                self._sprites.clear()
            img = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
            ImageDraw.Draw(img).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), min(radius, h, w) * 2,
                                                  fill=(*colour, alpha),
                                                  outline=(*outline, 255) if outline else None,
                                                  width=2 if outline else 0)
            self._sprites[key] = to_array(img.resize((w, h), Image.LANCZOS))
        return self._sprites[key]

    # ---- the card -------------------------------------------------------------------------
    def _card_job(self, key):
        try:
            self._build_card(key)
        finally:
            self._card_busy = False

    def _build_card(self, key):
        label, question, prompt = key
        w, h, u, m, header = self.w, self.h, self.u, self.m, self.header
        radius = int(26 * u)
        img = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
        shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle((m, m + m // 4, m + w, m + h + m // 4), radius, fill=(0, 0, 0, 140))
        img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(m // 2)))
        card = Image.new("RGBA", (w, h), (*self.colours["deep"], 255))
        glow = Image.new("L", (64, 64), 0)
        ImageDraw.Draw(glow).ellipse((6, 10, 58, 60), fill=70)
        glow = glow.filter(ImageFilter.GaussianBlur(9)).resize((w, h - header))
        tint = Image.new("RGBA", (w, h - header), (*mix(self.colours["deep"], self.colours["accent"], 0.25), 255))
        card.paste(tint, (0, header), glow)
        d = ImageDraw.Draw(card)
        left = int(18 * u)
        room = w - left - int(30 * u) - int(150 * u)
        size = 36
        while size > 20 and dfont(int(size * u), 700).getlength(question) > room:
            size -= 2
        tracked(d, (left + int(16 * u), int(34 * u)), label.upper(), font(int(15 * u), "bold"),
                (*self.highlight, 255), 3 * u, "l")
        d.ellipse((left, int(30 * u), left + int(8 * u), int(38 * u)), fill=(*self.highlight, 255))
        d.text((left, int(74 * u)), question, font=dfont(int(size * u), 700),
               fill=(*self.colours["text"], 255), anchor="lm")
        d.text((left, int(116 * u)), prompt, font=font(int(20 * u), "medium"),
               fill=(*mix(self.colours["text"], self.colours["accent"], 0.45), 255), anchor="lm")
        d.line((left, header - 1, w - left, header - 1),
               fill=(*mix(self.colours["deep"], self.colours["accent"], 0.3), 255), width=max(1, int(u)))
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=255)
        img.paste(card, (m, m), mask)
        ImageDraw.Draw(img).rounded_rectangle((m, m, m + w - 1, m + h - 1), radius,
                                              outline=(*self.colours["accent"], 60), width=max(1, int(1.5 * u)))
        self._card = (to_array(img), (m + radius, m + radius, m + w - radius, m + h - radius))
        self._card_key = key

    def _counter(self):
        texts = self.counter_texts()
        if not texts:
            return None
        key = ("counter",) + tuple(texts)
        if key not in self._sprites:
            u = self.u
            img = Image.new("RGBA", (int(260 * u), int(90 * u)), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.text((img.width, int(30 * u)), str(texts[0]), font=dfont(int(44 * u), 700),
                   fill=(*self.colours["text"], 255), anchor="rm")
            d.text((img.width, int(66 * u)), str(texts[1]).upper(), font=font(int(14 * u), "semibold"),
                   fill=(*mix(self.colours["text"], self.colours["accent"], 0.5), 255), anchor="rm")
            self._sprites[key] = to_array(img)
        return self._sprites[key]

    def _shade_frame(self, frame, card_left, level):
        if self._full_shade is None or self._full_shade[0] != card_left:
            x = np.arange(self.W, dtype=np.float32)
            start, end = card_left - self.W * 0.32, card_left + self.W * 0.05
            t = np.clip((x - start) / max(end - start, 1), 0, 1)
            a = (t * t * (3 - 2 * t)) * self.shade
            keep = np.round(255 * (1 - a)).astype(np.uint8)
            dark = (a[:, None] * (np.array(self.colours["deep"], np.float32) * 0.35)[None]).astype(np.uint8)
            keep3 = np.ascontiguousarray(np.broadcast_to(keep[None, :, None], (self.H, self.W, 3)))
            add3 = np.ascontiguousarray(np.broadcast_to(dark[None], (self.H, self.W, 3)))
            self._full_shade = (card_left, keep3, add3)
        _cl, keep3, add3 = self._full_shade
        shaded = cv2.add(cv2.multiply(frame, keep3, scale=1 / 255), add3)
        return shaded if level >= 0.998 else cv2.addWeighted(frame, 1 - level, shaded, level, 0)

    def render(self, frame, now):
        level = self.fade.value(now)
        key = self.card_texts()
        if key != self._card_key and not self._card_busy:     # (re)draw the card in the background
            self._card_busy = True
            threading.Thread(target=self._card_job, args=(key,), daemon=True).start()
        if self._card is None:
            return frame
        card_left = self.W - int(self.W * 0.035) - self.w
        shift = int(max(0.0, self.W / 2 - card_left / 2) * self.camera_shift * level)
        if shift > 0:
            moved = np.empty_like(frame)
            moved[:, :self.W - shift] = frame[:, shift:]
            moved[:, self.W - shift:] = frame[:, self.W - 1:self.W]
            frame = moved
        if self.shade > 0:
            frame = self._shade_frame(frame, card_left, level)
        offset = (1 - ease_out_cubic(level)) * (self.w * 0.45 + 80)
        opacity = min(1.0, level * 1.5)
        x0, y0 = card_left + offset, (self.H - self.h) // 2
        sprite, solid = self._card
        if opacity >= 0.998:
            blend_card(frame, sprite, x0 - self.m, y0 - self.m, solid)
        else:
            blend(frame, sprite, x0 - self.m, y0 - self.m, opacity)
        counter = self._counter()
        if counter is not None:
            blend(frame, counter, x0 + self.w - int(30 * self.u) - counter.shape[1], y0 + int(24 * self.u), opacity)
        self.draw_content(frame, x0, y0, opacity, now)
        return frame
