"""Yes / No poll: people answer in the chat, the results appear live on screen, in one of
five SurplyLive styles (choose per scene, in Settings, or from the Stream Deck):

  tug      Tug of war: one wide bar along the bottom; green and red push against each other
  gauge    Live gauge: a calm card beside you, a needle swings from No to Yes
  jars     Ballot jars: every vote drops into a glass jar as a ball with the voter's initials
  score    Scoreboard: YES 16 : 09 NO with flip digits, at the bottom
  swipe    Swipe: every vote flies as a name card to the Yes or No pile

Web addresses (Stream Deck):
  /effect/poll                     start a poll (next question from config) / stop it
  /effect/poll?text=Your%20question  start with your own question   (&style=jars for a style)
  /effect/poll/next                next question, votes cleared
  /effect/poll/style?style=score   change the style (also while it shows)
  /effect/poll/reset               clear the votes
  /effect/poll/vote?name=Ana&answer=yes    add a vote by hand (also handy for testing)

Chat messages arrive through the 'chat' action (see chat_reader.py): the first word of a
message decides, e.g. "yes", "ja", "y", or "no", "nee", "n".
"""
import math
import re

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from effects.preshow import dfont
from fx import Effect, blend, ease_in_out_cubic, ease_out_back, ease_out_cubic, font, mix, rgb, to_array, wrap_text

STYLES = ("tug", "gauge", "jars", "score", "swipe")
STYLE_NAMES = {"tug": "Tug of war", "gauge": "Live gauge", "jars": "Ballot jars", "score": "Scoreboard", "swipe": "Swipe"}
AVATAR = ["#6FA8DC", "#E9C46A", "#E07A5F", "#8FD3A8", "#B79CED", "#F4A6C6", "#7FD1D9"]
GOLD = (255, 200, 97)


def initials(name: str) -> str:
    parts = [p for p in re.split(r"[\s._,-]+", name) if p]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


def first_name(name: str) -> str:
    parts = name.split()
    return parts[0] if parts else name


def colour_for(name: str) -> tuple:
    h = 0
    for ch in name:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return rgb(AVATAR[h % len(AVATAR)])


def ease_out_bounce(t):
    t = min(max(t, 0.0), 1.0)
    n, d = 7.5625, 2.75
    if t < 1 / d:
        return n * t * t
    if t < 2 / d:
        t -= 1.5 / d
        return n * t * t + 0.75
    if t < 2.5 / d:
        t -= 2.25 / d
        return n * t * t + 0.9375
    t -= 2.625 / d
    return n * t * t + 0.984375


def style_name(value, default="tug"):
    value = str(value or "").strip().lower()
    aliases = {"tugofwar": "tug", "tug of war": "tug", "meter": "gauge", "jar": "jars", "ballot": "jars",
               "scoreboard": "score", "cards": "swipe"}
    value = aliases.get(value, value)
    return value if value in STYLES else default


