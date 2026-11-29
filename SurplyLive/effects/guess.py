"""Guess the number: a guessing game for the whole room, drawn on a measuring tape.

You ask a question with a number for an answer ("How many keys does a piano have?") and everyone
types a guess in the Zoom or Teams chat. Each guess lands on the tape as a dot, with the name and
the number over it for a moment. The tape draws its own scale from the guesses, so nothing on it
gives the answer away. Then, one step at a time:

  ask       the question; guesses come in
  reveal    guessing closes and a pin runs along the tape, counting, to the real number
  winner    whoever came closest stands on the tape beside their guess, with the runners-up

Web addresses (Stream Deck). Keys that cannot be undone ask twice: press again within 4 seconds.
  /effect/guess                 show / hide
  /effect/guess/next            reveal the number, then name the closest (asks twice)
  /effect/guess/back            back to the question: guessing opens again, guesses kept
  /effect/guess/lock            stop taking guesses / take them again
  /effect/guess/hide            hide the guesses on the tape (only the count shows) / show them
  /effect/guess/round           next question, guesses cleared (asks twice)
  /effect/guess/sitout?name=Ana leave someone out of the game / let them back in
"""
import math
import re
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from effects.poll import colour_for, initials
from effects.preshow import dfont
from fx import Effect, blend, ease_in_out_cubic, ease_out_back, ease_out_cubic, font, mix, rgb, to_array

GOLD = (255, 200, 97)
CORAL = (242, 103, 94)
STEPS = ("ask", "reveal", "winner")
MULT = {"k": 1e3, "thousand": 1e3, "thousands": 1e3, "duizend": 1e3, "m": 1e6, "mil": 1e6, "mln": 1e6,
        "million": 1e6, "millions": 1e6, "miljoen": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9, "miljard": 1e9}
FILLER = {"for", "me", "from", "i", "think", "guess", "or", "so", "maybe", "ish", "about", "roughly", "approx",
          "approximately", "around", "say", "my", "is", "it", "its", "it's", "voor", "mij", "denk", "ik", "ongeveer",
          "zo", "rond", "de", "het", "en", "a", "an", "the", "lol", "haha", "pls", "please", "ok", "oke", "okay",
          "final", "answer", "antwoord", "gok", "schat", "zeg", "just", "like", "probably", "waarschijnlijk", "misschien"}
NUM = re.compile(r"(?<![\w.,])(\d{1,3}(?:(?:,\d{3})+|(?:\.\d{3})+|(?: \d{3})+)(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?![\d])")


def clean_name(name: str) -> str:
    """'Maria Souza (she/her)' -> 'Maria Souza'; also '[Host]' and the like."""
    name = re.sub(r"\s*[\(\[\{][^\)\]\}]*[\)\]\}]", " ", str(name))
    return " ".join(name.split())[:40] or "Guest"


def first_name(name: str) -> str:
    parts = name.split()
    return parts[0] if parts else name


def fmt(v: float) -> str:
    """1284 -> '1,284'; 7.5 -> '7.5'."""
    if v is None:
        return "?"
    if abs(v - round(v)) < 1e-9 * max(1.0, abs(v)):
        return f"{int(round(v)):,}"
    text = f"{v:,.2f}".rstrip("0").rstrip(".")
    return text


def short(v: float) -> str:
    """For the marks on the tape: 12,000 -> 12k, 3,500,000 -> 3.5M."""
    a = abs(v)
    if a >= 1e9:
        return f"{v / 1e9:g}B"
    if a >= 1e6:
        return f"{v / 1e6:g}M"
    if a >= 1e4:
        return f"{v / 1e3:g}k"
    return fmt(v)


def nice_step(span: float, marks: int = 6) -> float:
    raw = max(span, 1e-9) / marks
    p = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * p:
            return m * p
    return 10 * p


def parse_answer(text: str):
    """'88 keys' -> (88, '', ' keys'); '$1,200' -> (1200, '$', ''); '8 billion people' -> 8e9, ' people'."""
    text = str(text or "").strip()
    m = NUM.search(text)
    if not m:
        return None, "", ""
    raw = m.group(1).replace(" ", "")
    if re.fullmatch(r"\d{1,3}([.,])\d{3}", raw):
        value = float(raw.replace(",", "").replace(".", ""))       # the answer: '1,284' is a thousand and more
    else:
        value = _plain(raw)
    after = text[m.end():]
    mm = re.match(r"\s*(thousand|duizend|million|miljoen|billion|miljard|mln|bn|k|m|b)\b", after, re.I)
    if mm:
        value *= MULT[mm.group(1).lower()]
        after = after[mm.end():]
    return value, text[:m.start()], after


def _plain(raw: str) -> float:
    """A number with separators that are not in doubt."""
    raw = raw.replace(" ", "")
    if "," in raw and "." in raw:                     # the last one is the decimal mark
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif raw.count(",") > 1 or raw.count(".") > 1:    # 1,284,000 / 1.284.000
        raw = raw.replace(",", "").replace(".", "")
    else:
        raw = raw.replace(",", ".")                   # 7,5 -> 7.5
    return float(raw)


