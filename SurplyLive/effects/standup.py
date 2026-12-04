"""The stand-up deck: the people of the active sprint as a small deck of face-down cards in the
corner. On Spin the deck shuffles, one card flies out and flips over: the name. Then it flips once
more and grows into the story card, beside you, with what that person works on (written by you
before the session in the Sprints panel). Your face stays free: everything happens on the right.

No Jira and no points: a stand-up, not a score. Whoever had a turn leaves the deck; Everyone back
puts them all in again.

Web addresses (Stream Deck):
  /effect/standup            show / hide the deck
  /effect/standup/spin       shuffle and draw the next person (shows the deck first when hidden)
  /effect/standup/reset      everyone back in the deck
"""
import math
import random
import re
import threading

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from effects._glass import accent_of, draw_label, glass_frame, glass_pill
from effects.preshow import dfont
from effects.wheel import clean, name_key
from fx import Effect, blend, ease_in_out_cubic, ease_out_back, ease_out_cubic, font, mix, to_array

KEY = re.compile(r"^([A-Z][A-Z0-9]{1,9}-\d{1,6})[\s:.\-–]*(.*)$")

# the moments after Spin, in seconds
SHUFFLE, FLY, FLIP1, HOLD, FLIP2 = 1.7, 0.7, 0.5, 1.6, 0.75
T_FLY = SHUFFLE
T_FLIP1 = T_FLY + FLY
T_HOLD = T_FLIP1 + FLIP1
T_FLIP2 = T_HOLD + HOLD
T_DONE = T_FLIP2 + FLIP2
AWAY = 0.45                      # the previous story card leaves


def _wrap(text, f, width, lines=2):
    words, out, line = text.split(), [], ""
    for word in words:
        trial = (line + " " + word).strip()
        if f.getlength(trial) <= width or not line:
            line = trial
        else:
            out.append(line)
            line = word
    if line:
        out.append(line)
    if len(out) > lines:
        out = out[:lines]
        while out[-1] and f.getlength(out[-1] + "…") > width:
            out[-1] = out[-1][:-1]
        out[-1] = out[-1].rstrip() + "…"
    return out


