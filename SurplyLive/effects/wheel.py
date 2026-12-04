"""Spin the wheel: a big wheel rises from the bottom of the picture, with the names of the people
in the call. It spins, slows down and stops on one name under the gold pointer at the top.

Who is on the wheel:
  * everyone SurplyLive sees in the Participants panel (Zoom) or People panel (Teams), while that
    panel is open; names stay on the wheel once seen
  * everyone who writes in the chat
  * names you add by hand (in the window or the Settings page)
Names on the "leave out" list (Settings), and names you tap off in the window, are never picked.

Web addresses (Stream Deck):
  /effect/wheel                     show / hide the wheel
  /effect/wheel/spin                spin (shows the wheel first when it is hidden)
  /effect/wheel/remove              take the last winner off the wheel
  /effect/wheel/reset               everyone back on the wheel
  /effect/wheel/names               Teams: open People for a moment, take the names, back to Chat
  /effect/wheel/question?text=...   the line in the top-left corner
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
from fx import Effect, blend, ease_out_back, ease_out_cubic, font, mix, rgb, to_array

GOLD = (255, 200, 97)
GOLD_DARK = (217, 154, 43)
INK = (26, 20, 6)


def name_key(name: str) -> str:
    return " ".join(str(name).lower().split())


def clean(name: str) -> str:
    return " ".join(str(name).split())[:40]


def short_names(names: list) -> list:
    """First names; when two people share a first name, add the first letter of the last name."""
    firsts = [n.split()[0] if n.split() else n for n in names]
    out = []
    for n, f in zip(names, firsts):
        if firsts.count(f) > 1 and len(n.split()) > 1:
            f = f"{f} {n.split()[-1][0]}."
        out.append(f)
    return out


def ease_out_quart(t):
    t = min(max(t, 0.0), 1.0)
    return 1 - (1 - t) ** 4


class Wheel(Effect):
    keep_on_reload = ("call", "chatters", "added", "tapped_out", "removed", "winners", "winner", "question",
                      "angle")
    title = "Spin the wheel"
    min_pool = 2              # names needed before a spin
    kind = "toggle"
    layer = 72

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.fade.seconds_in = self.cfg.get("fade_in", 0.7)
        self.fade.seconds_out = self.cfg.get("fade_out", 0.5)
        self.u = self.H / 720
        self.glass = accent_of(self.cfg)               # the glass look (poll card) accent
        self.question = str(self.cfg.get("question", "Who answers the next question?"))
        self.winner_text = str(self.cfg.get("winner_text", "You're up!"))
        self.spin_seconds = float(self.cfg.get("spin_seconds", 7))
        self.max_names = max(8, min(60, int(self.cfg.get("max_names", 36))))
        self.from_call = self.cfg.get("from_call", True) is not False
        self.from_chat = self.cfg.get("from_chat", True) is not False
        self.auto_remove = bool(self.cfg.get("remove_winners", False))
        self.leave_out = {name_key(n) for n in (self.cfg.get("leave_out") or []) if str(n).strip()}
        self.call = {}            # key -> name, from the Participants / People panel
        self.chatters = {}        # key -> name, people who wrote in the chat
        self.added = {name_key(n): clean(n) for n in (self.cfg.get("names") or []) if str(n).strip()}
        self.tapped_out = set()   # keys taken off by hand in the window
        self.removed = set()      # winners taken off the wheel
        self.winners = []         # names, in order
        self.winner = None        # key of the last winner
        self.angle = 0.0          # current turn of the wheel (degrees, clockwise)
        self._spin = None         # {"t0", "from", "to", "key"}
        self._slices = []         # keys on the wheel as drawn now
        self._ready = {}          # (slices, gold slice number) -> wheel picture
        self._building = set()
        self._shown = None
        self._lock = threading.Lock()
        self._static = {}
        self._last = None
        self._won_at = None
        self._spin_after = None   # spin as soon as the wheel has risen
        self.want_names = False   # the controller asks the chat reader for the names in the call
        self._pending_spin = None # Spin was pressed before there were names: spin when they come

    # ---- who is on the wheel ------------------------------------------------------------------
    def everyone(self) -> dict:
        people = {}
        if self.from_call:
            people.update(self.call)
        if self.from_chat:
            for k, n in self.chatters.items():
                people.setdefault(k, n)
        for k, n in self.added.items():
            people.setdefault(k, n)
        return people

    def eligible(self) -> dict:
        return {k: n for k, n in self.everyone().items()
                if k not in self.leave_out and k not in self.tapped_out and k not in self.removed}

    # ---- controls ------------------------------------------------------------------------------
    def set(self, on, now, options=None):
        options = options or {}
        if options.get("text"):
            self.question = str(options["text"])[:120]
        if on and not self.fade.on:
            self._spin = None
            self._won_at = None
            pool = self.eligible()
            keys = self._layout(sorted(pool, key=lambda k: pool[k].lower())[:self.max_names])
            if pool:
                self._request_sprite(keys, None)      # the wheel picture is ready before it rises
            threading.Thread(target=self._warm, daemon=True).start()
            if self.from_call and not self.call:
                self.want_names = True                 # no names from the call yet: get them now
        self.fade.set(on, now)

    def _warm(self):
        try:
            self._pointer()
            count = len(self.eligible())
            self._tag(self._tag_text(count))
            dfont(int(34 * self.u), 700)
        except Exception:  # noqa: BLE001 - only a head start
            pass

    def handle(self, action, now, options):
        if action == "spin":
            if not self.fade.on:
                self.set(True, now, options)
                self._spin_after = now + self.fade.seconds_in * 0.9
            else:
                self._start_spin(now)
        elif action == "remove":
            if self.winner:
                self.removed.add(self.winner)
                self._won_at = None
                self.winner = None
        elif action == "reset":               # everyone back on the wheel (the list of winners stays)
            self.removed.clear()
            self.winner = None
            self._won_at = None
        elif action == "question":
            self.question = str(options.get("text") or self.question)[:120]
        elif action == "tap":                 # tap a name off / on in the window
            key = name_key(options.get("name", ""))
            if key in self.removed:
                self.removed.discard(key)
            elif key in self.tapped_out:
                self.tapped_out.discard(key)
            elif key:
                self.tapped_out.add(key)
        elif action == "add":                 # names typed or pasted in the window
            for part in re.split(r"[\n;]+|,(?=\s*[A-Z])", str(options.get("names") or options.get("name") or "")):
                name = clean(part)
                if len(name) >= 2:
                    self.added[name_key(name)] = name
                    self.tapped_out.discard(name_key(name))
        elif action == "people":              # names read from the Participants / People panel
            for name in options.get("names") or []:
                name = clean(name)
                if len(name) >= 2:
                    self.call.setdefault(name_key(name), name)
        elif action == "chat":
            name = clean(options.get("name", ""))
            if len(name) >= 2:
                self.chatters.setdefault(name_key(name), name)
        elif action == "names":               # Teams: open People for a moment and take the names
            self.want_names = True
        elif action == "forget":
            self.call.clear()

    def _start_spin(self, now):
        if self._spin is not None:
            return
        pool = self.eligible()
        if len(pool) < self.min_pool:
            # not enough names yet: get them from Teams and spin as soon as they are in
            self.want_names = True
            self._pending_spin = now + 10
            return
        self._pending_spin = None
        win = random.choice(list(pool))
        keys = self._choose_slices(pool, win)
        n = len(keys)
        step = 360 / n
        i = random.choice([j for j, k in enumerate(keys) if k == win])   # one of the winner's slices
        # the middle of the winner's slice must end under the pointer at the top (-90 degrees)
        jitter = random.uniform(-0.25, 0.25) * step
        start = self.angle % 360
        target = -90 - (-90 - step / 2 + (i + 0.5) * step) + jitter
        turns = 4 + random.randint(0, 1)
        target = start + ((target - start) % 360) + 360 * turns
        self._slices = keys
        self._won_at = None
        self.winner = None
        self.angle = start
        self._spin = {"t0": now, "from": start, "to": target, "key": win, "name": pool[win]}
        self._request_sprite(keys, None)
        self._gold_index = i
        self._gold_later = (keys, i)             # the gold version: made a moment later, ready long before the end

    def _choose_slices(self, pool, win):
        keys = sorted(pool, key=lambda k: pool[k].lower())
        if len(keys) > self.max_names:              # big call: a fair sample, always with the winner
            rest = [k for k in keys if k != win]
            keys = random.sample(rest, self.max_names - 1) + [win]
            random.shuffle(keys)
        return self._layout(keys)

    @staticmethod
    def _layout(keys):
        """The slices: with few people every name comes round more than once (all equally often)."""
        if not keys:
            return ["?1", "?2", "?3", "?4", "?5", "?6", "?7", "?8", "?9", "?10", "?11", "?12"]
        return list(keys) * (math.ceil(12 / len(keys)) if len(keys) < 12 else 1)

    def summary(self) -> dict:
        people = self.everyone()
        names = []
        for k, n in sorted(people.items(), key=lambda kv: kv[1].lower()):
            state = "left" if k in self.leave_out else "off" if k in self.tapped_out else \
                "won" if k in self.removed else "on"
            source = "call" if k in self.call else "chat" if k in self.chatters else "added"
            names.append({"name": n, "state": state, "source": source})
        return {"on": self.fade.on, "question": self.question, "spinning": self._spin is not None,
                "count": len(self.eligible()), "names": names,
                "winner": people.get(self.winner) if self.winner else None, "winners": list(self.winners),
                "fromCall": sum(1 for k in people if k in self.call)}

    # ---- the wheel picture (made in the background) -------------------------------------------------
    def _geometry(self):
        u = self.u
        r = int(450 * u)
        return {"r": r, "inner": int(300 * u), "cx": self.W / 2, "cy": self.H + 210 * u}

    def _colours(self):
        c = self.colours
        primary, deep, accent = c.get("primary", (10, 58, 102)), c.get("deep", (6, 30, 54)), c.get("accent", (111, 168, 220))
        return [primary, mix(deep, primary, 0.35), mix(primary, accent, 0.28), mix(deep, primary, 0.65)]

    def _request_sprite(self, keys, gold):
        want = (tuple(keys), gold)
        with self._lock:
            if want in self._ready or want in self._building:
                return
            self._building.add(want)
        names = dict(self.everyone())
        threading.Thread(target=self._build, args=(want, names), daemon=True).start()

    def _build(self, want, names):
        try:
            img = self._draw_wheel(list(want[0]), want[1], names)
        except Exception:  # noqa: BLE001 - keep showing the old picture
            import traceback
            traceback.print_exc()
            img = None
        with self._lock:
            if img is not None:
                self._ready[want] = img
                while len(self._ready) > 6:
                    self._ready.pop(next(iter(self._ready)))
            self._building.discard(want)

    def _draw_wheel(self, keys, gold, names):
        """The whole wheel as one picture (drawn with OpenCV, which leaves the video thread free)."""
        g = self._geometry()
        u, r, inner = self.u, g["r"], g["inner"]
        pad = int(8 * u)
        size = 2 * (r + pad)
        c = size / 2
        img = np.zeros((size, size, 4), np.uint8)
        deep = self.colours.get("deep", (6, 30, 54))
        white = (255, 255, 255)
        cols = self._colours()
        n = max(1, len(keys))
        step = 360 / n
        base = -90 - step / 2                         # slice 0 is centred at the top when angle = 0
        S = 8                                         # sub-pixel precision for smooth edges
        P = lambda x, y: (int(round(x * (1 << 3))), int(round(y * (1 << 3))))  # noqa: E731

        def circle(radius, colour, thickness=-1):
            cv2.circle(img, P(c, c), int(radius * S), (*colour, 255), int(thickness), cv2.LINE_AA, 3)

        circle(r + 4 * u, deep)
        for i, k in enumerate(keys):
            a0, a1 = base + i * step, base + (i + 1) * step
            fill = GOLD if i == gold else cols[i % len(cols)]
            pts = [P(c, c)] + [P(c + r * math.cos(math.radians(a)), c + r * math.sin(math.radians(a)))
                               for a in np.linspace(a0, a1, max(4, int(step) + 2))]
            cv2.fillPoly(img, [np.array(pts, np.int32)], (*fill, 255), cv2.LINE_AA, 3)
        line = mix(deep, white, 0.32)
        for i in range(n):                            # thin lines between the slices
            a = math.radians(base + i * step)
            cv2.line(img, P(c + inner * math.cos(a), c + inner * math.sin(a)), P(c + r * math.cos(a), c + r * math.sin(a)),
                     (*line, 255), max(1, int(1.2 * u)), cv2.LINE_AA, 3)
        circle(inner, deep)
        circle(inner, mix(deep, self.glass, 0.6), max(1, 2 * u))
        circle(r, self.glass, max(2, 2.4 * u))       # the rim in the glass accent
        dot = mix(deep, white, 0.7)
        for i in range(n):                            # small dots on the rim between the slices
            a = math.radians(base + i * step)
            cv2.circle(img, P(c + (r - 10 * u) * math.cos(a), c + (r - 10 * u) * math.sin(a)), int(2.6 * u * S),
                       (*dot, 255), -1, cv2.LINE_AA, 3)
        # names: along the curve of the wheel, upright when the slice is at the top
        unique = list(dict.fromkeys(keys))
        short = dict(zip(unique, short_names([names.get(k, "?") for k in unique])))
        labels = [short[k] for k in keys]
        mid_r = (r + inner) / 2 + 12 * u
        arc_w = 2 * math.pi * mid_r / n * 0.86
        for i, (k, text) in enumerate(zip(keys, labels)):
            win = i == gold
            size_px = min(22 * u if win else 19 * u, max(11 * u, arc_w / max(3.2, len(text) * 0.58)))
            f = font(int(size_px), "bold" if win else "semibold")
            while f.getlength(text) > arc_w and len(text) > 3:
                text = text[:-2] + "…"
            l, t, rr, b = f.getbbox(text)
            tim = Image.new("RGBA", (rr - l + 8, b - t + 8), (0, 0, 0, 0))
            ImageDraw.Draw(tim).text((4 - l, 4 - t), text, font=f, fill=(*INK, 255) if win else (255, 255, 255, 240))
            mid = base + (i + 0.5) * step
            tim = np.asarray(tim.rotate(-(mid + 90), resample=Image.BICUBIC, expand=True))
            a = math.radians(mid)
            x = int(c + mid_r * math.cos(a) - tim.shape[1] / 2)
            y = int(c + mid_r * math.sin(a) - tim.shape[0] / 2)
            h, w = tim.shape[:2]
            if 0 <= x and 0 <= y and x + w <= size and y + h <= size:
                region = img[y:y + h, x:x + w]
                alpha = tim[..., 3:4].astype(np.float32) / 255
                region[..., :3] = (tim[..., :3] * alpha + region[..., :3] * (1 - alpha)).astype(np.uint8)
                region[..., 3] = np.maximum(region[..., 3], tim[..., 3])
        return img

    def _current_sprite(self, keys, gold):
        want = (tuple(keys), gold)
        img = self._ready.get(want)
        if img is None:
            self._request_sprite(keys, gold)
            img = self._ready.get((tuple(keys), None))
        if img is not None:
            self._shown = img
        return self._shown                         # while a new picture is made, the old one stays

    # ---- small pictures ----------------------------------------------------------------------------
    def _pointer(self):
        if "pointer" not in self._static:
            u, s = self.u, 4
            w, h = int(40 * u), int(46 * u)
            img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            m = 4 * s
            d.polygon([(m, m), (w * s - m, m), (w * s / 2, h * s - m)], fill=(*self.glass, 255), outline=(255, 255, 255, 255))
            sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).polygon([(m, m + 3 * s), (w * s - m, m + 3 * s), (w * s / 2, h * s - m + 3 * s)], fill=(0, 0, 0, 120))
            sh = sh.filter(ImageFilter.GaussianBlur(3 * s))
            out = Image.alpha_composite(sh, img)
            ImageDraw.Draw(out).line([(m, m), (w * s - m, m), (w * s / 2, h * s - m), (m, m)], fill=(255, 255, 255, 255), width=2 * s)
            self._static["pointer"] = to_array(out.resize((w, h), Image.LANCZOS))
        return self._static["pointer"]

    def _tag(self, text):
        key = ("tag", text)
        if key not in self._static:
            if len(self._static) > 40:
                self._static = {k: v for k, v in self._static.items() if k == "pointer"}
            self._static[key] = to_array(glass_pill(text, 13 * self.u, self.u, self.colours.get("deep", (6, 30, 54)),
                                                    self.glass, dot=self.glass))
        return self._static[key]

    def _banner(self, name):
        """The winner: a glass card with the label and the name."""
        key = ("banner", name, self.winner_text)
        if key not in self._static:
            u = self.u
            fbig = dfont(int(34 * u), 700)
            label = self.winner_text
            probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
            lw = draw_label(probe, 0, 0, label, u, self.glass)
            w, h = int(max(fbig.getlength(name), lw) + 70 * u), int(92 * u)
            img, m = glass_frame(w, h, u, self.colours.get("deep", (6, 30, 54)), self.glass, radius=22 * u, body_alpha=236)
            d = ImageDraw.Draw(img)
            draw_label(d, m + (w - lw) / 2, m + 26 * u, label, u, self.glass)
            d.text((m + w / 2, m + 60 * u), name, font=fbig, fill=(255, 255, 255, 255), anchor="mm")
            self._static[key] = to_array(img)
        return self._static[key]

    # ---- drawing ---------------------------------------------------------------------------------------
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
        g = self._geometry()
        if self._spin_after is not None and now >= self._spin_after:
            self._spin_after = None
            self._start_spin(now)
        if self._pending_spin is not None:
            if now > self._pending_spin:
                self._pending_spin = None             # no names came: give up quietly
            elif len(self.eligible()) >= 2:
                self._start_spin(now)
        # which names are on the wheel right now
        if self._spin is None:
            pool = self.eligible()
            names = sorted(pool, key=lambda k: pool[k].lower())
            current = {k for k in self._slices if not k.startswith("?")}
            if self._won_at and self._slices:
                keys = self._slices                    # the wheel stays as it stopped
            elif self._slices and current and current <= set(names) and \
                    (current == set(names) or len(current) == self.max_names):
                keys = self._slices                    # same people: keep the order
            else:
                keys = self._layout(names[:self.max_names])
            self._slices = keys
            if not self._won_at:
                self.angle += 3.0 * dt                  # a slow, calm turn while waiting
        else:
            sp = self._spin
            t = (now - sp["t0"]) / self.spin_seconds
            self.angle = sp["from"] + (sp["to"] - sp["from"]) * ease_out_quart(t)
            if t >= 1:
                self.angle = sp["to"] % 360
                self.winner = sp["key"]
                self.winners.append(sp["name"])
                self._won_at = now
                self._spin = None
                if self.auto_remove:
                    self.removed.add(sp["key"])
        if getattr(self, "_gold_later", None) and self._spin is not None and now - self._spin["t0"] > 1.0:
            self._request_sprite(*self._gold_later)
            self._gold_later = None
        gold = getattr(self, "_gold_index", None) if (self._won_at and self._spin is None) else None
        sprite = self._current_sprite(self._slices, gold)
        rise = ease_out_cubic(level)
        top_visible = H - (g["cy"] - g["r"])
        dy = (1 - rise) * (top_visible + 60 * u)
        cx, cy, r = g["cx"], g["cy"] + dy, g["r"]
        if sprite is not None:
            y0 = int(max(0, cy - r - 8 * u))
            if y0 < H:
                x0 = int(max(0, cx - r - 8 * u))
                x1 = int(min(W, cx + r + 8 * u))
                half = sprite.shape[1] / 2
                M = cv2.getRotationMatrix2D((half, half), -self.angle, 1.0)
                M[0, 2] += (cx - x0) - half
                M[1, 2] += (cy - y0) - half
                band = cv2.warpAffine(sprite, M, (x1 - x0, H - y0), flags=cv2.INTER_LINEAR,
                                      borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
                blend(frame, band, x0, y0, min(1.0, level * 1.4))
        # the pointer, with a little kick each time a slice passes under it
        pointer = self._pointer()
        n = max(1, len(self._slices))
        kick = 0.0
        if self._spin is not None:
            frac = ((self.angle + 180 / n) % (360 / n)) / (360 / n)
            kick = max(0.0, 1 - frac / 0.35) * 14
        if kick > 0.5:
            ph, pw = pointer.shape[:2]
            M = cv2.getRotationMatrix2D((pw / 2, 4 * u), kick, 1.0)
            pointer = cv2.warpAffine(pointer, M, (pw, ph), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))
        blend(frame, pointer, cx - pointer.shape[1] / 2, cy - r - 30 * u, min(1.0, level * 1.4))
        # the corner tag
        count = len(self.eligible())
        tag = self._tag(self._tag_text(count))
        blend(frame, tag, W - 24 * u - tag.shape[1], 22 * u, min(1.0, level * 1.4))   # top right: the logo has top left
        self._draw_winner(frame, now, cx, cy, r, level)
        return frame

    def _tag_text(self, count):
        return (f"{self.question.upper()}  ·  {count} {'PERSON' if count == 1 else 'PEOPLE'}"
                if count >= 2 or (count and self._pending_spin is None)
                else f"{self.question.upper()}  ·  WAITING FOR NAMES")

    def _draw_winner(self, frame, now, cx, cy, r, level):
        u = self.u
        if self._won_at and self.winner and self._spin is None:
            name = self.everyone().get(self.winner, "")
            if name:
                t = min(1.0, (now - self._won_at) / 0.5)
                banner = self._banner(name)
                scale = 0.6 + 0.4 * ease_out_back(t)
                if scale != 1.0:
                    banner = cv2.resize(banner, (max(2, int(banner.shape[1] * scale)), max(2, int(banner.shape[0] * scale))),
                                        interpolation=cv2.INTER_LINEAR)
                by = cy - r - 40 * u - banner.shape[0] + 20 * u
                blend(frame, banner, cx - banner.shape[1] / 2, by, min(1.0, t * 2) * min(1.0, level * 1.4))