def parse_guess(text: str, answer=None, units=()):
    """A guess from a chat message, or None. See the rules in the README."""
    t = " ".join(str(text or "").split()).lower()
    if not t or len(t) > 60 or t.startswith("+"):
        return None
    found = list(NUM.finditer(t))
    if len(found) != 1:
        return None                                    # none, or two numbers: a time, a date, a range, 8/10
    m = found[0]
    before, after = t[:m.start()], t[m.end():]
    if re.match(r"(st|nd|rd|th|e|ste|de|am|pm|u|h|:|/|-\s*\d|x\s*\d)\b", after) or re.match(r"[:/]", after):
        return None                                    # 2nd, 5pm, 10:30, 12/3
    if re.search(r"[:/]$", before):
        return None
    raw = m.group(1)
    sep = re.fullmatch(r"\d{1,3}([.,])\d{3}", raw)
    if sep:                                            # 1.284 or 1,284: the reading nearer the real number
        big, small = float(raw.replace(sep.group(1), "")), float(raw.replace(",", "."))
        if answer:
            value = big if abs(math.log10(big / abs(answer))) <= abs(math.log10(max(small, 1e-9) / abs(answer))) \
                else small
        else:
            value = big if sep.group(1) == "," else small
    else:
        value = _plain(raw)
    if before.rstrip().endswith("-") and before.endswith("-"):
        value = -value                                 # -5, directly in front of the number
    mm = re.match(r"\s*(thousands|thousand|duizend|millions|million|miljoen|billion|miljard|mln|mil|bn|k|m|b)\b", after)
    if mm:
        word = mm.group(1)
        factor = MULT[word]
        if word not in ("k", "m", "b") or answer is None or abs(answer) >= factor / 2:
            value *= factor                            # '5k' for a race of 5 km stays 5
        after = after[mm.end():]
    words_before = re.findall(r"[^\W\d_]+'?[^\W\d_]*", before)
    words_after = [w for w in re.findall(r"[^\W\d_]+'?[^\W\d_]*", after) if w not in units and w not in FILLER]
    if words_before and words_after:
        return None                                    # 'back in 5 minutes'
    if len(words_before) + len(words_after) > 6:
        return None
    return value