class Standup(Effect):
    keep_on_reload = ("team", "cards", "order", "removed", "winner", "winners")
    title = "Stand-up deck"
    kind = "toggle"
    layer = 73

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.fade.seconds_in = self.cfg.get("fade_in", 0.6)
        self.fade.seconds_out = self.cfg.get("fade_out", 0.5)
        self.u = u = self.H / 720
        self.glass = accent_of(self.cfg)
        self.question = str(self.cfg.get("question") or "Who's next?")
        self.team = {}            # key -> first name, the active sprint's team
        self.cards = {}           # key -> {"items": [...], "note": "..."}
        self.order = []           # keys in your order
        self.removed = set()      # had a turn
        self.winner = None        # key on the story card now
        self.winners = []
        self._draw = None         # {"t0", "key", "prev"}: a draw in progress
        self._done_at = None
        self._sprites = {}        # ("name"|"story", key) -> RGBA array
        self._static = {}
        self._lock = threading.Lock()
        self._version = 0
        # sizes (720p units)
        self.back_w, self.back_h = int(160 * u), int(224 * u)
        self.name_w, self.name_h = int(230 * u), int(322 * u)
        self.story_w = int(min(self.W * 0.36, 460 * u))
        self.deck_x, self.deck_y = self.W - 180 * u, self.H - 150 * u     # centre of the deck

    # ---- who is in the deck
    def everyone(self) -> dict:
        return dict(self.team)

    def eligible(self) -> list:
        return [k for k in self.order if k not in self.removed]

    # ---- controls
    def set(self, on, now, options=None):
        if on and not self.fade.on:
            threading.Thread(target=self._warm, daemon=True).start()
        self.fade.set(on, now)

    def handle(self, action, now, options):
        options = options or {}
        if action == "team":                  # the controller hands over the active sprint's team
            team, cards, order = {}, {}, []
            for p in options.get("people") or []:
                name = clean(p.get("name", ""))
                if name:
                    k = name_key(name)
                    team[k] = name
                    cards[k] = {"items": [str(x) for x in (p.get("items") or []) if str(x).strip()][:3],
                                "note": str(p.get("note") or "")}
                    order.append(k)
            if team != self.team or cards != self.cards:
                with self._lock:
                    self._sprites = {k: v for k, v in self._sprites.items()
                                     if k[1] in team and team[k[1]] == self.team.get(k[1]) and cards[k[1]] == self.cards.get(k[1])}
                    self._version += 1
            self.team, self.cards, self.order = team, cards, order
            self.removed &= set(team)
            if self.winner not in team:
                self.winner = None
            if self.fade.on:
                threading.Thread(target=self._warm, daemon=True).start()
        elif action == "spin":
            if not self.fade.on:
                self.set(True, now)
                self._spin_after = now + self.fade.seconds_in * 0.8
            else:
                self._start(now)
        elif action == "reset":
            self.removed.clear()
            self.winner = None
            self._done_at = None
        elif action == "question":
            self.question = str(options.get("text") or self.question)[:120]

    _spin_after = None

    def _start(self, now):
        if self._draw is not None:
            return
        pool = self.eligible()
        if not pool:
            return
        key = random.choice(pool)
        self._draw = {"t0": now, "key": key, "prev": self.winner if self._done_at else None,
                      "seed": random.random() * 10}
        self.winner = None
        self._done_at = None
        threading.Thread(target=self._sprite, args=("name", key), daemon=True).start()
        threading.Thread(target=self._sprite, args=("story", key), daemon=True).start()

    def summary(self) -> dict:
        return {"on": self.fade.on, "spinning": self._draw is not None, "count": len(self.eligible()),
                "team": len(self.team), "winner": self.team.get(self.winner) if self.winner else None,
                "winners": list(self.winners)}

    # ---- pictures (made in the background)
    def _warm(self):
        try:
            self._back()
            self._tag(self._tag_text())
            for k in list(self.order):
                self._sprite("name", k)
                self._sprite("story", k)
        except Exception:  # noqa: BLE001 - only a head start
            pass

    def _sprite(self, kind, key):
        with self._lock:
            if (kind, key) in self._sprites:
                return self._sprites[(kind, key)]
            version = self._version
        img = self._name_face(key) if kind == "name" else self._story_face(key)
        with self._lock:
            if version == self._version:
                self._sprites[(kind, key)] = img
        return img

    def _palette(self):
        c = self.colours
        return c.get("primary", (10, 58, 102)), c.get("deep", (6, 30, 54)), self.glass

    def _back(self):
        """The back of a card: deep blue, a thin inner frame and a question mark."""
        if "back" in self._static:
            return self._static["back"]
        u, s = self.u, 2
        primary, deep, accent = self._palette()
        w, h, pad = self.back_w, self.back_h, int(10 * u)
        W, H = (w + 2 * pad) * s, (h + 2 * pad) * s
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((pad * s, (pad + 4 * u) * s, (pad + w) * s, (pad + h + 4 * u) * s), 14 * u * s, fill=(0, 0, 0, 110))
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(6 * u * s)))
        d = ImageDraw.Draw(img)
        x0, y0, x1, y1 = pad * s, pad * s, (pad + w) * s, (pad + h) * s
        d.rounded_rectangle((x0, y0, x1, y1), 18 * u * s, fill=(*mix(deep, primary, 0.6), 255), outline=(*accent, 255), width=int(2 * u * s))
        d.rounded_rectangle((x0 + 12 * u * s, y0 + 12 * u * s, x1 - 12 * u * s, y1 - 12 * u * s), 11 * u * s, outline=(*accent, 120), width=int(1.5 * u * s))
        for i in range(-10, 14):                     # a light diagonal pattern
            xa = x0 + i * 16 * u * s
            d.line((xa, y1 - 12 * u * s, xa + (h - 24 * u) * s * 0.5, y0 + 12 * u * s), fill=(*accent, 22), width=int(2 * u * s))
        d.text(((x0 + x1) / 2, (y0 + y1) / 2), "?", font=dfont(int(78 * u * s), 700), fill=(*accent, 235), anchor="mm")
        img = img.resize((W // s, H // s), Image.LANCZOS)
        self._static["back"] = to_array(img)
        return self._static["back"]

    def _name_face(self, key):
        """The front after the first flip: the name, big, like a playing card."""
        u, s = self.u, 2
        primary, deep, accent = self._palette()
        name = self.team.get(key, "")
        w, h, pad = self.name_w, self.name_h, int(14 * u)
        W, H = (w + 2 * pad) * s, (h + 2 * pad) * s
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle((pad * s, (pad + 6 * u) * s, (pad + w) * s, (pad + h + 6 * u) * s), 20 * u * s, fill=(0, 0, 0, 120))
        img.alpha_composite(sh.filter(ImageFilter.GaussianBlur(9 * u * s)))
        d = ImageDraw.Draw(img)
        x0, y0, x1, y1 = pad * s, pad * s, (pad + w) * s, (pad + h) * s
        d.rounded_rectangle((x0, y0, x1, y1), 20 * u * s, fill=(*deep, 250), outline=(*accent, 255), width=int(3 * u * s))
        d.rounded_rectangle((x0 + 12 * u * s, y0 + 12 * u * s, x1 - 12 * u * s, y1 - 12 * u * s), 12 * u * s, outline=(*accent, 110), width=int(1.5 * u * s))
        initial = name[:1].upper()
        fi = dfont(int(30 * u * s), 700)
        d.text((x0 + 26 * u * s, y0 + 22 * u * s), initial, font=fi, fill=(*accent, 255), anchor="lt")
        d.text((x1 - 26 * u * s, y1 - 22 * u * s), initial, font=fi, fill=(*accent, 255), anchor="rs")
        size = 60
        while size > 26 and dfont(int(size * u * s), 700).getlength(name) > (w - 44 * u) * s:
            size -= 2
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        lab = "YOU'RE UP"
        fl = font(int(14 * u * s), "bold")
        d.text((cx, cy - 52 * u * s), lab, font=fl, fill=(*accent, 255), anchor="mm")
        d.text((cx, cy + 4 * u * s), name, font=dfont(int(size * u * s), 700), fill=(255, 255, 255, 255), anchor="mm")
        d.rounded_rectangle((cx - 26 * u * s, cy + 50 * u * s, cx + 26 * u * s, cy + 54 * u * s), 2 * u * s, fill=(*accent, 255))
        img = img.resize((W // s, H // s), Image.LANCZOS)
        return to_array(img)

    def _story_face(self, key):
        """The front after the second flip: the story card, with what this person works on."""
        u = self.u
        primary, deep, accent = self._palette()
        name = self.team.get(key, "")
        data = self.cards.get(key) or {}
        items, note = [x for x in data.get("items") or [] if x], data.get("note") or ""
        white = (255, 255, 255, 255)
        soft = (*mix((255, 255, 255), accent, 0.25), 255)
        w, pad = self.story_w, int(30 * u)
        fname, ftext, fsmall = dfont(int(40 * u), 700), font(int(21 * u), "medium"), font(int(14 * u), "bold")
        text_w = w - 2 * pad - 50 * u
        rows = []
        for i, item in enumerate(items):
            m = KEY.match(item)
            chip, text = (m.group(1), m.group(2) or m.group(1)) if m else ("", item)
            chip_w = (fsmall.getlength(chip) + 20 * u) if chip else 0
            rows.append((i, chip, chip_w, _wrap(text, ftext, text_w - (chip_w + 10 * u if chip else 0), 2)))
        line_h = 29 * u
        h = pad + 24 * u + 52 * u + 12 * u
        h += sum(max(1, len(r[3])) * line_h + 14 * u for r in rows) if rows else 40 * u
        note_lines = _wrap(note, ftext, w - 2 * pad - 24 * u) if note else []
        if note_lines:
            h += 8 * u + 30 * u + len(note_lines) * line_h + 12 * u
        h = int(h + pad - 10 * u)
        img, mg = glass_frame(w, h, u, deep, accent, radius=24 * u, body_alpha=242)
        d = ImageDraw.Draw(img)
        x0, y = mg + pad, mg + pad
        draw_label(d, x0, y + 8 * u, "WORKING ON", u, accent)
        y += 22 * u
        d.text((x0, y), name, font=fname, fill=white, anchor="lt")
        y += 52 * u + 12 * u
        if not rows:
            d.text((x0, y + 4 * u), "Nothing written down yet. Tell us!", font=ftext, fill=soft, anchor="lt")
        for i, chip, chip_w, lines in rows:
            cy = y + line_h / 2
            d.ellipse((x0, cy - 15 * u, x0 + 30 * u, cy + 15 * u), fill=(*mix(primary, accent, 0.45), 255))
            d.text((x0 + 15 * u, cy + 1 * u), str(i + 1), font=font(int(15 * u), "bold"), fill=white, anchor="mm")
            tx = x0 + 44 * u
            if chip:
                d.rounded_rectangle((tx, cy - 13 * u, tx + chip_w, cy + 13 * u), 13 * u, fill=(*mix(deep, accent, 0.55), 255))
                d.text((tx + chip_w / 2, cy + 1 * u), chip, font=fsmall, fill=white, anchor="mm")
                tx += chip_w + 10 * u
            for j, line in enumerate(lines):
                d.text((tx, y + j * line_h + line_h / 2), line, font=ftext, fill=white, anchor="lm")
            y += max(1, len(lines)) * line_h + 14 * u
        if note_lines:
            y += 2 * u
            amber = (255, 196, 77)
            box_h = 28 * u + len(note_lines) * line_h + 8 * u
            d.rounded_rectangle((x0 - 8 * u, y, mg + w - pad + 8 * u, y + box_h), 14 * u, fill=(*mix(deep, amber, 0.18), 255))
            draw_label(d, x0 + 6 * u, y + 18 * u, "NEEDS HELP WITH", u, amber)
            for j, line in enumerate(note_lines):
                d.text((x0 + 6 * u, y + 30 * u + j * line_h + line_h / 2), line, font=ftext, fill=white, anchor="lm")
        arr = to_array(img)
        max_h = self.H - 120 * u
        if arr.shape[0] > max_h:
            f = max_h / arr.shape[0]
            arr = cv2.resize(arr, (max(2, int(arr.shape[1] * f)), int(max_h)), interpolation=cv2.INTER_AREA)
        return arr

    def _tag_text(self):
        count = len(self.eligible())
        if not self.team:
            return "STAND-UP  ·  ADD THE TEAM IN THE SPRINTS PANEL"
        if not count and self._draw is None:
            return "STAND-UP  ·  EVERYONE HAD A TURN"
        return f"{self.question.upper()}  ·  {count} TO GO"

    def _tag(self, text):
        key = ("tag", text)
        if key not in self._static:
            if len(self._static) > 30:
                self._static = {k: v for k, v in self._static.items() if k == "back"}
            self._static[key] = to_array(glass_pill(text, 13 * self.u, self.u, self.colours.get("deep", (6, 30, 54)),
                                                    self.glass, dot=self.glass))
        return self._static[key]

    # ---- drawing
    def active(self, now):
        return self.fade.visible(now)

    @staticmethod
    def _place(frame, sprite, cx, cy, angle=0.0, sx=1.0, sy=1.0, opacity=1.0):
        """Draw a sprite centred at (cx, cy), turned by angle (degrees) and scaled by sx, sy
        (sx near 0 is the card seen edge-on during a flip)."""
        h, w = sprite.shape[:2]
        sx, sy = max(0.02, sx), max(0.02, sy)
        if abs(angle) < 0.3:
            tw, th = max(2, int(w * sx)), max(2, int(h * sy))
            img = sprite if (tw, th) == (w, h) else cv2.resize(sprite, (tw, th), interpolation=cv2.INTER_LINEAR)
            blend(frame, img, cx - tw / 2, cy - th / 2, opacity)
            return
        a = math.radians(angle)
        cos, sin = math.cos(a), math.sin(a)
        bw = int(abs(w * sx * cos) + abs(h * sy * sin)) + 4
        bh = int(abs(w * sx * sin) + abs(h * sy * cos)) + 4
        M = np.array([[sx * cos, -sy * sin, 0], [sx * sin, sy * cos, 0]], np.float32)
        M[0, 2] = bw / 2 - (M[0, 0] * w / 2 + M[0, 1] * h / 2)
        M[1, 2] = bh / 2 - (M[1, 0] * w / 2 + M[1, 1] * h / 2)
        img = cv2.warpAffine(sprite, M, (bw, bh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
        blend(frame, img, cx - bw / 2, cy - bh / 2, opacity)

    def _fan(self, n):
        """Resting places of the cards in the deck: a small fan."""
        u = self.u
        out = []
        for i in range(n):
            f = (i - (n - 1) / 2)
            out.append((self.deck_x + f * 20 * u, self.deck_y + abs(f) * 6 * u, f * 7.0))
        return out

    def render(self, frame, now):
        level = self.fade.value(now)
        if level <= 0.002:
            return frame
        u, W, H = self.u, self.W, self.H
        alpha = min(1.0, level * 1.4)
        rise = ease_out_cubic(level)
        drop = (1 - rise) * 260 * u                      # the deck slides up from below
        if self._spin_after is not None and now >= self._spin_after:
            self._spin_after = None
            self._start(now)
        back = self._back()
        story_cx = W - 30 * u - self.story_w / 2
        story_cy = H / 2 - 40 * u
        dr = self._draw
        t = now - dr["t0"] if dr else None
        # the deck sinks half out of view while a card is out (room for the cards), and rises to shuffle
        if dr:
            if t < 0.35:
                sink = (1 - ease_out_cubic(t / 0.35)) if dr.get("prev") else 0.0
            elif t < T_FLY + 0.25:
                sink = 0.0
            else:
                sink = ease_in_out_cubic(min(1.0, (t - T_FLY - 0.25) / 0.6))
        else:
            sink = 1.0 if (self.winner and self._done_at) else 0.0
        sink_px = sink * self.back_h * 0.55
        # the previous story card leaves to the right
        if dr and dr.get("prev") and t < AWAY:
            sp = self._sprites.get(("story", dr["prev"]))
            if sp is not None:
                k = ease_in_out_cubic(t / AWAY)
                self._place(frame, sp, story_cx + k * (W - story_cx + sp.shape[1]), story_cy, 8 * k, opacity=alpha * (1 - k * 0.6))
        # the deck
        pool = self.eligible()
        in_deck = len(pool) if not dr else len(pool) - (1 if t >= T_FLY else 0)
        shown = min(7, max(0, in_deck))
        places = self._fan(shown)
        for i, (x, y, ang) in enumerate(places):
            if dr and t < SHUFFLE:                       # riffle: the halves slide apart and back, twice
                p = t / SHUFFLE
                side = -1 if i % 2 == 0 else 1
                wave = math.sin(p * math.pi * 4 + i * 0.6) * (1 - abs(2 * p - 1) ** 3)
                x += side * wave * 56 * u
                y -= abs(wave) * 16 * u
                ang += side * wave * 10
            else:
                ang += math.sin(now * 1.4 + i) * 0.8     # a calm breath while waiting
            self._place(frame, back, x, y + drop + sink_px, ang, opacity=alpha)
        # the drawn card
        if dr:
            key = dr["key"]
            name_sp = self._sprites.get(("name", key))
            story_sp = self._sprites.get(("story", key))
            top = places[-1] if places else (self.deck_x, self.deck_y, 0)
            bw, bh = back.shape[1], back.shape[0]
            ncx, ncy = story_cx, H / 2 - 40 * u
            if T_FLY <= t < T_FLIP1:                     # flies out of the deck, growing
                k = ease_in_out_cubic((t - T_FLY) / FLY)
                arc = math.sin(k * math.pi) * 70 * u
                x = top[0] + (ncx - top[0]) * k
                y = top[1] + drop + (ncy - top[1] - drop) * k - arc
                grow = 1 + ((self.name_w / self.back_w) - 1) * k
                self._place(frame, back, x, y, top[2] * (1 - k) - 14 * math.sin(k * math.pi), grow, grow, alpha)
            elif T_FLIP1 <= t < T_HOLD:                  # first flip: back, edge, name
                k = (t - T_FLIP1) / FLIP1
                grow = self.name_w / self.back_w
                if k < 0.5 or name_sp is None:
                    self._place(frame, back, ncx, ncy, 0, grow * math.cos(k * math.pi), grow * (1 + 0.06 * math.sin(k * math.pi)), alpha)
                else:
                    self._place(frame, name_sp, ncx, ncy, 0, -math.cos(k * math.pi), 1 + 0.06 * math.sin(k * math.pi), alpha)
            elif T_HOLD <= t < T_FLIP2 and name_sp is not None:   # the name, with a little bounce
                k = min(1.0, (t - T_HOLD) / 0.4)
                self._place(frame, name_sp, ncx, ncy, 0, 1, 1, alpha) if k >= 1 else \
                    self._place(frame, name_sp, ncx, ncy, 0, 0.96 + 0.04 * ease_out_back(k), 0.96 + 0.04 * ease_out_back(k), alpha)
            elif t >= T_FLIP2:                           # second flip, growing into the story card
                k = min(1.0, (t - T_FLIP2) / FLIP2)
                if story_sp is not None and name_sp is not None:
                    e = ease_in_out_cubic(k)
                    x, y = ncx + (story_cx - ncx) * e, ncy + (story_cy - ncy) * e
                    if k < 0.5:
                        sw = 1 + (story_sp.shape[1] / name_sp.shape[1] - 1) * e
                        sh = 1 + (story_sp.shape[0] / name_sp.shape[0] - 1) * e
                        self._place(frame, name_sp, x, y, 0, sw * math.cos(k * math.pi), sh, alpha)
                    else:
                        sw = name_sp.shape[1] / story_sp.shape[1] + (1 - name_sp.shape[1] / story_sp.shape[1]) * e
                        sh = name_sp.shape[0] / story_sp.shape[0] + (1 - name_sp.shape[0] / story_sp.shape[0]) * e
                        self._place(frame, story_sp, x, y, 0, sw * -math.cos(k * math.pi), sh, alpha)
                if t >= T_DONE and story_sp is not None:
                    self.winner = key
                    self.removed.add(key)
                    self.winners.append(self.team.get(key, ""))
                    self._done_at = now
                    self._draw = None
        elif self.winner and self._done_at:
            sp = self._sprites.get(("story", self.winner))
            if sp is not None:
                self._place(frame, sp, story_cx, story_cy, 0, 1, 1, alpha)
        tag = self._tag(self._tag_text())
        blend(frame, tag, W - 24 * u - tag.shape[1], 22 * u, alpha)
        return frame
