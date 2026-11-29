"""People in the call: a glass badge in a corner with a live dot and the number of people in
the meeting. The number rolls when it changes, and a small "+3" rises when people join.

The number is read from Zoom (Participants button) or Teams (People button / panel) by
chat_reader.py, every few seconds. You can also set it yourself.

Web addresses (Stream Deck):
  /effect/people              show / hide
  /effect/people/set?n=40     use your own number (e.g. when the meeting app does not show it)
  /effect/people/add?n=1      one more (or ?n=-1 one less) on your own number
  /effect/people/auto         back to the number from Zoom or Teams
"""
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from effects.preshow import dfont, tracked
from fx import (Effect, anchor_position, blend, ease_in_cubic, ease_out_back, ease_out_cubic, font, mix,
                rgb, to_array)

ROLL = 0.45            # seconds for a digit to roll to the next one
LIVE = (62, 220, 129)  # the green of the live dot


class People(Effect):
    # what carries over when the Settings page changes this effect's settings
    keep_on_reload = ("auto", "source", "manual", "shown", "digits")
    title = "People count"
    kind = "toggle"
    layer = 82            # above slides, map and poll, below the pre-show

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.fade.seconds_in = self.cfg.get("fade_in", 0.6)
        self.fade.seconds_out = self.cfg.get("fade_out", 0.45)
        self.corner = str(self.cfg.get("corner", "bottom-left"))
        self.label = str(self.cfg.get("label", "in the call"))
        self.tag = str(self.cfg.get("tag", "Live")).upper()
        self.adjust = int(self.cfg.get("adjust", 0))      # e.g. -1 to leave yourself out
        self.u = self.H / 720
        self.auto = None          # number from Zoom / Teams
        self.source = None
        self.manual = None        # your own number (wins while set)
        self.shown = None         # number on screen now
        self.digits = []          # per position: (old char, new char, time it changed)
        self.joined = []          # floating "+n": (text, time)
        self._card_w = None       # card width now (glides when the number gets longer)
        self._sprites = {}

    # ---- the number --------------------------------------------------------
    @property
    def count(self):
        if self.manual is not None:
            return max(0, self.manual)
        return None if self.auto is None else max(0, self.auto + self.adjust)

    def handle(self, action, now, options):
        n = options.get("n")
        if action == "count":                  # from the chat reader (via controller.py)
            self.auto = None if n is None else int(n)
            self.source = options.get("source")
        elif action == "set" and n is not None:
            self.manual = int(float(n))
        elif action == "add":
            self.manual = (self.count or 0) + int(float(n or 1))
        elif action == "auto":
            self.manual = None
        self._update(now)

    def set(self, on, now, options=None):
        if on and options and options.get("n") is not None:
            self.manual = int(float(options["n"]))
        super().set(on, now, options)
        self._update(now)

    def _update(self, now):
        new = self.count
        if new == self.shown:
            return
        old_text = "" if self.shown is None else str(self.shown)
        new_text = "" if new is None else str(new)
        if self.shown is not None and new is not None and new > self.shown and self.fade.on:
            self.joined.append((f"+{new - self.shown}", now))
            self.joined = self.joined[-3:]
        width = max(len(old_text), len(new_text))
        old_text, new_text = old_text.rjust(width), new_text.rjust(width)
        previous = {i: d for i, d in enumerate(self.digits[-width:])} if self.digits else {}
        self.digits = []
        for i, (a, b) in enumerate(zip(old_text, new_text)):
            if a == b and i in previous and previous[i][1] == b:
                self.digits.append(previous[i])
            else:
                self.digits.append((a, b, now if a != b else -1e9))
        self.shown = new

    def summary(self) -> dict:
        return {"on": self.fade.on, "count": self.count, "auto": self.auto, "source": self.source,
                "manual": self.manual is not None}

    # ---- drawing -------------------------------------------------------------
    def _digit(self, ch):
        key = ("d", ch)
        if key not in self._sprites:
            f = dfont(int(38 * self.u), 700)
            w, h = int(f.getlength("8") + 2), int(48 * self.u)
            img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            if ch.strip():
                ImageDraw.Draw(img).text((w / 2, h / 2), ch, font=f, fill=(*self.colours["text"], 255), anchor="mm")
            self._sprites[key] = to_array(img)
        return self._sprites[key]

    def _card(self, width):
        """The glass card with the live dot and the words (the digits are drawn on top)."""
        width = int(width) // 2 * 2
        key = ("card", width)
        if key not in self._sprites:
            if len(self._sprites) > 80:
                self._sprites = {k: v for k, v in self._sprites.items() if k[0] != "card"}
            u = self.u
            h, m, r = int(64 * u), int(22 * u), int(20 * u)
            img = Image.new("RGBA", (width + 2 * m, h + 2 * m), (0, 0, 0, 0))
            shadow = Image.new("L", img.size, 0)
            ImageDraw.Draw(shadow).rounded_rectangle((m, m + 6 * u, m + width, m + h + 6 * u), r, fill=110)
            img.putalpha(shadow.filter(ImageFilter.GaussianBlur(10 * u)))
            card = Image.new("RGBA", img.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(card)
            d.rounded_rectangle((m, m, m + width, m + h), r, fill=(*self.colours["deep"], 222),
                                outline=(*mix(self.colours["deep"], self.colours["accent"], 0.45), 255),
                                width=max(1, int(1.2 * u)))
            img = Image.alpha_composite(img, card)
            d = ImageDraw.Draw(img)
            text_x = m + width - int(18 * u) - self._label_width()
            tracked(d, (text_x, m + int(23 * u)), self.tag, font(int(11 * u), "bold"), (*LIVE, 255), 2 * u, "l")
            d.text((text_x, m + int(44 * u)), self.label, font=font(int(16 * u), "medium"),
                   fill=(*mix(self.colours["text"], self.colours["accent"], 0.35), 255), anchor="lm")
            self._sprites[key] = (to_array(img), m)
        return self._sprites[key]

    def _label_width(self):
        u = self.u
        tag_w = sum(font(int(11 * u), "bold").getlength(c) + 2 * u for c in self.tag)
        return int(max(tag_w, font(int(16 * u), "medium").getlength(self.label)))

    def _dot(self, now):
        """Live dot with a soft ring that keeps pulsing outwards."""
        u = self.u
        size = int(30 * u)
        img = np.zeros((size, size, 4), np.uint8)
        c = size / 2
        yy, xx = np.mgrid[0:size, 0:size]
        dist = np.sqrt((xx - c + 0.5) ** 2 + (yy - c + 0.5) ** 2)
        p = (now * 0.8) % 1.0
        ring_r = (5 + 9 * ease_out_cubic(p)) * u
        ring = np.clip(1.6 * u - np.abs(dist - ring_r), 0, 1) * (1 - p) * 0.8
        core = np.clip(5 * u - dist + 0.5, 0, 1)
        alpha = np.maximum(core, ring)
        img[..., 0], img[..., 1], img[..., 2] = LIVE
        img[..., 3] = (alpha * 255).astype(np.uint8)
        return img

    @staticmethod
    def _clipped(frame, sprite, x, y, box, opacity):
        top, bottom = int(max(box[0] - y, 0)), int(min(box[1] - y, sprite.shape[0]))
        if bottom > top:
            blend(frame, sprite[top:bottom], x, y + top, opacity)

    def render(self, frame, now):
        level = self.fade.value(now)
        if level <= 0.002:
            return frame
        u = self.u
        digit_w = self._digit("8").shape[1]
        n_digits = max(1, len(self.digits))
        dots_w, gap = int(30 * u), int(10 * u)
        target = int(18 * u) + dots_w + gap + digit_w * n_digits + int(14 * u) + self._label_width() + int(18 * u)
        if self.count is None:
            target = int(18 * u) + dots_w + gap + digit_w + int(14 * u) + self._label_width() + int(18 * u)
        self._card_w = target if self._card_w is None else self._card_w + (target - self._card_w) * 0.2
        card, m = self._card(self._card_w)
        ch, cw = card.shape[:2]
        x, y = anchor_position(self.corner, self.W, self.H, cw - 2 * m, ch - 2 * m, margin=int(26 * u))
        p = ease_out_back(level, 1.4) if self.fade.on else level
        y += (1 - min(1.0, p)) * 24 * u * (1 if "bottom" in self.corner else -1)
        opacity = min(1.0, level * 1.4)
        blend(frame, card, x - m, y - m, opacity)

        # live dot
        blend(frame, self._dot(now), x + int(18 * u), y + (ch - 2 * m - int(30 * u)) / 2, opacity)

        # the number: each digit rolls up when it changes
        nx = x + int(18 * u) + dots_w + gap
        dy = y + (ch - 2 * m - int(48 * u)) / 2
        if self.count is None:
            blend(frame, self._digit("?"), nx, dy, opacity * 0.6)
        for i, (old, new, t) in enumerate(self.digits):
            q = (now - t) / ROLL
            if q >= 1:
                blend(frame, self._digit(new), nx + i * digit_w, dy, opacity)
                continue
            e = ease_out_cubic(max(q, 0))
            shift = 22 * u
            box = (dy + 4 * u, dy + int(48 * u) - 4 * u)        # digits stay inside the badge
            self._clipped(frame, self._digit(old), nx + i * digit_w, dy - e * shift, box, opacity * (1 - e))
            self._clipped(frame, self._digit(new), nx + i * digit_w, dy + (1 - e) * shift, box, opacity * e)

        # "+3" rising above the card when people join
        keep = []
        for text, t in self.joined:
            q = (now - t) / 1.8
            if q >= 1:
                continue
            keep.append((text, t))
            key = ("join", text)
            if key not in self._sprites:
                f = font(int(16 * u), "bold")
                w, h = int(f.getlength(text) + 22 * u), int(26 * u)
                img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                d = ImageDraw.Draw(img)
                d.rounded_rectangle((0, 0, w - 1, h - 1), h // 2, fill=(*LIVE, 235))
                d.text((w / 2, h / 2), text, font=f, fill=(*self.colours["deep"], 255), anchor="mm")
                self._sprites[key] = to_array(img)
            spr = self._sprites[key]
            rise = ease_out_cubic(q) * 40 * u
            fade = min(1.0, q * 5) * (1 - ease_in_cubic(max(0.0, (q - 0.6) / 0.4)))
            above = "bottom" in self.corner
            jy = (y - spr.shape[0] - 6 * u - rise) if above else (y + ch - 2 * m + 6 * u + rise)
            blend(frame, spr, nx + digit_w * n_digits - spr.shape[1] / 2, jy, opacity * fade)
        self.joined = keep
        return frame