class Guess(Effect):
    keep_on_reload = ("index", "guesses", "sat_out", "step", "closed", "hidden", "revealed_at", "winner_at")
    title = "Guess the number"
    kind = "toggle"
    layer = 71

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.u = self.H / 720
        u = self.u
        self.fade.seconds_in = self.cfg.get("fade_in", 0.6)
        self.fade.seconds_out = self.cfg.get("fade_out", 0.5)
        self.items = []
        for q in self.cfg.get("questions") or []:
            if isinstance(q, dict) and str(q.get("answer", "")).strip():
                self.items.append((str(q.get("question") or ""), str(q.get("answer"))))
        if not self.items:
            self.items = [("How many keys does a piano have?", "88 keys")]
        self.no_over = str(self.cfg.get("winner", "closest")).lower().replace(" ", "_") in (
            "no_over", "without_going_over", "closest_without_going_over", "price_is_right")
        self.show_live = self.cfg.get("show_guesses", True) is not False
        self.runners = max(0, min(3, int(self.cfg.get("runners_up", 2))))
        self.game = str(self.cfg.get("name", "Guess the number"))
        self.prompt = str(self.cfg.get("prompt", "Type your guess in the chat"))
        self.words = {k: str(self.cfg.get(k, d)) for k, d in (
            ("guesses_word", "guesses"), ("answer_word", "The answer"), ("closest_word", "Closest"),
            ("off_by", "off by {n}"), ("spot_on", "Spot on!"), ("closed_text", "Guesses are closed"),
            ("nobody_text", "Nobody guessed"), ("over_text", "Everyone went over"),
            ("suspense_text", "And the closest is…"))}
        self.big_card = self.cfg.get("big_reveal", True) is not False
        self.leave_out = {clean_name(n).lower() for n in (self.cfg.get("leave_out") or []) if str(n).strip()}
        self.scale = max(0.7, min(1.2, float(self.cfg.get("size", 100)) / 100))
        self.tape_colour = rgb(self.cfg.get("tape_colour", "#FFC861"))
        self.tape_opacity = max(0.2, min(1.0, float(self.cfg.get("tape_opacity", 100)) / 100))
        self.plate_colour = rgb(self.cfg.get("plate_colour", ctx["colours"].get("deep", "#061E36")))
        self.plate_opacity = max(0.0, min(1.0, float(self.cfg.get("plate_opacity", 88)) / 100))
        self.index = 0
        self.guesses = {}         # voter -> {"name", "value", "t", "text"}
        self.sat_out = set()      # voters left out by hand
        self.step = "ask"
        self.closed = False
        self.hidden = not self.show_live
        self.revealed_at = None
        self.winner_at = None
        self._armed = None        # (action, until): a second press within 4 s does it
        self._lo = self._hi = None
        self._last = None
        self._spr = {}
        self._version = 0
        self._target = None
        self.notice = ""

    # ---- the question and its answer ------------------------------------------------------------
    @property
    def question(self):
        return self.items[self.index % len(self.items)][0]

    @property
    def answer_text(self):
        return self.items[self.index % len(self.items)][1]

    @property
    def answer(self):
        return parse_answer(self.answer_text)[0]

    def unit(self):
        _v, pre, post = parse_answer(self.answer_text)
        return pre, post

    def with_unit(self, v):
        pre, post = self.unit()
        if abs(abs(v) - 1) < 1e-9 and re.fullmatch(r"\s+[^\W\d_]+s", post):
            post = post[:-1]                               # 1 key, not 1 keys
        return f"{pre}{fmt(v)}{post}"

    def unit_words(self):
        pre, post = self.unit()
        return {w.lower() for w in re.findall(r"[^\W\d_]+", pre + " " + post)}

    # ---- controls -------------------------------------------------------------------------------------
    def set(self, on, now, options=None):
        if on and not self.fade.on:
            self._lo = self._hi = None
            import threading
            threading.Thread(target=self._warm, args=(now,), daemon=True).start()
        self.fade.set(on, now)

    def _warm(self, now):
        """Draw the question panel once off screen, so the first frames are smooth."""
        try:
            u = self.u * self.scale
            dummy = np.zeros((self.H, self.W, 3), np.uint8)
            self._draw_plate(dummy, int(64 * u), int(self.H - 100 * u), u, 1.0, [], now)
            self._draw_count(dummy, int(self.W - 64 * u), int(self.H - 100 * u), u, 1.0, 0)
            for v in range(0, 200, 20):
                self._text(short(v), 13 * u, (40, 30, 10))
        except Exception:  # noqa: BLE001 - only a head start
            pass

    def handle(self, action, now, options):
        sure = str(options.get("sure", "")).lower() in ("1", "true", "yes")
        if action in ("next", "round") and not sure:
            armed = self._armed
            if armed is None or armed[0] != action or now > armed[1]:
                if action == "next" and self.step == "winner":
                    return
                self._armed = (action, now + 4.0)          # asks twice: press again within 4 seconds
                return
        self._armed = None
        if action == "next":
            if not self.fade.on:
                self.set(True, now, {})
            elif self.step == "ask":
                self.step, self.revealed_at, self.closed = "reveal", now, True
            elif self.step == "reveal" and now - (self.revealed_at or now) > 0.3:
                self.step, self.winner_at = "winner", now
                self._prepare_reveal()
        elif action == "back":
            self.step, self.closed, self.revealed_at, self.winner_at = "ask", False, None, None
        elif action == "lock":
            if self.step == "ask":
                self.closed = not self.closed
        elif action == "hide":
            if self.step == "ask":
                self.hidden = not self.hidden
        elif action == "round":
            self.index = (self.index + 1) % len(self.items)
            self._new_round()
        elif action == "go":                               # a scene: question number n (1, 2, ...)
            n = int(options.get("n") or 0)
            if n and (n - 1) % len(self.items) != self.index:
                self.index = (n - 1) % len(self.items)
                self._new_round()
        elif action == "sitout":
            key = self._voter_for(options.get("name", ""))
            if key:
                self.sat_out.symmetric_difference_update({key})
                self._version += 1
        elif action == "chat":
            self._chat(options.get("name", "Guest"), options.get("text", ""), options.get("voter"), now)
        elif action == "add":                              # by hand, for testing: ?name=Ana&value=90
            self._chat(options.get("name", "Guest"), str(options.get("value", "")), None, now)

    def _prepare_reveal(self):
        """Make the winner's pictures in the background, so the big moment does not stutter."""
        import threading
        rank = self.ranking()
        if not rank:
            return
        g = dict(rank[0][1])

        def job():
            try:
                u = self.u * self.scale
                self._big_card(g)
                self._avatar(g["name"], int(64 * u), GOLD)
                self._rays(np.zeros((4, 4, 3), np.uint8), -9999, -9999, u, 0.5, 0.0)
            except Exception:  # noqa: BLE001 - only a head start
                pass
        threading.Thread(target=job, daemon=True).start()

    def _new_round(self):
        self.guesses.clear()
        self.step, self.closed, self.revealed_at, self.winner_at = "ask", False, None, None
        self.hidden = not self.show_live
        self._lo = self._hi = None
        self._version += 1

    def _voter_for(self, name):
        name = clean_name(name).lower()
        for voter, g in self.guesses.items():
            if g["name"].lower() == name or voter.lower() == name:
                return voter
        return name or None

    def _chat(self, name, text, voter, now):
        if not self.fade.on or self.step != "ask" or self.closed:
            return
        name = clean_name(name)
        if name.lower() in self.leave_out:
            return
        voter = " ".join(str(voter or name).split())
        value = parse_guess(text, self.answer, self.unit_words())
        if value is None or voter in self.sat_out:
            return
        old = self.guesses.get(voter)
        if old and old["value"] == value:
            return
        self.guesses[voter] = {"name": name, "value": value, "t": now, "text": str(text)[:40]}
        self._version += 1

    # ---- results --------------------------------------------------------------------------------------
    def playing(self):
        return {v: g for v, g in self.guesses.items() if v not in self.sat_out and g["name"].lower() not in self.leave_out}

    def ranking(self):
        """[(voter, guess)] closest first; a tie goes to whoever typed first."""
        ans = self.answer
        rows = [(v, g) for v, g in self.playing().items() if not (self.no_over and g["value"] > ans + 1e-9)]
        return sorted(rows, key=lambda r: (abs(r[1]["value"] - ans), r[1]["t"]))

    def off_text(self, v):
        d = abs(v - self.answer)
        if d < 1e-9 * max(1.0, abs(self.answer)):
            return self.words["spot_on"]
        return self.words["off_by"].replace("{n}", self.with_unit(d).strip())

    def summary(self) -> dict:
        rank = self.ranking()
        playing = self.playing()
        rows = []
        for v, g in sorted(self.guesses.items(), key=lambda kv: kv[1]["t"]):
            rows.append({"name": g["name"], "guess": self.with_unit(g["value"]), "out": v in self.sat_out,
                         "off": self.off_text(g["value"])})
        winner = rank[0][1] if rank else None
        return {"on": self.fade.on, "step": self.step, "question": self.question, "answer": self.answer_text,
                "n": self.index + 1, "of": len(self.items), "count": len(playing), "closed": self.closed,
                "hidden": self.hidden, "armed": self._armed[0] if self._armed and self._armed[1] > self._now() else None,
                "closest": self.off_text(winner["value"]) if winner else None,
                "closestName": winner["name"] if winner else None, "guesses": rows,
                "winner": {"name": winner["name"], "guess": self.with_unit(winner["value"]),
                           "off": self.off_text(winner["value"])} if winner and self.step == "winner" else None,
                "runners": [{"name": g["name"], "guess": self.with_unit(g["value"]), "off": self.off_text(g["value"])}
                            for _v, g in rank[1:1 + self.runners]] if self.step == "winner" else [],
                "mode": "no_over" if self.no_over else "closest", "people": len(playing),
                "questions": [q or a for q, a in self.items]}

    def _now(self):
        return self._last if self._last is not None else 0.0

    # ---- small pictures ------------------------------------------------------------------------------
    def _cache(self, key, make):
        if key not in self._spr:
            if len(self._spr) > 500:
                for k in list(self._spr)[:250]:
                    self._spr.pop(k, None)
            self._spr[key] = make()
        return self._spr[key]

    def _text(self, text, size, colour, weight="bold", display=False, shadow=False):
        def make():
            f = dfont(int(size), 700) if display else font(int(size), weight)
            l, t, r, b = f.getbbox(text or " ")
            pad = int(size * 0.45) if shadow else 2
            img = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
            if shadow:
                sh = Image.new("L", img.size, 0)
                ImageDraw.Draw(sh).text((pad - l, pad - t + 2), text, font=f, fill=210)
                layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
                layer.putalpha(sh.filter(ImageFilter.GaussianBlur(size * 0.18)))
                img = layer
            ImageDraw.Draw(img).text((pad - l, pad - t), text, font=f, fill=(*colour, 255))
            return to_array(img)
        return self._cache(("t", text, int(size), colour, weight, display, shadow), make)

    def _pill(self, text, size, fg, bg, alpha=230, dot=None):
        def make():
            f = font(int(size), "bold")
            pad, h = int(size * 0.95), int(size * 2.2)
            dot_w = int(size * 1.1) if dot else 0
            w = int(f.getlength(text) + 2 * pad + dot_w)
            img = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
            ImageDraw.Draw(img).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), h, fill=(*bg, alpha))
            img = img.resize((w, h), Image.LANCZOS)
            d = ImageDraw.Draw(img)
            x = pad
            if dot:
                r = size * 0.3
                d.ellipse((x - r, h / 2 - r, x + r, h / 2 + r), fill=(*dot, 255))
                x += dot_w
            d.text((x, h / 2), text, font=f, fill=(*fg, 255), anchor="lm")
            return to_array(img)
        return self._cache(("pill", text, int(size), fg, bg, alpha, dot), make)

    def _bubble(self, name, value):
        u = self.u * self.scale

        def make():
            f1, f2 = font(int(13 * u), "semibold"), font(int(15 * u), "bold")
            a, b = first_name(name), fmt(value)
            w = int(f1.getlength(a) + f2.getlength(b) + 30 * u)
            h, tip = int(28 * u), int(6 * u)
            img = Image.new("RGBA", (w * 2, (h + tip) * 2), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), h, fill=(*self.colours.get("deep", (6, 30, 54)), 238))
            d.polygon([(w - tip * 2, h * 2 - 2), (w + tip * 2, h * 2 - 2), (w, (h + tip) * 2)],
                      fill=(*self.colours.get("deep", (6, 30, 54)), 238))
            img = img.resize((w, h + tip), Image.LANCZOS)
            d = ImageDraw.Draw(img)
            x = 11 * u
            d.text((x, h / 2), a, font=f1, fill=(201, 214, 227, 255), anchor="lm")
            d.text((x + f1.getlength(a) + 8 * u, h / 2), b, font=f2, fill=(*GOLD, 255), anchor="lm")
            return to_array(img)
        return self._cache(("bubble", name, value, round(u, 3)), make)

    def _avatar(self, name, size, ring):
        def make():
            s = int(size) * 3
            img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.ellipse((0, 0, s - 1, s - 1), fill=(*ring, 255))
            b = max(3, s // 12)
            d.ellipse((b, b, s - 1 - b, s - 1 - b), fill=(*colour_for(name), 255))
            d.text((s / 2, s / 2), initials(name), font=font(int(s * 0.36), "bold"),
                   fill=(*self.colours.get("deep", (6, 30, 54)), 255), anchor="mm")
            return to_array(img.resize((int(size), int(size)), Image.LANCZOS))
        return self._cache(("av", name, int(size), ring), make)

    def _plate(self, lines, max_w):
        """A panel with lines of text: [(text, size, colour, weight, display)]."""
        u = self.u * self.scale
        light = sum(self.plate_colour) / 3 > 150
        key = ("plate", tuple(lines), int(max_w), self.plate_colour, self.plate_opacity)

        def make():
            pad_x, pad_y, gap = int(24 * u), int(18 * u), int(6 * u)
            rendered = []
            for text, size, colour, weight, display in lines:
                if light and colour == (255, 255, 255):
                    colour = self.colours.get("deep", (6, 30, 54))
                f = dfont(int(size), 700) if display else font(int(size), weight)
                while f.getlength(text) > max_w - 2 * pad_x and size > 12 * u:
                    size *= 0.94
                    f = dfont(int(size), 700) if display else font(int(size), weight)
                l, t, r, b = f.getbbox(text or " ")
                rendered.append((text, f, colour, r - l, b - t, l, t))
            w = int(min(max_w, max(r[3] for r in rendered) + 2 * pad_x))
            h = int(sum(r[4] for r in rendered) + gap * (len(rendered) - 1) + 2 * pad_y)
            m = int(16 * u)
            img = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
            if self.plate_opacity > 0.05:
                sh = Image.new("L", img.size, 0)
                ImageDraw.Draw(sh).rounded_rectangle((m, m + 6 * u, m + w, m + h + 6 * u), int(18 * u),
                                                     fill=int(110 * self.plate_opacity))
                img.putalpha(sh.filter(ImageFilter.GaussianBlur(10 * u)))
                img = Image.alpha_composite(Image.new("RGBA", img.size, (0, 0, 0, 0)), img)
                ImageDraw.Draw(img).rounded_rectangle((m, m, m + w, m + h), int(18 * u),
                                                      fill=(*self.plate_colour, int(255 * self.plate_opacity)),
                                                      outline=(255, 255, 255, int(30 * self.plate_opacity)))
            d = ImageDraw.Draw(img)
            y = m + pad_y
            for text, f, colour, _w, hh, l, t in rendered:
                if self.plate_opacity < 0.4:                  # words straight over the camera: a shadow
                    for dx, dy in ((0, 2), (1, 2), (-1, 2)):
                        d.text((m + pad_x - l + dx, y - t + dy), text, font=f, fill=(0, 0, 0, 150))
                d.text((m + pad_x - l, y - t), text, font=f, fill=(*colour, 255))
                y += hh + gap
            return to_array(img), m
        return self._cache(key, make)

    # ---- the tape's scale -------------------------------------------------------------------------------
    def _range(self):
        """The ends of the tape (lo, hi) and the values left past its ends."""
        vals = sorted(g["value"] for g in self.playing().values())
        keep = list(vals)
        if len(vals) >= 4:
            q1, q3 = vals[len(vals) // 4], vals[(3 * len(vals)) // 4]
            med = vals[len(vals) // 2]
            iqr = q3 - q1 if q3 > q1 else max(abs(med) * 0.1, 1.0)
            keep = [v for v in vals if q1 - 3 * iqr <= v <= q3 + 3 * iqr]
        if self.step != "ask":
            keep.append(self.answer)
            for _v, g in self.ranking()[:1 + self.runners]:
                keep.append(g["value"])
        if not keep:
            return None
        lo, hi = min(keep), max(keep)
        span = hi - lo
        if span <= 0:
            span = max(abs(hi) * 0.5, 2.0)
            lo, hi = lo - span / 2, hi + span / 2
        pad = span * 0.12
        lo, hi = lo - pad, hi + pad
        if min(keep) >= 0 and lo < 0:
            lo = 0.0
        return lo, hi

    # ---- drawing ------------------------------------------------------------------------------------------
    def active(self, now):
        return self.fade.visible(now)

    def render(self, frame, now):
        level = self.fade.value(now)
        if level <= 0.002:
            self._last = now
            return frame
        dt = 0.0 if self._last is None else min(max(now - self._last, 0.0), 0.1)
        self._last = now
        if self._armed and now > self._armed[1]:
            self._armed = None
        u = self.u * self.scale
        W, H = self.W, self.H
        op = min(1.0, level * 1.4)
        rise = (1 - ease_out_cubic(level)) * 140 * u
        x0, x1 = int(64 * u), int(W - 64 * u)
        th = int(42 * u)
        ty = int(H - 58 * u - th + rise)
        # the scale follows the guesses smoothly
        target = self._range()
        if target is not None:
            if self._lo is None:
                self._lo, self._hi = target
            else:
                k = 1 - math.exp(-5 * dt)
                self._lo += (target[0] - self._lo) * k
                self._hi += (target[1] - self._hi) * k
        lo, hi = (self._lo, self._hi) if self._lo is not None else (0.0, 100.0)
        X = lambda v: x0 + (v - lo) / max(hi - lo, 1e-9) * (x1 - x0)  # noqa: E731

        self._draw_tape(frame, x0, x1, ty, th, lo, hi, op, u, bare=self._lo is None)
        show_dots = not self.hidden or self.step != "ask"
        playing = self.playing()
        rank = self.ranking() if self.step != "ask" else []
        win_voter = rank[0][0] if (rank and self.step == "winner") else None
        runner_voters = [v for v, _g in rank[1:1 + self.runners]] if self.step == "winner" else []

        # dots, stacked where they are close together
        r = int(7 * u)
        levels, positions = [], {}
        if show_dots:
            for voter, g in sorted(playing.items(), key=lambda kv: kv[1]["value"]):
                x = X(g["value"])
                past = 0
                if x < x0 - 2:
                    x, past = x0 - 22 * u, -1
                elif x > x1 + 2:
                    x, past = x1 + 22 * u, 1
                lv = 0
                while lv < len(levels) and abs(x - levels[lv]) < 2 * r + 3:
                    lv += 1
                lv = min(lv, 3)
                if lv < len(levels):
                    levels[lv] = x
                else:
                    levels.append(x)
                positions[voter] = (x, ty - r - 5 * u - lv * (2 * r + 4 * u), past)
            dot_op = op * min(1.0, (now - (self.revealed_at or now)) / 0.6) if (self.hidden and self.step != "ask") else op
            plan = self._plan(win_voter, positions) if win_voter else None
            for voter, (x, y, past) in positions.items():
                col, a, rr = (255, 255, 255), dot_op, r
                if plan is not None:
                    if voter == win_voter:
                        if now >= plan["win"]:
                            continue                       # the winner stands there in person
                        if now >= plan["last"]:            # the last one left: it glows
                            pulse = 0.5 + 0.5 * math.sin((now - plan["last"]) * 10)
                            cv2.circle(frame, (int(x), int(y)), int(r + 4 * u + 3 * u * pulse), GOLD, max(1, int(2 * u)),
                                       cv2.LINE_AA)
                    elif voter in runner_voters and now >= plan["win"]:
                        col = GOLD                         # the runners-up light up with the winner
                    elif voter in plan["out"] and now >= plan["out"][voter]:
                        k = min(1.0, (now - plan["out"][voter]) / 0.3)
                        rr = int(r * (1 - 0.35 * k))
                        a = dot_op * (1 - 0.6 * k)
                        col = mix((255, 255, 255), (120, 130, 140), k)
                        if k < 1:                          # a short flash as it goes out
                            cv2.circle(frame, (int(x), int(y)), int(r + 9 * u * k), (255, 255, 255), 1, cv2.LINE_AA)
                self._dot(frame, x, y, rr, col, a)
                if past:
                    self._arrow(frame, x0 - 10 * u if past < 0 else x1 + 10 * u, ty + th / 2, past, u, dot_op)
            # the name and number over a new guess, for a moment
            if self.step == "ask":
                for voter, g in playing.items():
                    age = now - g["t"]
                    if 0 <= age < 3.5 and voter in positions:
                        x, y, _p = positions[voter]
                        b = self._bubble(g["name"], g["value"])
                        a = min(1.0, age / 0.2) * min(1.0, (3.5 - age) / 0.5)
                        blend(frame, b, x - b.shape[1] / 2, y - r - 4 * u - b.shape[0], op * a)

        plan = self._plan(win_voter, positions) if (win_voter and win_voter in positions) else None
        if plan is not None and now < plan["win"]:
            left = 1 + sum(1 for v, t in plan["out"].items() if now < t)
            self._draw_plate(frame, x0, ty, u, op, rank, now, suspense=left)
        elif plan is not None:
            fade_in = min(1.0, max(0.0, (now - plan["win"] - (3.9 if self.big_card else 0.3)) / 0.5))
            if fade_in > 0:
                self._draw_plate(frame, x0, ty, u, op * fade_in, rank, now)
        else:
            self._draw_plate(frame, x0, ty, u, op, rank, now)
        # the real number: a pin running along the tape, counting
        if self.step in ("reveal", "winner") and self.revealed_at is not None:
            t = min(1.0, (now - self.revealed_at - 0.4) / 2.6)
            t = max(0.0, t)
            ans = self.answer
            e = ease_in_out_cubic(t)
            start = lo
            value = start + (ans - start) * e
            px = X(value)
            self._pin(frame, px, ty, th, u, op, value if t < 1 else ans, t >= 1, now)
        # the closest: their picture on the tape, the stretch to the real number, the plate
        if plan is not None and now >= plan["win"]:
            tw = now - plan["win"]
            t = min(1.0, tw / 0.55)
            gx = positions[win_voter][0]
            ax = X(self.answer)
            size = int(64 * u)
            cy = ty - 6 * u - size / 2
            self._rays(frame, gx, cy, u, op * min(1.0, tw / 0.4) * max(0.0, min(1.0, (5.5 - tw) / 1.5)), now, ty)
            self._confetti(frame, gx, cy, tw, u, op)
            if abs(gx - ax) > 2 and tw > 0.5:
                self._stretch(frame, min(gx, ax), max(gx, ax), ty, th, u, op * min(1.0, (tw - 0.5) / 0.4),
                              self.off_text(rank[0][1]["value"]))
            av = self._avatar(rank[0][1]["name"], size, GOLD)
            sc = max(0.05, ease_out_back(t, 2.2))
            if sc != 1:
                av = cv2.resize(av, (max(2, int(size * sc)), max(2, int(size * sc))), interpolation=cv2.INTER_LINEAR)
            blend(frame, av, gx - av.shape[1] / 2, cy - av.shape[0] / 2, op * min(1.0, t * 3))
            if self.big_card and tw < 4.4:
                card = self._big_card(rank[0][1])
                pop = ease_out_back(min(1.0, max(0.0, (tw - 0.35) / 0.5)), 1.6)
                fade = min(1.0, max(0.0, (4.4 - tw) / 0.5))
                if pop > 0.02:
                    if pop != 1:
                        card = cv2.resize(card, (max(2, int(card.shape[1] * pop)), max(2, int(card.shape[0] * pop))),
                                          interpolation=cv2.INTER_LINEAR)
                    blend(frame, card, W / 2 - card.shape[1] / 2, H * 0.52 - card.shape[0] / 2, op * fade * min(1.0, pop))
        elif self.step == "winner" and win_voter is None and rank == []:
            pass
        self._draw_count(frame, x1, ty, u, op, len(playing))
        return frame

    # ---- the reveal of the closest ----------------------------------------------------------------------
    def _plan(self, win_voter, positions):
        """When each other guess goes out (farthest first, faster at the start, slower at the end),
        and when the winner appears. Starts once the pin has landed."""
        key = (win_voter, self.winner_at, self._version)
        if getattr(self, "_plan_key", None) == key:
            return self._plan_cache
        ans = self.answer
        start = max(self.winner_at or 0.0, (self.revealed_at or 0.0) + 3.1) + 0.4
        others = sorted((v for v in positions if v != win_voter),
                        key=lambda v: -abs(self.guesses[v]["value"] - ans) - (1e12 if self.no_over and self.guesses[v]["value"] > ans else 0))
        n = len(others)
        out, last = {}, start
        if n:
            total = min(3.4, 0.9 + 0.24 * n)
            for i, v in enumerate(others):
                t = start + total * ((i + 1) / n) ** 1.8
                if i == n - 1:
                    t += 0.6                                    # a breath before the last one goes
                out[v] = t
                last = t
        plan = {"out": out, "last": last, "win": last + 0.9 if n else start + 0.6}
        self._plan_key, self._plan_cache = key, plan
        return plan

    def _rays(self, frame, x, y, u, op, now, bottom=None):
        if op <= 0.01:
            return
        size = int(330 * u) // 2 * 2

        def make():
            img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            c = size / 2
            for i in range(18):
                a0 = math.radians(i * 20)
                a1 = math.radians(i * 20 + 8)
                d.polygon([(c, c), (c + c * math.cos(a0), c + c * math.sin(a0)), (c + c * math.cos(a1), c + c * math.sin(a1))],
                          fill=(*GOLD, 120))
            mask = Image.new("L", img.size, 0)
            for k in range(30):                               # soft towards the edge
                rr = c * (1 - k / 30)
                ImageDraw.Draw(mask).ellipse((c - rr, c - rr, c + rr, c + rr), fill=int(255 * (k / 30) ** 0.7))
            img.putalpha(Image.fromarray(np.minimum(np.asarray(img.getchannel("A")), np.asarray(mask))))
            return to_array(img)
        rays = self._cache(("rays", size), make)
        M = cv2.getRotationMatrix2D((size / 2, size / 2), -now * 12, 1.0)
        turned = cv2.warpAffine(rays, M, (size, size), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))
        if bottom is not None:                                # only above the tape
            keep = int(bottom - (y - size / 2))
            turned = turned[:max(1, min(size, keep))]
        blend(frame, turned, x - size / 2, y - size / 2, op)

    def _confetti(self, frame, x, y, tw, u, op):
        if tw > 3.2 or op <= 0.01:
            return
        if getattr(self, "_conf_key", None) != self.winner_at:
            rnd = np.random.default_rng(int((self.winner_at or 0) * 1000) % 100000)
            n = 70
            self._conf = {"vx": rnd.uniform(-420, 420, n), "vy": rnd.uniform(-700, -260, n), "w": rnd.uniform(-9, 9, n),
                          "c": rnd.integers(0, 5, n), "s": rnd.uniform(0.7, 1.3, n)}
            self._conf_key = self.winner_at
        c = self._conf
        cols = [GOLD, (111, 168, 220), (143, 211, 200), CORAL, (255, 255, 255)]
        g = 900
        for i in range(len(c["vx"])):
            px = x + c["vx"][i] * u * tw
            py = y + (c["vy"][i] * tw + 0.5 * g * tw * tw) * u
            if py > self.H or px < 0 or px > self.W:
                continue
            a = c["w"][i] * tw
            w, h = 5 * u * c["s"][i], 9 * u * c["s"][i]
            ca, sa = math.cos(a), math.sin(a)
            pts = np.array([[px + dx * ca - dy * sa, py + dx * sa + dy * ca] for dx, dy in
                            ((-w, -h), (w, -h), (w, h), (-w, h))], np.int32)
            cv2.fillPoly(frame, [pts], cols[int(c["c"][i])], cv2.LINE_AA)

    def _big_card(self, g):
        u = self.u * self.scale
        name, line = g["name"], f"{self.with_unit(g['value'])}  ·  {self.off_text(g['value'])}"

        def make():
            fs, fn, fl = font(int(16 * u), "bold"), dfont(int(48 * u), 700), font(int(22 * u), "semibold")
            label = self.words["closest_word"].upper()
            tw = max(fn.getlength(name), fl.getlength(line), fs.getlength(label)) + 90 * u
            w, h, m, s = int(tw), int(170 * u), int(30 * u), 2
            img = Image.new("RGBA", ((w + 2 * m) * s, (h + 2 * m) * s), (0, 0, 0, 0))
            glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(glow).rounded_rectangle((m * s, m * s, (m + w) * s, (m + h) * s), int(26 * u * s), fill=(*GOLD, 140))
            img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(18 * u * s)))
            ImageDraw.Draw(img).rounded_rectangle((m * s, m * s, (m + w) * s, (m + h) * s), int(26 * u * s),
                                                  fill=(*self.colours.get("deep", (6, 30, 54)), 245), outline=(*GOLD, 255),
                                                  width=int(3 * s))
            img = img.resize((w + 2 * m, h + 2 * m), Image.LANCZOS)
            d = ImageDraw.Draw(img)
            cx = (w + 2 * m) / 2
            d.text((cx, m + 34 * u), label, font=fs, fill=(*GOLD, 255), anchor="mm")
            d.text((cx, m + 84 * u), name, font=fn, fill=(255, 255, 255, 255), anchor="mm")
            d.text((cx, m + 134 * u), line, font=fl, fill=(201, 214, 227, 255), anchor="mm")
            return to_array(img)
        return self._cache(("bigcard", name, line, round(u, 3)), make)

    def _draw_tape(self, frame, x0, x1, ty, th, lo, hi, op, u, bare=False):
        y0, y1 = max(0, int(ty - 2)), min(self.H, int(ty + th + 3))
        if y1 <= y0:
            return
        region = frame[y0:y1].copy()
        tape = self.tape_colour
        dark = sum(tape) / 3 > 140
        ink = (40, 30, 10) if dark else (245, 245, 245)
        edge = mix(tape, (0, 0, 0), 0.25)
        cv2.rectangle(frame, (x0, int(ty)), (x1, int(ty + th)), tape, -1, cv2.LINE_AA)
        cv2.line(frame, (x0, int(ty + th)), (x1, int(ty + th)), edge, max(1, int(2 * u)), cv2.LINE_AA)
        hook = mix(tape, (60, 60, 60), 0.6)                            # the metal hook at the start of the tape
        cv2.rectangle(frame, (int(x0 - 9 * u), int(ty - 4 * u)), (x0, int(ty + th + 4 * u)), hook, -1, cv2.LINE_AA)
        if not bare:
            step = nice_step(hi - lo, max(4, int((x1 - x0) / (150 * u))))
            minor = step / (4 if str(step / 10 ** math.floor(math.log10(step)))[:1] == "2" else 5)
            first = math.ceil(lo / minor) * minor
            v, n = first, 0
            while v <= hi and n < 400:
                x = int(x0 + (v - lo) / (hi - lo) * (x1 - x0))
                major = abs(v / step - round(v / step)) < 1e-6
                cv2.line(frame, (x, int(ty)), (x, int(ty + (16 if major else 8) * u)), ink, max(1, int((2 if major else 1) * u)),
                         cv2.LINE_AA)
                if major and x0 + 14 * u < x < x1 - 14 * u:
                    lab = self._text(short(round(v, 6)), 13 * u, ink)
                    blend(frame, lab, x - lab.shape[1] / 2, ty + 19 * u, 1.0)
                v = first + (n + 1) * minor
                n += 1
        if self.tape_opacity * op < 0.999:
            a = self.tape_opacity * op
            frame[y0:y1] = cv2.addWeighted(frame[y0:y1], a, region, 1 - a, 0)

    def _dot(self, frame, x, y, r, colour, op):
        if op <= 0.01:
            return
        x, y = int(round(x)), int(round(y))
        y0, y1, x0, x1 = max(0, y - r - 3), min(self.H, y + r + 4), max(0, x - r - 3), min(self.W, x + r + 4)
        if y1 <= y0 or x1 <= x0:
            return
        region = frame[y0:y1, x0:x1].copy()
        cv2.circle(frame, (x, y + 1), r + 1, (0, 0, 0), -1, cv2.LINE_AA)
        cv2.circle(frame, (x, y), r, colour, -1, cv2.LINE_AA)
        cv2.circle(frame, (x, y), r, self.colours.get("deep", (6, 30, 54)), max(1, int(r / 4)), cv2.LINE_AA)
        if op < 0.999:
            frame[y0:y1, x0:x1] = cv2.addWeighted(frame[y0:y1, x0:x1], op, region, 1 - op, 0)

    def _arrow(self, frame, x, y, direction, u, op):
        pts = np.array([[x + direction * 7 * u, y], [x - direction * 5 * u, y - 8 * u], [x - direction * 5 * u, y + 8 * u]],
                       np.int32)
        region = frame.copy() if op < 0.999 else None
        cv2.fillPoly(frame, [pts], (255, 255, 255), cv2.LINE_AA)
        if region is not None:
            cv2.addWeighted(frame, op, region, 1 - op, 0, dst=frame)

    def _pin(self, frame, x, ty, th, u, op, value, landed, now):
        deep = self.colours.get("deep", (6, 30, 54))
        top = int(ty - 70 * u)
        x = int(round(x))
        cv2.line(frame, (x + 1, top + 2), (x + 1, int(ty + th)), (0, 0, 0), max(2, int(3 * u)), cv2.LINE_AA)
        cv2.line(frame, (x, top), (x, int(ty + th)), CORAL, max(2, int(3 * u)), cv2.LINE_AA)
        cv2.circle(frame, (x, top), int(9 * u), CORAL, -1, cv2.LINE_AA)
        cv2.circle(frame, (x, top), int(9 * u), (255, 255, 255), max(1, int(2 * u)), cv2.LINE_AA)
        text = self.with_unit(round(value) if not landed and abs(self.answer) >= 20 else value)
        lab = self._pill(text, 20 * u if landed else 17 * u, (255, 255, 255) if not landed else deep,
                         deep if not landed else GOLD, 240)
        blend(frame, lab, x - lab.shape[1] / 2, top - 14 * u - lab.shape[0], op)
        if landed:
            cap = self._text(self.words["answer_word"].upper(), 11 * u, GOLD, shadow=True)
            blend(frame, cap, x - cap.shape[1] / 2, top - 18 * u - lab.shape[0] - cap.shape[0], op)

    def _stretch(self, frame, xa, xb, ty, th, u, op, text):
        xa, xb = int(xa), int(xb)
        y0, y1 = int(ty), int(ty + th)
        if xb - xa < 2 or op <= 0.01:
            return
        region = frame[y0:y1, xa:xb].copy()
        frame[y0:y1, xa:xb] = (frame[y0:y1, xa:xb] * 0.45 + np.array(CORAL, np.float32) * 0.55).astype(np.uint8)
        frame[y0:y1, xa:xb] = cv2.addWeighted(frame[y0:y1, xa:xb], op, region, 1 - op, 0)
        lab = self._pill(text, 12 * u, (255, 255, 255), self.colours.get("deep", (6, 30, 54)), 235)
        blend(frame, lab, (xa + xb) / 2 - lab.shape[1] / 2, ty + th + 5 * u, op)

    def _draw_plate(self, frame, x0, ty, u, op, rank, now, suspense=None):
        white, soft = (255, 255, 255), (201, 214, 227)
        max_w = min(self.W * 0.62, 760 * u)
        if suspense is not None:
            lines = [(self.game.upper(), 13 * u, GOLD, "bold", False),
                     (self.words["suspense_text"], 27 * u, white, "bold", True),
                     (f"{suspense} left", 15 * u, soft, "semibold", False)]
        elif self.step == "winner":
            if rank:
                v, g = rank[0]
                lines = [(self.words["closest_word"].upper(), 13 * u, GOLD, "bold", False),
                         (g["name"], 30 * u, white, "bold", True),
                         (f"{self.with_unit(g['value'])}  ·  {self.off_text(g['value'])}", 17 * u, soft, "semibold", False)]
                others = rank[1:1 + self.runners]
                if others:
                    lines.append(("   ".join(f"{i}. {first_name(o['name'])} {self.with_unit(o['value'])} ({self.off_text(o['value'])})"
                                           for i, (_v, o) in enumerate(others, 2)), 14 * u, soft, "semibold", False))
            else:
                text = self.words["over_text"] if (self.no_over and self.playing()) else self.words["nobody_text"]
                lines = [(self.game.upper(), 13 * u, GOLD, "bold", False), (text, 26 * u, white, "bold", True)]
        else:
            lines = [(self.game.upper(), 13 * u, GOLD, "bold", False)]
            if self.question:
                lines.append((self.question, 27 * u, white, "bold", True))
            sub = self.words["closed_text"] if self.closed else self.prompt
            if self.no_over and self.step == "ask":
                sub += "  ·  closest without going over"
            lines.append((sub, 15 * u, soft, "semibold", False))
        plate, m = self._plate(lines, max_w)
        y = ty - 64 * u - plate.shape[0] + m
        a = op
        blend(frame, plate, x0 - m - 8 * u, y, a)

    def _draw_count(self, frame, x1, ty, u, op, n):
        word = self.words["guesses_word"].upper()
        text = f"{n} {word}" if not self.closed else f"{self.words['closed_text'].upper()}  ·  {n}"
        if self.step != "ask":
            text = f"{n} {word}"
        pill = self._pill(text, 12 * u, GOLD, self.colours.get("deep", (6, 30, 54)), 215, dot=GOLD if self.step == "ask" and not self.closed else None)
        blend(frame, pill, x1 - pill.shape[1], ty - 100 * u - pill.shape[0], op)
