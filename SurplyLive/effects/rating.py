"""Rating scale: "How confident are you about AI at work, 1 to 10?" People type a number in the
Teams or Zoom chat. The average glides along a slider, with the spread of answers above it.

Ask it again later ("again"): the first round stays as a faint "Before" marker, and the change
is shown next to the new average (+2.1). The last round of each question is remembered in
ratings.json, so this also works after restarting SurplyLive.

Web addresses (Stream Deck):
  /effect/rating              show / hide
  /effect/rating?text=How%20energetic%20do%20you%20feel%3F   show with your own question
  /effect/rating/again        ask the same question again and compare with the round before
  /effect/rating/next         next question from config.yaml
  /effect/rating/reset        clear the answers (and the "Before" round)
  /effect/rating/vote?name=Ana&n=7   add an answer by hand (also handy for testing)
"""
import json
import math
import re

from effects._panel import SidePanel
from fx import HERE, blend, ease_out_back, ease_out_cubic, mix, rgb, to_array

SAVED = HERE / "ratings.json"
_NUMBER = re.compile(r"(?<![\d.,])(\d{1,2})(?:[.,](\d))?(?![\d])")
GREEN, CORAL = (62, 200, 120), (224, 122, 95)


class Rating(SidePanel):
    # what carries over when the Settings page changes this effect's settings
    keep_on_reload = ("ratings", "before", "round", "question", "q_index", "_saved")
    title = "Rating"
    label = "Rating"

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.questions = [str(q) for q in self.cfg.get("questions", ["How confident are you about AI at work?"])]
        self.q_index = 0
        self.question = self.questions[0] if self.questions else "How do you rate this?"
        self.low = int(self.cfg.get("min", 1))
        self.high = int(self.cfg.get("max", 10))
        self.low_label = str(self.cfg.get("low_label", "Not at all"))
        self.high_label = str(self.cfg.get("high_label", "Very"))
        self.prompt_text = str(self.cfg.get("prompt", "Type a number from {min} to {max} in the chat"))
        colours = self.cfg.get("scale_colours") or ["#E07A5F", "#E9C46A", "#3EC878"]
        self.scale_colours = [rgb(c) for c in colours]
        self.ratings = {}          # voter -> (value, time)
        self.before = None         # {"avg", "n"} of the round before
        self.round = 1
        self.shown_avg = None
        self._last = None
        self._load()

    # ---- remembering rounds --------------------------------------------------------
    def _load(self):
        try:
            self._saved = json.loads(SAVED.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._saved = {}
        self.before = self._saved.get(self.question)

    def _save_round(self):
        avg, n = self.average()
        if n:
            self._saved[self.question] = {"avg": round(avg, 2), "n": n}
            try:
                SAVED.write_text(json.dumps(self._saved, ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError:
                pass

    def average(self):
        values = [v for v, _t in self.ratings.values()]
        return (sum(values) / len(values), len(values)) if values else (None, 0)

    # ---- header ----------------------------------------------------------------------
    def card_texts(self):
        label = self.label + (f" · round {self.round}" if self.round > 1 or self.before else "")
        prompt = self.prompt_text.replace("{min}", str(self.low)).replace("{max}", str(self.high))
        return label, self.question, prompt

    def counter_texts(self):
        n = len(self.ratings)
        return str(n), "answer" if n == 1 else "answers"

    # ---- controls ----------------------------------------------------------------------
    def _new_question(self, text):
        if text and text != self.question:
            self._save_round()
            self.question = text
            self.ratings.clear()
            self.round = 1
            self.shown_avg = None
            self.before = self._saved.get(self.question)

    def press(self, now, options):
        if options.get("text"):
            self._new_question(str(options["text"]))
            if self.fade.on:
                return
        super().press(now, options)

    def set(self, on, now, options=None):
        if on and options and options.get("text"):
            self._new_question(str(options["text"]))
        super().set(on, now, options)

    def handle(self, action, now, options):
        if action == "chat":
            if self.fade.on:
                self._rate(str(options.get("voter") or options.get("name") or "?"), str(options.get("text") or ""), now)
        elif action == "vote":
            self._rate("hand:" + str(options.get("name") or len(self.ratings)), str(options.get("n") or ""), now)
        elif action == "again":                     # compare: this round becomes "Before"
            avg, n = self.average()
            if n:
                self._save_round()
                self.before = {"avg": round(avg, 2), "n": n}
                self.round += 1
            self.ratings.clear()
            self.shown_avg = None
        elif action == "question":                  # a scene's question (same one: keep the answers)
            self._new_question(str(options.get("text") or ""))
        elif action == "next":
            self._save_round()
            self.q_index = (self.q_index + 1) % max(1, len(self.questions))
            self._new_question(self.questions[self.q_index] if self.questions else self.question)
        elif action == "reset":
            self.ratings.clear()
            self.before = None
            self.round = 1
            self.shown_avg = None
            self._saved.pop(self.question, None)
            try:
                SAVED.write_text(json.dumps(self._saved, ensure_ascii=False, indent=1), encoding="utf-8")
            except OSError:
                pass

    def _rate(self, voter, text, now):
        if len(text.split()) > 6:
            return                                  # a long message is not a rating
        found = _NUMBER.search(text)
        if not found:
            return
        value = int(found.group(1)) + (int(found.group(2)) / 10 if found.group(2) else 0)
        if self.low <= value <= self.high:
            self.ratings[voter] = (value, now)

    def summary(self) -> dict:
        avg, n = self.average()
        dist = [0] * (self.high - self.low + 1)
        for v, _t in self.ratings.values():
            dist[min(len(dist) - 1, int(round(v)) - self.low)] += 1
        return {"on": self.fade.on, "question": self.question, "questions": self.questions,
                "average": None if avg is None else round(avg, 1), "answers": n, "round": self.round,
                "before": self.before, "min": self.low, "max": self.high, "spread": dist}

    # ---- drawing ------------------------------------------------------------------------
    def _scale_colour(self, t):
        cs = self.scale_colours
        t = min(max(t, 0.0), 1.0) * (len(cs) - 1)
        i = min(int(t), len(cs) - 2)
        return mix(cs[i], cs[i + 1], t - i)

    def _track(self, width, height):
        key = ("track", width, height)
        if key not in self._sprites:
            import numpy as np
            from PIL import Image, ImageDraw
            img = Image.new("RGBA", (width * 2, height * 2), (0, 0, 0, 0))
            grad = Image.new("RGBA", img.size)
            px = grad.load()
            for x in range(img.width):
                c = self._scale_colour(x / max(1, img.width - 1))
                for y in range(img.height):
                    px[x, y] = (*c, 255)
            mask = Image.new("L", img.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, img.width - 1, img.height - 1), img.height // 2, fill=255)
            img.paste(grad, (0, 0), mask)
            self._sprites[key] = to_array(img.resize((width, height), Image.LANCZOS))
        return self._sprites[key]

    def _knob(self, size, colour, hollow=False):
        key = ("knob", size, tuple(colour), hollow)
        if key not in self._sprites:
            from PIL import Image, ImageDraw, ImageFilter
            s = size * 2
            pad = s // 2
            img = Image.new("RGBA", (s + 2 * pad, s + 2 * pad), (0, 0, 0, 0))
            if not hollow:
                glow = Image.new("L", img.size, 0)
                ImageDraw.Draw(glow).ellipse((pad - 4, pad - 4, pad + s + 4, pad + s + 4), fill=150)
                layer = Image.new("RGBA", img.size, (*colour, 0))
                layer.putalpha(glow.filter(ImageFilter.GaussianBlur(s * 0.3)))
                img = Image.alpha_composite(img, layer)
            d = ImageDraw.Draw(img)
            if hollow:
                d.ellipse((pad, pad, pad + s, pad + s), fill=(*self.colours["deep"], 200),
                          outline=(*mix(self.colours["text"], self.colours["accent"], 0.4), 230), width=max(3, s // 10))
            else:
                d.ellipse((pad, pad, pad + s, pad + s), fill=(255, 255, 255, 255))
                inner = s // 4
                d.ellipse((pad + inner, pad + inner, pad + s - inner, pad + s - inner), fill=(*colour, 255))
            self._sprites[key] = to_array(img.resize((img.width // 2, img.height // 2), Image.LANCZOS))
        return self._sprites[key]

    def draw_content(self, frame, x0, y0, opacity, now):
        u, w = self.u, self.w
        dt = 0.0 if self._last is None else min(max(now - self._last, 0.0), 0.1)
        self._last = now
        avg, n = self.average()
        pad = int(46 * u)
        track_w, track_h = w - 2 * pad, int(16 * u)
        track_y = y0 + self.h - int(200 * u)
        tx = x0 + pad
        span = self.high - self.low

        def x_of(value):
            return tx + (value - self.low) / span * track_w

        # spread of answers: small bars above the track
        dist = self.summary()["spread"]
        most = max(dist) if any(dist) else 1
        col_w = track_w / (span + 1)
        for i, count in enumerate(dist):
            if not count:
                continue
            bh = int((count / most) * 230 * u)
            bar = self.rounded(max(4, int(col_w * 0.5)), max(4, bh), mix(self.colours["text"], self.colours["accent"], 0.4),
                               70, radius=4 * u)
            value = self.low + i
            blend(frame, bar, x_of(value) - bar.shape[1] / 2, track_y - int(24 * u) - bar.shape[0], opacity)
            num = self.text(str(count), 13 * u, "semibold", mix(self.colours["text"], self.colours["accent"], 0.5))
            blend(frame, num, x_of(value) - num.shape[1] / 2, track_y - int(28 * u) - bar.shape[0] - num.shape[0], opacity)

        # the track with numbers under it
        blend(frame, self._track(track_w, track_h), tx, track_y, opacity)
        for value in range(self.low, self.high + 1):
            lab = self.text(str(value), 15 * u, "semibold", mix(self.colours["text"], self.colours["accent"], 0.45))
            blend(frame, lab, x_of(value) - lab.shape[1] / 2, track_y + track_h + int(10 * u), opacity)
        lo = self.text(self.low_label.upper(), 12 * u, "bold", mix(self.colours["text"], self.colours["accent"], 0.55))
        hi = self.text(self.high_label.upper(), 12 * u, "bold", mix(self.colours["text"], self.colours["accent"], 0.55))
        blend(frame, lo, tx, track_y + track_h + int(40 * u), opacity * 0.8)
        blend(frame, hi, tx + track_w - hi.shape[1], track_y + track_h + int(40 * u), opacity * 0.8)

        # "Before" marker from the round before
        if self.before:
            bx = x_of(self.before["avg"])
            ghost = self._knob(int(26 * u), self.colours["accent"], hollow=True)
            blend(frame, ghost, bx - ghost.shape[1] / 2, track_y + track_h / 2 - ghost.shape[0] / 2, opacity * 0.9)
            tag = self.text(f"Before {self.before['avg']:.1f}", 13 * u, "bold",
                            mix(self.colours["text"], self.colours["accent"], 0.45))
            blend(frame, tag, bx - tag.shape[1] / 2, track_y + track_h + int(64 * u), opacity * 0.9)

        # the average: big number and a knob that glides along the track
        cy = y0 + self.header + int(60 * u)
        if avg is None:
            wait = self.text("Waiting for answers...", 24 * u, "medium", mix(self.colours["text"], self.colours["accent"], 0.5))
            breathe = 0.6 + 0.4 * (0.5 + 0.5 * math.sin(now * 2.2))
            blend(frame, wait, x0 + (w - wait.shape[1]) / 2, cy + int(40 * u), opacity * breathe)
            return
        k = 1 - math.exp(-5 * dt) if dt else 1.0
        self.shown_avg = avg if self.shown_avg is None else self.shown_avg + (avg - self.shown_avg) * k
        colour = self._scale_colour((self.shown_avg - self.low) / span)
        big = self.text(f"{self.shown_avg:.1f}", 130 * u, 700, self.colours["text"], display=True)
        bx = x0 + (w - big.shape[1]) / 2
        blend(frame, big, bx, cy, opacity)
        sub = self.text(f"AVERAGE OF {n} {'ANSWER' if n == 1 else 'ANSWERS'} · {self.low} TO {self.high}", 14 * u, "bold",
                        mix(self.colours["text"], self.colours["accent"], 0.5))
        blend(frame, sub, x0 + (w - sub.shape[1]) / 2, cy + big.shape[0] + int(4 * u), opacity)
        if self.before:
            delta = avg - self.before["avg"]
            text = f"{'+' if delta >= 0 else '−'}{abs(delta):.1f} since before"
            chip_colour = GREEN if delta >= 0.05 else CORAL if delta <= -0.05 else self.colours["accent"]
            label = self.text(text, 17 * u, "bold", self.colours["deep"])
            chip = self.rounded(label.shape[1] + int(22 * u), int(32 * u), chip_colour, 240)
            chx = x0 + (w - chip.shape[1]) / 2
            chy = cy + big.shape[0] + int(34 * u)
            blend(frame, chip, chx, chy, opacity)
            blend(frame, label, chx + int(11 * u), chy + (chip.shape[0] - label.shape[0]) / 2, opacity)
        knob = self._knob(int(30 * u), colour)
        kx = x_of(self.shown_avg)
        blend(frame, knob, kx - knob.shape[1] / 2, track_y + track_h / 2 - knob.shape[0] / 2, opacity)