class Poll(Effect):
    # what carries over when the Settings page changes this effect's settings
    keep_on_reload = ("q_index", "question", "votes", "style", "ratio")
    title = "Yes / No poll"
    kind = "toggle"
    layer = 70

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.fade.seconds_in = self.cfg.get("fade_in", 0.6)
        self.fade.seconds_out = self.cfg.get("fade_out", 0.5)
        self.questions = [str(q) for q in self.cfg.get("questions", ["Is this your first time here?"])]
        self.q_index = -1
        self.question = self.questions[0] if self.questions else ""
        self.prompt = str(self.cfg.get("prompt", "Type yes or no in the chat"))
        self.yes_label = str(self.cfg.get("yes_label", "Yes"))
        self.no_label = str(self.cfg.get("no_label", "No"))
        self.yes_words = {w.lower() for w in self.cfg.get("yes_words", ["yes", "ja", "y", "j", "yep", "👍"])}
        self.no_words = {w.lower() for w in self.cfg.get("no_words", ["no", "nee", "n", "nope", "👎"])}
        self.yes_colour = rgb(self.cfg.get("yes_colour", "#3EC878"))
        self.no_colour = rgb(self.cfg.get("no_colour", "#F2675E"))
        self.camera_shift = float(self.cfg.get("camera_shift", 0.7))
        self.style = style_name(self.cfg.get("style"), "tug")
        self.votes = {}            # voter -> (answer, time, name shown)
        self.ratio = 0.5           # shown yes-share, eased towards the real one
        self.u = self.H / 720
        self.last = None
        self._sprites = {}
        self._version = 0          # goes up with every vote change (for cached pictures)
        self._balls = {}           # jars: voter -> ball state
        self._flying = []          # swipe: cards on their way to a pile
        self._digits = {}          # scoreboard: position -> (shown, previous, flip start)

    # ---- controls ---------------------------------------------------------
    def press(self, now, options):
        if options.get("style"):
            self.style = style_name(options["style"], self.style)
        if self.fade.on and not options.get("text"):
            self.fade.set(False, now)
        else:
            self._start(now, options.get("text"))

    def set(self, on, now, options=None):
        options = options or {}
        if options.get("style"):
            self.style = style_name(options["style"], self.style)
        if on and not self.fade.on:
            self._start(now, options.get("text"))
        elif not on:
            self.fade.set(False, now)

    def _start(self, now, text=None):
        if text:
            self.question = text
        elif self.questions:
            self.q_index = (self.q_index + 1) % len(self.questions)
            self.question = self.questions[self.q_index]
        self._clear()
        self.fade.set(True, now)
        self._warm_up()

    def _warm_up(self):
        """Prepare the question pictures in the background, so the first frames stay smooth."""
        import threading

        def job():
            u, W = self.u, self.W
            try:
                if self.style in ("tug", "swipe"):
                    self._question_line(30 * u, W - (160 if self.style == "tug" else 200) * u)
                if self.style == "swipe":
                    for side in ("yes", "no"):
                        self._card(" ", side, int(250 * u), int(50 * u))
                elif self.style == "jars":
                    self._wrapped_question(28 * u, int(520 * u))
            except Exception:  # noqa: BLE001 - it is only a head start
                pass
        threading.Thread(target=job, daemon=True).start()

    def _clear(self):
        self.votes.clear()
        self.ratio = 0.5
        self._balls.clear()
        self._flying.clear()
        self._version += 1

    def handle(self, action, now, options):
        if action == "next":
            if options.get("style"):
                self.style = style_name(options["style"], self.style)
            self._start(now, options.get("text"))
        elif action == "style":
            self.style = style_name(options.get("style") or options.get("name"), self.style)
            self._balls.clear()
            self._flying.clear()
            self._warm_up()
        elif action == "reset":
            self._clear()
        elif action == "vote":
            self._vote(options.get("name", "Guest"), str(options.get("answer", "")).lower(), now,
                       options.get("voter"))
        elif action == "chat":
            answer = self.parse(options.get("text", ""))
            if answer:
                self._vote(options.get("name", "Guest"), answer, now, options.get("voter"))

    def parse(self, text: str):
        words = re.findall(r"[\w']+|[^\w\s]", text.strip().lower())
        if not words:
            return None
        if words[0] in self.yes_words:
            return "yes"
        if words[0] in self.no_words:
            return "no"
        return None

    def _vote(self, name, answer, now, voter=None):
        """One vote per person. 'voter' tells people apart (the name exactly as the chat app
        gives it); 'name' is what is shown. Answering again moves that person's vote."""
        if not self.fade.on or answer not in ("yes", "no"):
            return
        name = " ".join(str(name).split())[:40] or "Guest"
        voter = " ".join(str(voter or name).split())
        previous = self.votes.get(voter)
        if previous and previous[0] == answer:
            return                      # same answer again: nothing changes
        self.votes[voter] = (answer, now, name)
        self._version += 1
        if self.style == "swipe":
            self._flying.append({"voter": voter, "side": answer, "t0": now})
            self._flying = self._flying[-5:]

    def summary(self) -> dict:
        answers = [v[0] for v in list(self.votes.values())]
        return {"on": self.fade.on, "question": self.question, "style": self.style,
                "styles": [{"name": s, "title": STYLE_NAMES[s]} for s in STYLES],
                "yes": answers.count("yes"), "no": answers.count("no")}

    # ---- small cached pictures ------------------------------------------------
    def _trim(self):
        """Keep the picture store small: forget the oldest half, never everything at once
        (rebuilding all pictures in one frame would make the video stutter)."""
        if len(self._sprites) > 700:
            for key in list(self._sprites)[:350]:
                self._sprites.pop(key, None)

    def _text(self, text, size, weight="bold", colour=(255, 255, 255), display=False, shadow=False):
        key = ("t", text, int(size), weight, colour, display, shadow)
        if key not in self._sprites:
            self._trim()
            f = dfont(int(size), 700 if weight == "bold" else 600) if display else font(int(size), weight)
            l, t, r, b = f.getbbox(text or " ")
            pad = int(size * 0.5) if shadow else 3
            img = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
            if shadow:
                sh = Image.new("L", img.size, 0)
                ImageDraw.Draw(sh).text((pad - l, pad - t + 2), text, font=f, fill=200)
                layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
                layer.putalpha(sh.filter(ImageFilter.GaussianBlur(size * 0.2)))
                img = Image.alpha_composite(img, layer)
            ImageDraw.Draw(img).text((pad - l, pad - t), text, font=f, fill=(*colour, 255))
            self._sprites[key] = to_array(img)
        return self._sprites[key]

    def _round(self, w, h, colour, alpha=255, radius=None, border=None, shadow=0):
        w, h = max(2, int(w)), max(2, int(h))
        radius = h // 2 if radius is None else int(radius)
        key = ("r", w, h, colour, alpha, radius, border, shadow)
        if key not in self._sprites:
            m = int(shadow)
            img = Image.new("RGBA", ((w + 2 * m) * 2, (h + 2 * m) * 2), (0, 0, 0, 0))
            if shadow:
                sh = Image.new("L", img.size, 0)
                ImageDraw.Draw(sh).rounded_rectangle((m * 2, m * 2 + m, (m + w) * 2, (m + h) * 2 + m), radius * 2, fill=140)
                layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
                layer.putalpha(sh.filter(ImageFilter.GaussianBlur(m)))
                img = layer
            d = ImageDraw.Draw(img)
            d.rounded_rectangle((m * 2, m * 2, (m + w) * 2 - 1, (m + h) * 2 - 1), radius * 2, fill=(*colour, alpha),
                                outline=(*border, 255) if border else None, width=4 if border else 0)
            self._sprites[key] = to_array(img.resize((w + 2 * m, h + 2 * m), Image.LANCZOS))
        return self._sprites[key]

    def _avatar(self, name, size, ring=(255, 255, 255)):
        key = ("av", name, int(size), ring)
        if key not in self._sprites:
            s = int(size) * 3
            img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.ellipse((0, 0, s - 1, s - 1), fill=(*ring, 255))
            b = max(3, s // 14)
            d.ellipse((b, b, s - 1 - b, s - 1 - b), fill=(*colour_for(name), 255))
            d.text((s / 2, s / 2), initials(name), font=font(int(s * 0.36), "bold"), fill=(*self.colours["deep"], 255), anchor="mm")
            self._sprites[key] = to_array(img.resize((int(size), int(size)), Image.LANCZOS))
        return self._sprites[key]

    def _pill(self, text, size, fg, bg, alpha=200, dot=None):
        key = ("pill", text, int(size), fg, bg, alpha, dot)
        if key not in self._sprites:
            f = font(int(size), "bold")
            pad_x, h = int(size * 1.1), int(size * 2.4)
            dot_w = int(size * 1.2) if dot else 0
            w = int(f.getlength(text) + 2 * pad_x + dot_w)
            img = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), h, fill=(*bg, alpha))
            img = img.resize((w, h), Image.LANCZOS)
            d = ImageDraw.Draw(img)
            x = pad_x
            if dot:
                r = size * 0.32
                d.ellipse((x - r, h / 2 - r, x + r, h / 2 + r), fill=(*dot, 255))
                x += dot_w
            d.text((x, h / 2), text, font=f, fill=(*fg, 255), anchor="lm")
            self._sprites[key] = to_array(img)
        return self._sprites[key]

    # ---- drawing ---------------------------------------------------------------
    def active(self, now):
        return self.fade.visible(now)

    def render(self, frame, now):
        level = self.fade.value(now)
        if level <= 0.002:
            return frame
        dt = 0 if self.last is None else min(max(now - self.last, 0), 0.1)
        self.last = now
        items = sorted(self.votes.items(), key=lambda kv: kv[1][1])
        yes = [(v, n) for v, (a, _t, n) in items if a == "yes"]
        no = [(v, n) for v, (a, _t, n) in items if a == "no"]
        total = len(yes) + len(no)
        target = len(yes) / total if total else 0.5
        self.ratio += (target - self.ratio) * (1 - math.exp(-6 * dt)) if dt else 0
        if self.style in ("gauge", "jars"):            # beside you: move the camera picture aside
            card_left = self.W - int(53 * self.u) - int(520 * self.u)
            shift = int(max(0.0, self.W / 2 - card_left / 2) * self.camera_shift * ease_out_cubic(level))
            if shift > 0:
                moved = np.empty_like(frame)
                moved[:, :self.W - shift] = frame[:, shift:]
                moved[:, self.W - shift:] = frame[:, self.W - 1:self.W]
                frame[:] = moved
        draw = {"tug": self._tug, "gauge": self._gauge, "jars": self._jars, "score": self._score, "swipe": self._swipe}
        draw[self.style](frame, now, min(1.0, level * 1.3), ease_out_cubic(level), yes, no)
        return frame

    def _pct(self, n, total):
        return round(100 * n / total) if total else 0

    # A ---- Tug of war ------------------------------------------------------------
    def _tug(self, frame, now, op, p, yes, no):
        u, W, H = self.u, self.W, self.H
        x0, bw, bh = int(60 * u), int(W - 120 * u), int(86 * u)
        y = int(H - 44 * u - 42 * u - bh + (1 - p) * 40 * u)
        total = len(yes) + len(no)
        key = ("tugbar", bw, bh)
        if key not in self._sprites:
            mask = Image.new("L", (bw * 2, bh * 2), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, bw * 2 - 1, bh * 2 - 1), bh, fill=255)
            mask = np.asarray(mask.resize((bw, bh), Image.LANCZOS)).astype(np.float32) / 255
            x = np.linspace(0, 1, bw, dtype=np.float32)[None, :, None]
            yc, nc = np.array(self.yes_colour, np.float32), np.array(self.no_colour, np.float32)
            ys = (yc * (1 - 0.18 * x)).repeat(bh, 0)
            ns = (nc * (0.82 + 0.18 * x)).repeat(bh, 0)
            a = (mask * 240)[..., None]
            self._sprites[key] = (np.dstack([ys, a]).astype(np.uint8), np.dstack([ns, a]).astype(np.uint8))
            glow = Image.new("RGBA", (int(40 * u), bh + int(24 * u)), (0, 0, 0, 0))
            g = Image.new("L", glow.size, 0)
            ImageDraw.Draw(g).rounded_rectangle((glow.width // 2 - 3, 6, glow.width // 2 + 3, glow.height - 6), 3, fill=255)
            glow.putalpha(g.filter(ImageFilter.GaussianBlur(7 * u)).point(lambda v: min(255, v * 3)))
            seam = Image.new("RGBA", glow.size, (0, 0, 0, 0))
            ImageDraw.Draw(seam).rounded_rectangle((glow.width // 2 - 3, 4, glow.width // 2 + 3, glow.height - 4), 3,
                                                   fill=(255, 255, 255, 255))
            white = Image.new("RGBA", glow.size, (255, 255, 255, 0))
            white.putalpha(glow.getchannel("A"))
            self._sprites[("seam", bh)] = to_array(Image.alpha_composite(white, seam))
        ysprite, nsprite = self._sprites[key]
        split = int(bw * min(max(self.ratio, 0.0), 1.0))
        bar = nsprite.copy()
        bar[:, :split] = ysprite[:, :split]
        blend(frame, self._round(bw, bh, (0, 0, 0), 0, shadow=int(18 * u)), x0 - int(18 * u), y - int(18 * u), op * 0.8)
        blend(frame, bar, x0, y, op)
        seam = self._sprites[("seam", bh)]
        blend(frame, seam, x0 + split - seam.shape[1] / 2, y - int(12 * u), op)
        # numbers in the bar
        yp, np_ = self._pct(len(yes), total), self._pct(len(no), total)
        big_y = self._text(f"{yp}%", 44 * u, display=True)
        lab_y = self._text(f"{self.yes_label.upper()} · {len(yes)}", 14 * u)
        blend(frame, big_y, x0 + 30 * u, y + (bh - big_y.shape[0]) / 2, op)
        blend(frame, lab_y, x0 + 30 * u + big_y.shape[1] + 12 * u, y + (bh - lab_y.shape[0]) / 2, op)
        big_n = self._text(f"{np_}%", 44 * u, display=True)
        lab_n = self._text(f"{len(no)} · {self.no_label.upper()}", 14 * u)
        blend(frame, big_n, x0 + bw - 30 * u - big_n.shape[1], y + (bh - big_n.shape[0]) / 2, op)
        blend(frame, lab_n, x0 + bw - 30 * u - big_n.shape[1] - 12 * u - lab_n.shape[1], y + (bh - lab_n.shape[0]) / 2, op)
        # the question above, and a small "live" tag top left
        q = self._question_line(30 * u, W - 160 * u)
        blend(frame, q, (W - q.shape[1]) / 2, y - q.shape[0] - 2 * u, op)
        tag = self._pill(f"LIVE POLL · {total} VOTE{'S' if total != 1 else ''} · {self.prompt.upper()}", 12 * u,
                         GOLD, self.colours["deep"], 200, dot=GOLD)
        blend(frame, tag, 24 * u, 22 * u, op)
        # faces of the voters at both ends
        for side, people in (("yes", yes), ("no", no)):
            row = self._faces(side, people, 30 * u)
            fy = y + bh + 10 * u
            fx = x0 if side == "yes" else x0 + bw - row.shape[1]
            blend(frame, row, fx, fy, op)

    def _question_line(self, size, max_w):
        key = ("qline", self.question, int(size), int(max_w))
        if key not in self._sprites:
            width = dfont(int(size), 700).getlength(self.question)
            s = size if width <= max_w else max(16, int(size * max_w / max(width, 1)))
            self._sprites[key] = self._text(self.question, s, display=True, shadow=True)
        return self._sprites[key]

    def _faces(self, side, people, size):
        key = ("faces", side, tuple(n for _v, n in people[-4:]), len(people), int(size))
        if key not in self._sprites:
            self._trim()
            recent = [n for _v, n in people[-4:]][::-1]
            names = ", ".join(first_name(n) for n in recent[:3])
            more = len(people) - min(3, len(people))
            label = (names + (f" +{more}" if more > 0 else "")) if people else ""
            f = font(int(size * 0.45), "semibold")
            step = int(size * 0.75)
            w = (step * (len(recent) - 1) + int(size) if recent else 0) + (int(f.getlength(label) + size * 0.4) if label else 0)
            img = Image.new("RGBA", (max(2, w), int(size)), (0, 0, 0, 0))
            avs = [Image.fromarray(self._avatar(n, size)) for n in recent]
            right = side == "no"
            if right:
                tx = 0
                ImageDraw.Draw(img).text((tx, size / 2), label, font=f, fill=(234, 241, 248, 230), anchor="lm")
                x = w - int(size)
                for av in avs:
                    img.alpha_composite(av, (x, 0))
                    x -= step
            else:
                x = 0
                for av in reversed(avs):
                    img.alpha_composite(av, (x, 0))
                    x += step
                if label:
                    ImageDraw.Draw(img).text((x - step + int(size) + size * 0.4, size / 2), label, font=f,
                                             fill=(234, 241, 248, 230), anchor="lm")
            self._sprites[key] = to_array(img)
        return self._sprites[key]

    # C ---- Live gauge ---------------------------------------------------------------
    def _gauge_card(self, w, h):
        u = self.u
        key = ("gcard", self.question, self.prompt, w, h)
        if key not in self._sprites:
            m = int(26 * u)
            img = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
            sh = Image.new("L", img.size, 0)
            ImageDraw.Draw(sh).rounded_rectangle((m, m + 10, m + w, m + h + 10), int(26 * u), fill=150)
            img.putalpha(sh.filter(ImageFilter.GaussianBlur(m // 2)))
            img = Image.alpha_composite(Image.new("RGBA", img.size, (0, 0, 0, 0)), img)
            card = Image.new("RGBA", img.size, (0, 0, 0, 0))
            d = ImageDraw.Draw(card)
            d.rounded_rectangle((m, m, m + w, m + h), int(26 * u), fill=(*self.colours["deep"], 228),
                                outline=(*mix(self.colours["deep"], self.colours["accent"], 0.45), 255), width=max(1, int(1.2 * u)))
            img = Image.alpha_composite(img, card)
            d = ImageDraw.Draw(img)
            qf = dfont(int(28 * u), 700)
            lines = wrap_text(self.question, qf, w - int(68 * u))[:3]
            y = m + int(34 * u)
            for line in lines:
                d.text((m + int(34 * u), y), line, font=qf, fill=(255, 255, 255, 255), anchor="lt")
                y += int(34 * u)
            d.text((m + int(34 * u), y + int(8 * u)), self.prompt, font=font(int(14 * u), "semibold"),
                   fill=(185, 204, 224, 255), anchor="lt")
            # the coloured arc
            cx, cy, r, thick = m + w / 2, m + int(330 * u), int(180 * u), int(34 * u)
            big = Image.new("RGBA", (img.width * 2, img.height * 2), (0, 0, 0, 0))
            bd = ImageDraw.Draw(big)
            steps = 90
            for i in range(steps):
                a0, a1 = 180 + i * 180 / steps, 180 + (i + 1.4) * 180 / steps
                t = i / (steps - 1)
                col = mix(self.no_colour, GOLD, t * 2) if t < 0.5 else mix(GOLD, self.yes_colour, t * 2 - 1)
                bd.arc(((cx - r - thick / 2) * 2, (cy - r - thick / 2) * 2, (cx + r + thick / 2) * 2, (cy + r + thick / 2) * 2),
                       a0, min(a1, 360), fill=(*col, 235), width=thick * 2)
            for (ex, col) in ((cx - r, self.no_colour), (cx + r, self.yes_colour)):
                bd.ellipse(((ex - thick / 2) * 2, (cy - thick / 2) * 2, (ex + thick / 2) * 2, (cy + thick / 2) * 2), fill=(*col, 235))
            img = Image.alpha_composite(img, big.resize(img.size, Image.LANCZOS))
            self._sprites[key] = (to_array(img), m, (cx, cy, r))
        return self._sprites[key]

    def _gauge(self, frame, now, op, p, yes, no):
        u, W, H = self.u, self.W, self.H
        w, h = int(520 * u), int(600 * u)
        card, m, (cx, cy, r) = self._gauge_card(w, h)
        x0 = W - int(50 * u) - w + (1 - p) * 60 * u
        y0 = (H - h) / 2
        blend(frame, card, x0 - m, y0 - m, op)
        total = len(yes) + len(no)
        # the needle
        ang = math.pi * (1 - min(max(self.ratio, 0), 1))           # pi = No (left), 0 = Yes (right)
        size = int(2 * r + 40 * u)
        layer = np.zeros((size, size, 4), np.uint8)
        c = size // 2
        tip = (int(c + math.cos(ang) * r * 0.74), int(c - math.sin(ang) * r * 0.74))
        cv2.line(layer, (c, c), tip, (255, 255, 255, 255), max(3, int(6 * u)), cv2.LINE_AA)
        cv2.circle(layer, (c, c), int(16 * u), (255, 255, 255, 255), -1, cv2.LINE_AA)
        cv2.circle(layer, (c, c), int(7 * u), (*self.colours["primary"], 255), -1, cv2.LINE_AA)
        blend(frame, layer, x0 - m + cx - c, y0 - m + cy - c, op)
        # legend, the big number and the voters
        ln = self._text(f"{self.no_label.upper()} · {len(no)}", 14 * u, colour=mix(self.no_colour, (255, 255, 255), 0.45))
        ly = self._text(f"{self.yes_label.upper()} · {len(yes)}", 14 * u, colour=mix(self.yes_colour, (255, 255, 255), 0.45))
        base = y0 - m + cy + 22 * u
        blend(frame, ln, x0 + 34 * u, base, op)
        blend(frame, ly, x0 + w - 34 * u - ly.shape[1], base, op)
        big = self._text(f"{self._pct(len(yes), total)}%" if total else "–", 60 * u, display=True)
        blend(frame, big, x0 + (w - big.shape[1]) / 2, base + 22 * u, op)
        sub = self._text(f"SAY {self.yes_label.upper()}" if total else "NO VOTES YET", 13 * u, colour=(185, 204, 224))
        blend(frame, sub, x0 + (w - sub.shape[1]) / 2, base + 22 * u + big.shape[0] + 2 * u, op)
        chips = self._chips(yes, no, w - int(68 * u))
        blend(frame, chips, x0 + 34 * u, y0 + h - 30 * u - chips.shape[0], op)

    def _chips(self, yes, no, max_w):
        u = self.u
        key = ("chips", self._version, int(max_w))
        if key not in self._sprites:
            people = sorted(((t, n, a) for a, t, n in self.votes.values()), reverse=True)   # newest first
            f = font(int(12 * u), "semibold")
            h, gap = int(26 * u), int(6 * u)
            img = Image.new("RGBA", (int(max_w), h * 2 + gap), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            x, row, shown = 0, 0, 0
            for _t, n, side in people:
                text = first_name(n)
                cw = int(f.getlength(text) + 20 * u)
                if x + cw > max_w:
                    row, x = row + 1, 0
                    if row > 1:
                        break
                col = self.yes_colour if side == "yes" else self.no_colour
                y = row * (h + gap)
                d.rounded_rectangle((x, y, x + cw, y + h), h // 2, fill=(*col, 50))
                d.text((x + cw / 2, y + h / 2), text, font=f, fill=(*mix(col, (255, 255, 255), 0.5), 255), anchor="mm")
                x += cw + gap
                shown += 1
            if len(people) > shown and row <= 1:
                d.text((x, (min(row, 1)) * (h + gap) + h / 2), f"+{len(people) - shown}", font=f, fill=(185, 204, 224, 255), anchor="lm")
            self._sprites[key] = to_array(img)
        return self._sprites[key]

    # D ---- Ballot jars ------------------------------------------------------------------
    def _jar_sprites(self, jw, jh):
        u = self.u
        key = ("jar", jw, jh)
        if key not in self._sprites:
            s = 2
            back = Image.new("RGBA", (jw * s, jh * s), (0, 0, 0, 0))
            d = ImageDraw.Draw(back)
            d.rounded_rectangle((0, 0, jw * s - 1, jh * s - 1), (radius := int(36 * u)) * s, fill=(255, 255, 255, 22))
            front = Image.new("RGBA", (jw * s, jh * s), (0, 0, 0, 0))
            d = ImageDraw.Draw(front)
            d.rounded_rectangle((0, 0, jw * s - 1, jh * s - 1), radius * s, outline=(255, 255, 255, 150), width=int(3 * u * s))
            d.rounded_rectangle((int(16 * u * s), int(18 * u * s), int(26 * u * s), jh * s - int(34 * u * s)), int(5 * u * s),
                                fill=(255, 255, 255, 50))
            self._sprites[key] = (to_array(back.resize((jw, jh), Image.LANCZOS)), to_array(front.resize((jw, jh), Image.LANCZOS)))
        return self._sprites[key]

    def _ball(self, name, side, size):
        key = ("ball", name, side, int(size))
        if key not in self._sprites:
            s = int(size) * 3
            col = self.yes_colour if side == "yes" else self.no_colour
            light = mix(col, (255, 255, 255), 0.5)
            img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
            grad = np.zeros((s, s, 4), np.uint8)
            yy, xx = np.mgrid[0:s, 0:s].astype(np.float32)
            dist = np.sqrt((xx - s * 0.36) ** 2 + (yy - s * 0.32) ** 2) / s
            t = np.clip(dist * 1.6, 0, 1)[..., None]
            grad[..., :3] = (np.array(light) * (1 - t) + np.array(col) * t).astype(np.uint8)
            inside = ((xx - s / 2) ** 2 + (yy - s / 2) ** 2) <= (s / 2 - 1) ** 2
            grad[..., 3] = np.where(inside, 255, 0)
            img = Image.fromarray(grad, "RGBA")
            ImageDraw.Draw(img).text((s / 2, s / 2), initials(name), font=font(int(s * 0.34), "bold"),
                                     fill=(*self.colours["deep"], 255), anchor="mm")
            self._sprites[key] = to_array(img.resize((int(size), int(size)), Image.LANCZOS))
        return self._sprites[key]

    def _jars(self, frame, now, op, p, yes, no):
        u, W, H = self.u, self.W, self.H
        region_w = int(520 * u)
        rx = W - int(56 * u) - region_w + (1 - p) * 60 * u
        q = self._wrapped_question(28 * u, region_w)
        blend(frame, q, rx, 50 * u, op)
        sub = self._text(f"{self.prompt} · every vote drops in as a ball", 14 * u, "semibold", (201, 214, 227), shadow=True)
        blend(frame, sub, rx, 50 * u + q.shape[0], op)
        jw, jh = int(190 * u), int(380 * u)
        gap = int(40 * u)
        jy = int(50 * u + q.shape[0] + sub.shape[0] + 22 * u)
        jh = min(jh, int(H - jy - 120 * u))
        back, front = self._jar_sprites(jw, jh)
        ball = int(28 * u)
        step = ball + int(5 * u)
        cols = max(1, (jw - int(20 * u) + int(5 * u)) // step)
        rows = max(1, (jh - int(20 * u)) // step)
        total = len(yes) + len(no)
        for k, (side, people) in enumerate((("yes", yes), ("no", no))):
            jx = rx + (region_w - 2 * jw - gap) / 2 + k * (jw + gap)
            blend(frame, back, jx, jy, op)
            for i, (voter, name) in enumerate(people[: cols * rows]):
                r, c = divmod(i, cols)
                tx = jx + int(10 * u) + c * step + (jw - int(20 * u) - (cols * step - int(5 * u))) / 2
                ty = jy + jh - int(10 * u) - ball - r * step
                b = self._balls.get(voter)
                if b is None or b["side"] != side:
                    start = (tx, jy - 70 * u) if b is None else (b["x"], b["y"])
                    b = self._balls[voter] = {"side": side, "sx": start[0], "sy": start[1], "tx": tx, "ty": ty,
                                              "t0": now, "drop": b is None, "x": start[0], "y": start[1]}
                elif (b["tx"], b["ty"]) != (tx, ty):
                    b.update({"sx": b["x"], "sy": b["y"], "tx": tx, "ty": ty, "t0": now, "drop": False})
                q_ = (now - b["t0"]) / (0.9 if b["drop"] else 0.5)
                e = ease_out_bounce(q_) if b["drop"] else ease_in_out_cubic(min(1.0, q_))
                b["x"] = b["sx"] + (b["tx"] - b["sx"]) * min(1.0, e if not b["drop"] else 1.0)
                b["y"] = b["sy"] + (b["ty"] - b["sy"]) * e
                blend(frame, self._ball(name, side, ball), b["x"], b["y"], op)
            blend(frame, front, jx, jy, op)
            num = self._text(str(len(people)), 46 * u, display=True)
            blend(frame, num, jx + (jw - num.shape[1]) / 2, jy + jh + 14 * u, op)
            col = mix(self.yes_colour if side == "yes" else self.no_colour, (255, 255, 255), 0.45)
            lab = self._text(f"{(self.yes_label if side == 'yes' else self.no_label).upper()} · {self._pct(len(people), total)}%",
                             15 * u, colour=col)
            blend(frame, lab, jx + (jw - lab.shape[1]) / 2, jy + jh + 14 * u + num.shape[0] + 2 * u, op)
        gone = set(self._balls) - set(self.votes)
        for voter in gone:
            del self._balls[voter]

    def _wrapped_question(self, size, max_w):
        key = ("qwrap", self.question, int(size), int(max_w))
        if key not in self._sprites:
            f = dfont(int(size), 700)
            lines = wrap_text(self.question, f, int(max_w))[:3]
            lh = int(size * 1.22)
            pad = int(size * 0.4)
            img = Image.new("RGBA", (int(max_w) + 2 * pad, lh * len(lines) + 2 * pad), (0, 0, 0, 0))
            sh = Image.new("L", img.size, 0)
            for i, line in enumerate(lines):
                ImageDraw.Draw(sh).text((pad, pad + i * lh + 2), line, font=f, fill=200)
            layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
            layer.putalpha(sh.filter(ImageFilter.GaussianBlur(size * 0.2)))
            img = Image.alpha_composite(img, layer)
            d = ImageDraw.Draw(img)
            for i, line in enumerate(lines):
                d.text((pad, pad + i * lh), line, font=f, fill=(255, 255, 255, 255))
            self._sprites[key] = to_array(img)
        return self._sprites[key]

    # E ---- Scoreboard ---------------------------------------------------------------------
    def _digit_halves(self, ch, tw, th):
        key = ("digit", ch, tw, th)
        if key not in self._sprites:
            s = 2
            img = Image.new("RGBA", (tw * s, th * s), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            r = int(9 * self.u * s)
            d.rounded_rectangle((0, 0, tw * s - 1, th * s // 2 - 1), r, fill=(26, 45, 68, 255))
            d.rectangle((0, th * s // 2 - r, tw * s - 1, th * s // 2 - 1), fill=(26, 45, 68, 255))
            d.rounded_rectangle((0, th * s // 2, tw * s - 1, th * s - 1), r, fill=(18, 35, 58, 255))
            d.rectangle((0, th * s // 2, tw * s - 1, th * s // 2 + r), fill=(18, 35, 58, 255))
            d.text((tw * s / 2, th * s / 2), ch, font=dfont(int(th * s * 0.74), 700), fill=(255, 255, 255, 255), anchor="mm")
            d.rectangle((0, th * s // 2 - s, tw * s - 1, th * s // 2 + s), fill=(6, 18, 31, 255))
            a = to_array(img.resize((tw, th), Image.LANCZOS))
            self._sprites[key] = (a[: th // 2].copy(), a[th // 2:].copy())
        return self._sprites[key]

    def _score(self, frame, now, op, p, yes, no):
        u, W, H = self.u, self.W, self.H
        tw, th = int(64 * u), int(84 * u)
        width = max(2, len(str(len(yes))), len(str(len(no))))
        values = str(len(yes)).zfill(width) + ":" + str(len(no)).zfill(width)
        team_w, board_h = int(112 * u), int(110 * u)
        flip_w = int(32 * u) + (2 * width) * (tw + int(6 * u)) + int(40 * u)
        board_w = 2 * team_w + flip_w
        bx = (W - board_w) / 2
        by = H - int(40 * u) - int(36 * u) - board_h + (1 - p) * 40 * u
        key = ("board", board_w, board_h, team_w, self.yes_label, self.no_label)
        if key not in self._sprites:
            s = 2
            m = int(24 * u)
            img = Image.new("RGBA", ((board_w + 2 * m) * s, (board_h + 2 * m) * s), (0, 0, 0, 0))
            sh = Image.new("L", img.size, 0)
            ImageDraw.Draw(sh).rounded_rectangle((m * s, (m + 12) * s, (m + board_w) * s, (m + board_h + 12) * s), 16 * s, fill=170)
            img.putalpha(sh.filter(ImageFilter.GaussianBlur(m * s // 2)))
            img = Image.alpha_composite(Image.new("RGBA", img.size, (0, 0, 0, 0)), img)
            d = ImageDraw.Draw(img)
            r = int(16 * u * s)
            d.rounded_rectangle((m * s, m * s, (m + board_w) * s, (m + board_h) * s), r, fill=(6, 18, 31, 255),
                                outline=(255, 255, 255, 40), width=2 * s)
            for k, (label, col) in enumerate(((self.yes_label, self.yes_colour), (self.no_label, self.no_colour))):
                x = m + (0 if k == 0 else board_w - team_w)
                d.rounded_rectangle((x * s, m * s, (x + team_w) * s, (m + board_h) * s), r, fill=(*col, 255))
                d.text(((x + team_w / 2) * s, (m + board_h / 2) * s), label.upper(), font=dfont(int(26 * u * s), 700),
                       fill=(255, 255, 255, 255), anchor="mm")
            img = img.resize((board_w + 2 * m, board_h + 2 * m), Image.LANCZOS)
            self._sprites[key] = (to_array(img), m)
        board, m = self._sprites[key]
        blend(frame, board, bx - m, by - m, op)
        # question tab above, info line below
        qkey = ("tab", self.question)
        if qkey not in self._sprites:
            f = dfont(int(20 * u), 700)
            size = 20 * u
            while size > 12 and dfont(int(size), 700).getlength(self.question) > W - 200 * u:
                size -= 1
            f = dfont(int(size), 700)
            w, h = int(f.getlength(self.question) + 44 * u), int(40 * u)
            img = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
            ImageDraw.Draw(img).rounded_rectangle((0, 0, w * 2 - 1, h * 2 + 30), int(10 * u) * 2, fill=(*GOLD, 255))
            img = img.resize((w, h), Image.LANCZOS)
            ImageDraw.Draw(img).text((w / 2, h / 2), self.question, font=f, fill=(26, 20, 6, 255), anchor="mm")
            self._sprites[qkey] = to_array(img)
        tab = self._sprites[qkey]
        blend(frame, tab, (W - tab.shape[1]) / 2, by - tab.shape[0], op)
        total = len(yes) + len(no)
        info = self._pill(f"LIVE · {self.prompt.upper()} · {total} VOTE{'S' if total != 1 else ''}", 12 * u,
                          (201, 214, 227), self.colours["deep"], 190, dot=(255, 255, 255))
        blend(frame, info, (W - info.shape[1]) / 2, by + board_h + 10 * u, op)
        # the flip digits
        x = bx + team_w + int(16 * u)
        ty = by + (board_h - th) / 2
        for i, ch in enumerate(values):
            if ch == ":":
                colon = self._text(":", 50 * u, display=True, colour=GOLD)
                blend(frame, colon, x + (int(32 * u) - colon.shape[1]) / 2 + 4 * u, ty + (th - colon.shape[0]) / 2 - 4 * u, op)
                x += int(40 * u)
                continue
            shown, prev, t0 = self._digits.get(i, (ch, ch, -1e9))
            if ch != shown:
                prev, shown, t0 = shown, ch, now
                self._digits[i] = (shown, prev, t0)
            q = (now - t0) / 0.45
            new_top, new_bot = self._digit_halves(shown, tw, th)
            old_top, old_bot = self._digit_halves(prev, tw, th)
            half = th // 2
            if q >= 1:
                blend(frame, new_top, x, ty, op)
                blend(frame, new_bot, x, ty + half, op)
            else:
                blend(frame, new_top, x, ty, op)
                blend(frame, old_bot, x, ty + half, op)
                if q < 0.5:                       # the old top half folds down
                    hh = max(1, int(half * (1 - q * 2)))
                    flap = cv2.resize(old_top, (tw, hh), interpolation=cv2.INTER_AREA)
                    blend(frame, flap, x, ty + half - hh, op)
                else:                             # the new bottom half unfolds
                    hh = max(1, int(half * (q * 2 - 1)))
                    flap = cv2.resize(new_bot, (tw, hh), interpolation=cv2.INTER_AREA)
                    blend(frame, flap, x, ty + half, op)
            x += tw + int(6 * u)

    # F ---- Swipe ---------------------------------------------------------------------------
    def _card(self, name, side, w, h):
        key = ("card", name, side, w, h)
        if key not in self._sprites:
            u, s = self.u, 2
            bkey = ("cardbase", side, w, h)
            if bkey not in self._sprites:          # the card itself, drawn once per side
                m = int(14 * u)
                img = Image.new("RGBA", ((w + 2 * m) * s, (h + 2 * m) * s), (0, 0, 0, 0))
                sh = Image.new("L", img.size, 0)
                ImageDraw.Draw(sh).rounded_rectangle((m * s, (m + 6) * s, (m + w) * s, (m + h + 6) * s), int(14 * u) * s, fill=120)
                img.putalpha(sh.filter(ImageFilter.GaussianBlur(m * s // 2)))
                img = Image.alpha_composite(Image.new("RGBA", img.size, (0, 0, 0, 0)), img)
                d = ImageDraw.Draw(img)
                d.rounded_rectangle((m * s, m * s, (m + w) * s, (m + h) * s), int(14 * u) * s, fill=(*self.colours["deep"], 225),
                                    outline=(255, 255, 255, 30), width=s)
                col = self.yes_colour if side == "yes" else self.no_colour
                ex = (m + 2) if side == "yes" else (m + w - 6)
                d.rounded_rectangle((ex * s, (m + 8) * s, (ex + 4) * s, (m + h - 8) * s), 2 * s, fill=(*col, 255))
                self._sprites[bkey] = (img.resize((w + 2 * m, h + 2 * m), Image.LANCZOS), m)
            base, m = self._sprites[bkey]
            img = base.copy()
            av = Image.fromarray(self._avatar(name, int(30 * u)))
            img.alpha_composite(av, (m + int(14 * u), m + (h - av.height) // 2))
            ImageDraw.Draw(img).text((m + int(54 * u), m + h / 2), name[:26], font=font(int(15 * u), "semibold"),
                                     fill=(255, 255, 255, 255), anchor="lm")
            self._sprites[key] = (to_array(img), m)
        return self._sprites[key]

    def _swipe(self, frame, now, op, p, yes, no):
        u, W, H = self.u, self.W, self.H
        q = self._question_line(30 * u, W - 200 * u)
        blend(frame, q, (W - q.shape[1]) / 2, 26 * u - (1 - p) * 20 * u, op)
        hint = self._text(self.prompt, 14 * u, "semibold", (201, 214, 227), shadow=True)
        blend(frame, hint, (W - hint.shape[1]) / 2, 26 * u + q.shape[0] - 4 * u, op)
        cw, ch = int(250 * u), int(50 * u)
        flying = {f["voter"] for f in self._flying if now - f["t0"] < 0.8}
        piles = {"no": (int(40 * u), no), "yes": (int(W - 40 * u - cw), yes)}
        tops = {}
        for side, (px, people) in piles.items():
            col = mix(self.yes_colour if side == "yes" else self.no_colour, (255, 255, 255), 0.4)
            num = self._text(str(len(people)), 54 * u, display=True, colour=col)
            lab = self._text((self.yes_label if side == "yes" else self.no_label).upper(), 15 * u, colour=col)
            hy = int(150 * u)
            if side == "no":
                blend(frame, num, px, hy, op)
                blend(frame, lab, px + num.shape[1] + 8 * u, hy + num.shape[0] - lab.shape[0] - 8 * u, op)
            else:
                blend(frame, num, px + cw - num.shape[1], hy, op)
                blend(frame, lab, px + cw - num.shape[1] - 8 * u - lab.shape[1], hy + num.shape[0] - lab.shape[0] - 8 * u, op)
            landed = [(v, n) for v, n in people if v not in flying]
            cy = int(216 * u)
            tops[side] = (px, cy)
            for k, (v, n) in enumerate(reversed(landed[-3:])):
                card, m = self._card(n, side, cw, ch)
                fade = (1.0, 0.55, 0.3)[k]
                sc = (1.0, 0.97, 0.94)[k]
                if sc < 1:
                    card = cv2.resize(card, (int(card.shape[1] * sc), int(card.shape[0] * sc)), interpolation=cv2.INTER_AREA)
                off = (cw - cw * sc) / 2
                blend(frame, card, px - m + off, cy + k * int(60 * u) - m, op * fade)
        # cards on their way
        keep = []
        for f in self._flying:
            q_ = (now - f["t0"]) / 0.8
            if q_ >= 1 or f["voter"] not in self.votes:
                continue
            keep.append(f)
            name = self.votes[f["voter"]][2]
            card, m = self._card(name, f["side"], cw, ch)
            e = ease_in_out_cubic(q_)
            sx, sy = W / 2 - cw / 2, H * 0.42
            tx, ty = tops[f["side"]]
            x = sx + (tx - sx) * e
            y = sy + (ty - sy) * e - math.sin(math.pi * e) * 60 * u
            angle = math.sin(math.pi * e) * (12 if f["side"] == "yes" else -12)
            hh, ww = card.shape[:2]
            M = cv2.getRotationMatrix2D((ww / 2, hh / 2), -angle, 1.0)
            rot = cv2.warpAffine(card, M, (ww, hh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0))
            blend(frame, rot, x - m, y - m, op * min(1.0, q_ * 4))
        self._flying = keep
        # balance bar at the bottom
        bw, bh = int(W - 680 * u), int(12 * u)
        bx, byy = (W - bw) / 2, H - 40 * u - bh
        split = int(bw * (1 - min(max(self.ratio, 0), 1)))
        bar = np.zeros((bh, bw, 4), np.uint8)
        bar[:, :split, :3] = self.no_colour
        bar[:, split:, :3] = self.yes_colour
        bar[..., 3] = 235
        mask = self._round(bw, bh, (255, 255, 255), 255)[..., 3]
        bar[..., 3] = np.minimum(bar[..., 3], mask)
        blend(frame, bar, bx, byy, op)
