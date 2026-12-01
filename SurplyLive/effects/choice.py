"""Poll with answer options: a glass card beside you with your question and 2 to 8 options.
People answer in the chat with the number (1, 2, 3), the letter (A, B, C) or the option itself
("Goed"). Single choice: one answer per person, their last one counts. Multiple choice: everything
they name counts ("1 3", "A and C"), their last message counts.

Web addresses (Stream Deck):
  /effect/choice                 show / hide
  /effect/choice/close           close the poll (results stay) / open it again
  /effect/choice/reset           clear the answers
  /effect/choice/next            the next question from your settings, answers cleared
  /effect/choice/vote?name=Ana&answer=2    an answer by hand (handy for testing)
"""
import math
import re
import threading

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from effects.preshow import dfont
from fx import Effect, blend, ease_out_cubic, font, mix, rgb, to_array

TEAL = (63, 224, 208)
GOLD = (255, 200, 97)
LETTERS = "ABCDEFGH"


class Choice(Effect):
    keep_on_reload = ("q_index", "question", "options", "multi", "votes", "closed")
    title = "Poll (choices)"
    kind = "toggle"
    layer = 70

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.u = self.H / 720
        self.items = []
        for q in self.cfg.get("questions") or []:
            if isinstance(q, dict) and q.get("options"):
                self.items.append((str(q.get("question") or ""), [str(o) for o in q["options"]][:8], bool(q.get("multi"))))
        if not self.items:
            self.items = [("How do you use AI today?", ["Content creation", "Research & learning", "Automation"], False)]
        self.q_index = 0
        self.question, self.options, self.multi = self.items[0]
        self.prompt = str(self.cfg.get("prompt", "Type the number of your answer in the chat"))
        self.label = str(self.cfg.get("label", "Poll"))
        self.accent = rgb(self.cfg.get("accent_colour", "#3FE0D0"))
        self.camera_shift = float(self.cfg.get("camera_shift", 0.7))
        self.votes = {}            # voter -> (set of option numbers, time, name)
        self.closed = False
        self._shown = []           # eased percentages per option
        self._spr = {}
        self._last = None
        self._card = None          # (key, picture)
        self._busy = False

    # ---- controls ---------------------------------------------------------------------------------
    def set(self, on, now, options=None):
        options = options or {}
        if options.get("text") or options.get("options"):
            self.setup(options.get("text") or self.question, options.get("options") or self.options,
                       options.get("multi", self.multi))
        if on and not self.fade.on:
            self.closed = False
        self.fade.set(on, now)

    def setup(self, question, options, multi=False):
        options = [str(o).strip()[:60] for o in options if str(o).strip()][:8]
        if len(options) < 2:
            return
        if (question, options, bool(multi)) != (self.question, self.options, self.multi):
            self.question, self.options, self.multi = str(question)[:200], options, bool(multi)
            self.votes.clear()
            self.closed = False
            self._shown = []

    def handle(self, action, now, options):
        if action == "close":
            self.closed = not self.closed
        elif action == "reset":
            self.votes.clear()
            self.closed = False
        elif action == "next":
            self.q_index = (self.q_index + 1) % len(self.items)
            q, opts, multi = self.items[self.q_index]
            self.question, self.options, self.multi = q, opts, multi
            self.votes.clear()
            self.closed = False
            self._shown = []
        elif action == "setup":
            opts = options.get("options")
            if isinstance(opts, str):
                opts = [o for o in opts.split("|")]
            self.setup(options.get("text") or self.question, opts or self.options,
                       str(options.get("multi", self.multi)).lower() in ("1", "true", "yes"))
        elif action == "vote":
            self._answer(options.get("name", "Guest"), str(options.get("answer", "")), options.get("voter"), now)
        elif action == "chat":
            self._answer(options.get("name", "Guest"), options.get("text", ""), options.get("voter"), now)

    def parse(self, text: str):
        """The option numbers (1-based) a message names, or an empty set."""
        t = " ".join(str(text or "").lower().split())
        if not t or len(t) > 80:
            return set()
        n = len(self.options)
        found = []
        for i, opt in enumerate(self.options, 1):               # the option itself: "goed", "zeer goed"
            o = opt.lower().strip()
            if o and re.search(r"(?<![\w])" + re.escape(o) + r"(?![\w])", t):
                found.append((t.find(o), i, len(o)))
        if found:                                              # "zeer goed" also contains "goed": keep the longest
            found.sort(key=lambda f: (-f[2], f[0]))
            picked, spans = [], []
            for pos, i, ln in found:
                if all(pos >= e or pos + ln <= b for b, e in spans):
                    picked.append((pos, i))
                    spans.append((pos, pos + ln))
            return {i for _p, i in sorted(picked)}
        tokens = re.findall(r"\b(\d{1,2}|[a-h])\b", t)
        words = re.findall(r"[^\W\d_]+", t)
        if len(words) > 6:
            return set()
        picked = []
        for tok in tokens:
            i = int(tok) if tok.isdigit() else LETTERS.lower().index(tok) + 1
            if 1 <= i <= n and i not in picked:
                if not tok.isdigit() and len([w for w in words if len(w) > 1]) > 2:
                    continue                                   # an 'a' in a sentence is not option A
                picked.append(i)
        return set(picked)

    def _answer(self, name, text, voter, now):
        if not self.fade.on or self.closed:
            return
        picked = self.parse(text)
        if not picked:
            return
        if not self.multi:
            picked = {sorted(picked)[0]}
        name = " ".join(str(name).split())[:40] or "Guest"
        voter = " ".join(str(voter or name).split())
        self.votes[voter] = (picked, now, name)

    def counts(self):
        c = [0] * len(self.options)
        for picked, _t, _n in self.votes.values():
            for i in picked:
                if 1 <= i <= len(c):
                    c[i - 1] += 1
        return c

    def summary(self) -> dict:
        c = self.counts()
        voters = len(self.votes)
        top = max(c) if c else 0
        return {"on": self.fade.on, "question": self.question, "multi": self.multi, "closed": self.closed,
                "voters": voters, "options": [{"text": o, "count": n, "pct": round(100 * n / voters) if voters else 0,
                                               "lead": n == top and n > 0} for o, n in zip(self.options, c)],
                "questions": [q for q, _o, _m in self.items]}

    # ---- the card --------------------------------------------------------------------------------------
    def _geometry(self):
        u = self.u
        w = int(430 * u)
        pill_h, gap = int(42 * u), int(9 * u)
        return w, pill_h, gap

    def _build(self, key):
        """The card without the moving parts (made in the background)."""
        try:
            u = self.u
            w, pill_h, gap = self._geometry()
            s = 2
            pad = int(26 * u)
            fq = dfont(int(30 * u), 700)
            lines, line = [], ""
            for word in self.question.split():
                trial = (line + " " + word).strip()
                if fq.getlength(trial) <= w - 2 * pad or not line:
                    line = trial
                else:
                    lines.append(line)
                    line = word
            lines.append(line)
            lines = lines[:3]
            lh = int(36 * u)
            top = pad + int(34 * u)
            q_h = lh * len(lines)
            opts_y = top + q_h + int(16 * u)
            h = opts_y + len(self.options) * (pill_h + gap) - gap + pad + int(26 * u)
            m = int(56 * u)
            W, H = (w + 2 * m) * s, (h + 2 * m) * s
            img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(glow).rounded_rectangle((m * s, m * s, (m + w) * s, (m + h) * s), 24 * u * s,
                                                   outline=(*self.accent, 170), width=int(8 * u * s))
            img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(14 * u * s)))
            sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle((m * s, (m + 10 * u) * s, (m + w) * s, (m + h + 10 * u) * s), 24 * u * s,
                                                 fill=(0, 0, 0, 110))
            img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(18 * u * s)))
            body = Image.new("RGBA", img.size, (0, 0, 0, 0))
            bd = ImageDraw.Draw(body)
            deep = self.colours.get("deep", (6, 30, 54))
            bd.rounded_rectangle((m * s, m * s, (m + w) * s, (m + h) * s), 24 * u * s, fill=(*mix(deep, self.accent, 0.12), 214),
                                 outline=(*self.accent, 235), width=int(2.2 * u * s))
            img = Image.alpha_composite(img, body)
            # a soft light wave in the bottom corner
            wave = Image.new("RGBA", img.size, (0, 0, 0, 0))
            wd = ImageDraw.Draw(wave)
            for k in range(3):
                wd.arc(((m + w * 0.35) * s, (m + h - 70 * u + k * 9 * u) * s, (m + w * 1.6) * s, (m + h + 120 * u) * s),
                       185, 265, fill=(*self.accent, 110 - 30 * k), width=int(3 * u * s))
            mask = Image.new("L", img.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle((m * s, m * s, (m + w) * s, (m + h) * s), 24 * u * s, fill=255)
            wave.putalpha(Image.fromarray(np.minimum(np.asarray(wave.getchannel("A")), np.asarray(mask))))
            img = Image.alpha_composite(img, wave.filter(ImageFilter.GaussianBlur(2 * s)))
            img = img.resize((w + 2 * m, h + 2 * m), Image.LANCZOS)
            d = ImageDraw.Draw(img)
            x0, y0 = m + pad, m + pad
            for i, hgt in enumerate((7, 12, 9)):                 # the little bar chart
                bx = x0 + i * 6 * u
                d.rounded_rectangle((bx, y0 + 16 * u - hgt * u, bx + 3.6 * u, y0 + 16 * u), 1.5 * u, fill=(*self.accent, 255))
            label = self.label.upper()
            fl = font(int(13 * u), "bold")
            x = x0 + 24 * u
            for ch in label:                                     # letter-spaced
                d.text((x, y0 + 9 * u), ch, font=fl, fill=(*self.accent, 255), anchor="lm")
                x += fl.getlength(ch) + 2.2 * u
            for i, ln in enumerate(lines):
                d.text((x0, m + top + i * lh), ln, font=fq, fill=(255, 255, 255, 255))
            fo = font(int(16 * u), "semibold")
            pills = []
            for i, opt in enumerate(self.options):
                py = m + opts_y + i * (pill_h + gap)
                px0, px1 = m + pad, m + w - pad
                d.rounded_rectangle((px0, py, px1, py + pill_h), pill_h / 2, fill=(*deep, 150),
                                    outline=(255, 255, 255, 60), width=max(1, int(1.2 * u)))
                cx, cy = px0 + 22 * u, py + pill_h / 2
                # the radio and the text: a picture of their own, drawn over the coloured share
                text = opt
                while fo.getlength(text) > (px1 - px0) - 110 * u and len(text) > 4:
                    text = text[:-2] + "…"
                lw, lh2 = int(fo.getlength(text) + 50 * u), int(pill_h)
                lab = Image.new("RGBA", (lw, lh2), (0, 0, 0, 0))
                ld = ImageDraw.Draw(lab)
                ld.ellipse((14 * u, lh2 / 2 - 8 * u, 30 * u, lh2 / 2 + 8 * u), outline=(255, 255, 255, 210), width=max(1, int(1.6 * u)))
                ld.text((40 * u, lh2 / 2), text, font=fo, fill=(255, 255, 255, 245), anchor="lm")
                pills.append((px0, py, px1, py + pill_h, cx, cy, to_array(lab)))
            hint = self.prompt
            d.text((m + pad, m + h - pad + 2 * u), hint, font=font(int(12 * u), "semibold"), fill=(201, 214, 227, 220), anchor="ld")
            self._card = (key, to_array(img), m, pills, h)
        finally:
            self._busy = False

    def shift_px(self, now):
        """The card sits beside you: how far the camera picture moves aside (done by the effects
        manager before anything is drawn, so the logo and other overlays stay where they are)."""
        level = self.fade.value(now)
        card_left = self.W - int(56 * self.u) - self._geometry()[0]
        return int(max(0.0, self.W / 2 - card_left / 2) * self.camera_shift * ease_out_cubic(level))

    # ---- drawing -------------------------------------------------------------------------------------
    def active(self, now):
        return self.fade.visible(now)

    def render(self, frame, now):
        level = self.fade.value(now)
        if level <= 0.002:
            self._last = now
            return frame
        dt = 0.0 if self._last is None else min(max(now - self._last, 0.0), 0.1)
        self._last = now
        u, W, H = self.u, self.W, self.H
        key = (self.question, tuple(self.options), self.label, self.prompt, self.accent)
        if (self._card is None or self._card[0] != key) and not self._busy:
            self._busy = True
            threading.Thread(target=self._build, args=(key,), daemon=True).start()
        if self._card is None:
            return frame
        _k, card, m, pills, h = self._card
        w = self._geometry()[0]
        card_left = W - int(56 * u) - w
        op = min(1.0, level * 1.3)
        x = card_left + (1 - ease_out_cubic(level)) * 80 * u - m
        y = (H - h) / 2 - m
        blend(frame, card, x, y, op)
        # the answers: each option fills up with its share; the leader glows
        c = self.counts()
        voters = max(1, len(self.votes))
        target = [n / voters for n in c]
        if len(self._shown) != len(target):
            self._shown = [0.0] * len(target)
        k = 1 - math.exp(-6 * dt) if dt else 0
        self._shown = [a + (b - a) * k for a, b in zip(self._shown, target)]
        top = max(c) if c and max(c) > 0 else None
        for i, (px0, py, px1, py1, cx, cy, lab) in enumerate(pills):
            X0, Y0, X1, Y1 = int(x + px0), int(y + py), int(x + px1), int(y + py1)
            lead = top is not None and c[i] == top
            frac = self._shown[i]
            if frac > 0.004 and 0 <= Y0 and Y1 <= H and 0 <= X0 and X1 <= W:
                region = frame[Y0:Y1, X0:X1]
                fill_w = max(int((X1 - X0) * frac), Y1 - Y0)
                mask = np.zeros(region.shape[:2], np.uint8)
                r = (Y1 - Y0) // 2
                cv2.rectangle(mask, (r, 0), (max(r, fill_w - r), Y1 - Y0 - 1), 255, -1)
                cv2.circle(mask, (r, r), r, 255, -1, cv2.LINE_AA)
                cv2.circle(mask, (max(r, fill_w - r), r), r, 255, -1, cv2.LINE_AA)
                col = np.array(GOLD if (self.closed and lead) else self.accent, np.float32)
                a = (mask.astype(np.float32) / 255 * (0.55 if lead else 0.32) * op)[..., None]
                region[:] = (region * (1 - a) + col * a).astype(np.uint8)
            blend(frame, lab, X0 + 2 * u, Y0, op)          # radio centre at X0 + 24u
            if lead:
                ring = GOLD if self.closed else self.accent
                cv2.ellipse(frame, (int(X0 + 24 * u), int(y + cy)), (int(5 * u), int(5 * u)), 0, 0, 360, ring, -1, cv2.LINE_AA)
                r2, th = (Y1 - Y0) // 2, max(1, int(2 * u))
                cv2.line(frame, (X0 + r2, Y0), (X1 - r2, Y0), ring, th, cv2.LINE_AA)
                cv2.line(frame, (X0 + r2, Y1), (X1 - r2, Y1), ring, th, cv2.LINE_AA)
                cv2.ellipse(frame, (X0 + r2, Y0 + r2), (r2, r2), 0, 90, 270, ring, th, cv2.LINE_AA)
                cv2.ellipse(frame, (X1 - r2, Y0 + r2), (r2, r2), 0, -90, 90, ring, th, cv2.LINE_AA)
            if len(self.votes):
                pct = round(100 * c[i] / len(self.votes))
                t = self._text(f"{pct}%", 15 * u)
                blend(frame, t, X1 - 16 * u - t.shape[1], (Y0 + Y1) / 2 - t.shape[0] / 2, op)
        foot = f"{len(self.votes)} {'answer' if len(self.votes) == 1 else 'answers'}" + ("  ·  closed" if self.closed else "")
        t = self._text(foot, 12 * u, (201, 214, 227))
        blend(frame, t, x + m + w - 26 * u - t.shape[1], y + m + h - 26 * u - t.shape[0] + 4 * u, op)
        return frame

    def _text(self, text, size, colour=(255, 255, 255)):
        key = (text, int(size), colour)
        if key not in self._spr:
            if len(self._spr) > 300:
                self._spr.clear()
            f = font(int(size), "bold")
            l, t, r, b = f.getbbox(text)
            img = Image.new("RGBA", (r - l + 4, b - t + 4), (0, 0, 0, 0))
            ImageDraw.Draw(img).text((2 - l, 2 - t), text, font=f, fill=(*colour, 255))
            self._spr[key] = to_array(img)
        return self._spr[key]
