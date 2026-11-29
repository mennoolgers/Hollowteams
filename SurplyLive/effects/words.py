"""Word cloud: ask a question ("One word: how do you feel today?"), people type a word in the
Teams or Zoom chat, and the words appear beside you. The more people type a word, the bigger
it grows; words glide to their new place when the cloud changes.

Web addresses (Stream Deck):
  /effect/words                  show / hide the word cloud
  /effect/words?text=Your%20question   show it with your own question
  /effect/words/next             next question from config.yaml (the cloud starts empty)
  /effect/words/reset            empty the cloud
  /effect/words/add?text=energy  add a word by hand (also handy for testing)

Every person counts once per word. Short answers (up to three words, like "team spirit")
stay together; longer messages give their important words. Filler words are left out.
"""
import math
import re
import threading
import unicodedata

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from effects.preshow import dfont, tracked
from fx import Effect, blend, blend_card, ease_in_out_cubic, ease_out_back, ease_out_cubic, font, mix, rgb, to_array

STOP = set("""
a an the and or but so of to in on at by for with from as is are was were be been being am i im
me my we our you your it its this that these those he she they them his her their there here
what which who how why when where do does did done have has had will would can could should
just very really quite more most much many some any all no not yes ok okay oh hi hello hey
thanks thank please also too then than like feel feeling today now about into out up down bit
little kind sort lot pretty somewhat
de het een en of maar dus van te in op aan bij voor met uit als is zijn was waren ben bent
ik me mij mijn wij we ons onze jij je jou jouw u uw hij zij ze hun het dit dat deze die daar
hier wat wie hoe waarom wanneer waar doe doet deed heb hebt heeft had hadden zal zou kan kun
kunnen moet moeten ook dan nog al niet geen ja nee wel heel erg echt zeer veel meer meest
hallo hoi dag goedemorgen bedankt dank voel gevoel vandaag nu er om tot na over naar beetje
best wat
""".split())
SIZES = (0.034, 0.105)        # smallest and biggest word, part of the picture height
MAX_WORDS = 45
GLIDE = 7.0                   # how fast words glide to their new place (higher = faster)


def clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text).strip().lower()
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"[^\w\s'’-]", " ", text)
    return " ".join(text.split())


def terms_in(text: str) -> list:
    """The word(s) a chat message adds to the cloud."""
    words = [w.strip("'’-") for w in clean(text).split()]
    words = [w for w in words if w and not w.isdigit()]
    if not words:
        return []
    meaningful = [w for w in words if w not in STOP and len(w) > 1]
    if len(words) <= 3 and meaningful:
        while words and words[0] in STOP:          # "a team" -> "team", "very proud" stays
            words = words[1:]
        while words and words[-1] in STOP:
            words = words[:-1]
        phrase = " ".join(words)
        return [phrase] if 1 < len(phrase) <= 28 else []
    return list(dict.fromkeys(w for w in meaningful if 2 < len(w) <= 20))[:3]


class Words(Effect):
    # what carries over when the Settings page changes this effect's settings
    keep_on_reload = ("votes", "first", "question", "q_index", "inbox")
    title = "Word cloud"
    kind = "toggle"
    layer = 23               # like slides and the map: beside you

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.fade.seconds_in = self.cfg.get("fade_in", 0.7)
        self.fade.seconds_out = self.cfg.get("fade_out", 0.55)
        self.questions = [str(q) for q in self.cfg.get("questions", ["One word: how do you feel today?"])]
        self.q_index = 0
        self.question = self.questions[0] if self.questions else ""
        self.prompt = str(self.cfg.get("prompt", "Type one word in the chat"))
        self.label = str(self.cfg.get("label", "Word cloud")).upper()
        self.lookback = float(self.cfg.get("lookback_seconds", 120))
        self.shade = float(self.cfg.get("shade", 0.75))
        self.camera_shift = float(self.cfg.get("camera_shift", 0.7))
        palette = self.cfg.get("colours") or ["#FFFFFF", "#6FA8DC", "#8FD3C8", "#F4A6A0", "#B79CED", "#A8C8F0"]
        self.palette = [rgb(c) for c in palette]
        self.top_colour = rgb(self.cfg.get("top_colour", "#FFC861"))

        self.u = self.H * 0.88 / 950
        self.w = int(self.W * 0.5)
        self.h = int(self.H * 0.88)
        self.header = int(152 * self.u)
        self.m = int(self.H * 0.05)

        self.inbox = []                 # recent chat messages: (time, voter, text)
        self.votes = {}                 # term -> set of voters
        self.first = {}                 # term -> time it first appeared
        self.items = {}                 # term -> {"x", "y", "s"} now (s = size factor 0..1)
        self.targets = {}               # term -> (x, y, font px, colour)
        self._version = 0
        self._laid_out = -1
        self._last = None
        self._sprites = {}
        self._full_shade = None
        self._card = None
        self._card_for = None
        self._lock = threading.Lock()
        self._busy = False
        self._card_busy = True
        threading.Thread(target=self._card_job, daemon=True).start()

    # ---- controls ----------------------------------------------------------
    def set(self, on, now, options=None):
        was_on = self.fade.on
        if on and options and options.get("text"):
            self._new_question(str(options["text"]))
        super().set(on, now, options)
        if on and not was_on:
            self._take_inbox(now, lookback=True)

    def press(self, now, options):
        if options.get("text"):
            self._new_question(str(options["text"]))
            if self.fade.on:
                return
        super().press(now, options)

    def _new_question(self, text):
        if text != self.question:
            self.question = text
            self._reset()

    def _reset(self):
        self.votes.clear()
        self.first.clear()
        self.items.clear()
        self.targets = {}
        self.inbox.clear()
        self._version += 1

    def handle(self, action, now, options):
        if action == "chat":
            self.inbox.append((now, str(options.get("voter") or options.get("name") or "?"),
                               str(options.get("text") or "")))
            self.inbox = [m for m in self.inbox if now - m[0] < max(self.lookback, 10)][-400:]
            if self.fade.on:
                self._take_inbox(now)
        elif action == "reset":
            self._reset()
        elif action == "next":
            if options.get("text"):
                self.question = str(options["text"])
            elif self.questions:
                self.q_index = (self.q_index + 1) % len(self.questions)
                self.question = self.questions[self.q_index]
            self._reset()
        elif action == "question":                # a scene's own question (same one: keep the words)
            if options.get("text"):
                self._new_question(str(options["text"]))
        elif action == "add":
            text = str(options.get("text") or options.get("word") or "")
            self.inbox.append((now, f"hand:{len(self.inbox)}:{now}", text))
            self._take_inbox(now)

    def _take_inbox(self, now, lookback=False):
        changed = False
        for t, voter, text in self.inbox:
            if lookback and now - t > self.lookback:
                continue
            for term in terms_in(text):
                voters = self.votes.setdefault(term, set())
                if voter not in voters:
                    voters.add(voter)
                    self.first.setdefault(term, now)
                    changed = True
        self.inbox.clear()
        if changed:
            self._version += 1

    def summary(self) -> dict:
        top = sorted(self.votes.items(), key=lambda kv: (-len(kv[1]), self.first.get(kv[0], 0)))
        people = len({v for voters in self.votes.values() for v in voters})
        return {"on": self.fade.on, "question": self.question, "people": people, "words": len(top),
                "top": [{"word": k, "count": len(v)} for k, v in top[:10]]}

    # ---- layout ----------------------------------------------------------------
    def _colour(self, term, rank):
        if rank == 0:
            return self.top_colour
        h = 0
        for ch in term:
            h = (h * 31 + ord(ch)) & 0xFFFFFF
        return self.palette[h % len(self.palette)]

    def _layout_job(self, version, votes):
        try:
            targets = self._layout(votes)
            for term, (_x, _y, px, colour) in targets.items():
                self._word(term, px, colour)         # draw the words here too, not in the video thread
            self.targets = targets
        finally:
            self._laid_out, self._busy = version, False

    def _layout(self, votes):
        """Biggest word in the middle, the others spiral outwards without overlapping."""
        ranked = sorted(votes.items(), key=lambda kv: (-len(kv[1]), self.first.get(kv[0], 0)))[:MAX_WORDS]
        if not ranked:
            return {}
        top = len(ranked[0][1])
        area_w, area_h = self.w - 60 * self.u, self.h - self.header - 50 * self.u
        cx, cy = self.w / 2, self.header + 10 * self.u + area_h / 2
        scale = 1.0
        for _attempt in range(9):
            placed, boxes, ok = {}, [], True
            for rank, (term, voters) in enumerate(ranked):
                weight = math.sqrt(len(voters) / top) if top > 1 else 1.0
                if top == 1:
                    weight = 0.55
                px = max(12, int(self.H * (SIZES[0] + (SIZES[1] - SIZES[0]) * weight) * scale))
                f = dfont(px, 700 if weight > 0.5 else 600)
                l, t, r, b = f.getbbox(term)
                tw, th = r - l + 10 * self.u, b - t + 6 * self.u
                spot = None
                for step in range(900):
                    a = step * 0.32
                    rad = 2.2 * self.u * a
                    x = cx + rad * math.cos(a) * 1.35 - tw / 2
                    y = cy + rad * math.sin(a) - th / 2
                    if x < 30 * self.u or x + tw > self.w - 30 * self.u or \
                            y < self.header + 6 * self.u or y + th > self.h - 30 * self.u:
                        if rad > max(area_w, area_h):
                            break
                        continue
                    box = (x, y, x + tw, y + th)
                    if all(box[2] <= o[0] or box[0] >= o[2] or box[3] <= o[1] or box[1] >= o[3] for o in boxes):
                        spot = box
                        break
                if spot is None:
                    ok = False
                    break
                boxes.append(spot)
                placed[term] = ((spot[0] + spot[2]) / 2, (spot[1] + spot[3]) / 2, px, self._colour(term, rank))
            if ok:
                return placed
            scale *= 0.88
        return placed                               # what fitted

    # ---- drawing -----------------------------------------------------------------
    def _word(self, term, px, colour):
        key = (term, px, colour)
        if key not in self._sprites:
            if len(self._sprites) > 400:
                self._sprites.clear()
            f = dfont(px, 700 if px > self.H * 0.06 else 600)
            l, t, r, b = f.getbbox(term)
            pad = int(px * 0.35)
            w, h = r - l + 2 * pad, b - t + 2 * pad
            img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            glow = Image.new("L", (w, h), 0)
            ImageDraw.Draw(glow).text((pad - l, pad - t), term, font=f, fill=90)
            layer = Image.new("RGBA", (w, h), (*colour, 0))
            layer.putalpha(glow.filter(ImageFilter.GaussianBlur(px * 0.18)))
            img = Image.alpha_composite(img, layer)
            ImageDraw.Draw(img).text((pad - l, pad - t), term, font=f, fill=(*colour, 255))
            self._sprites[key] = to_array(img)
        return self._sprites[key]

    def _card_job(self):
        try:
            self._build_card()
        finally:
            self._card_busy = False

    def _build_card(self):
        question = self.question                    # the question this card is drawn for
        w, h, u, m, header = self.w, self.h, self.u, self.m, self.header
        radius = int(26 * u)
        img = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
        shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle((m, m + m // 4, m + w, m + h + m // 4), radius, fill=(0, 0, 0, 140))
        img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(m // 2)))
        card = Image.new("RGBA", (w, h), (*self.colours["deep"], 255))
        glow = Image.new("L", (64, 64), 0)              # soft light behind the cloud
        ImageDraw.Draw(glow).ellipse((6, 10, 58, 60), fill=80)
        glow = glow.filter(ImageFilter.GaussianBlur(9)).resize((w, h - header))
        tint = Image.new("RGBA", (w, h - header), (*mix(self.colours["deep"], self.colours["accent"], 0.28), 255))
        card.paste(tint, (0, header), glow)
        d = ImageDraw.Draw(card)
        left = int(18 * u)
        room = w - left - int(30 * u) - int(150 * u)
        size = 36
        while size > 22 and dfont(int(size * u), 700).getlength(question) > room:
            size -= 2
        tracked(d, (left + int(16 * u), int(34 * u)), self.label, font(int(15 * u), "bold"),
                (*self.top_colour, 255), 3 * u, "l")
        d.ellipse((left, int(30 * u), left + int(8 * u), int(38 * u)), fill=(*self.top_colour, 255))
        d.text((left, int(74 * u)), question, font=dfont(int(size * u), 700),
               fill=(*self.colours["text"], 255), anchor="lm")
        d.text((left, int(116 * u)), self.prompt, font=font(int(20 * u), "medium"),
               fill=(*mix(self.colours["text"], self.colours["accent"], 0.45), 255), anchor="lm")
        d.line((left, header - 1, w - left, header - 1), fill=(*mix(self.colours["deep"], self.colours["accent"], 0.3), 255),
               width=max(1, int(u)))
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=255)
        img.paste(card, (m, m), mask)
        ImageDraw.Draw(img).rounded_rectangle((m, m, m + w - 1, m + h - 1), radius,
                                              outline=(*self.colours["accent"], 60), width=max(1, int(1.5 * u)))
        self._card = (to_array(img), (m + radius, m + radius, m + w - radius, m + h - radius))
        self._card_for = question

    def _counter(self):
        s = self.summary()
        key = ("counter", s["people"], s["words"])
        if key not in self._sprites:
            u = self.u
            img = Image.new("RGBA", (int(240 * u), int(90 * u)), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.text((img.width, int(30 * u)), str(s["people"]), font=dfont(int(44 * u), 700),
                   fill=(*self.colours["text"], 255), anchor="rm")
            sub = f"{'answers' if s['people'] != 1 else 'answer'} · {s['words']} word{'s' if s['words'] != 1 else ''}"
            d.text((img.width, int(66 * u)), sub.upper(), font=font(int(14 * u), "semibold"),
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
        dt = 0.0 if self._last is None else min(max(now - self._last, 0.0), 0.1)
        self._last = now
        if self.inbox and self.fade.on:
            self._take_inbox(now)
        if self._laid_out != self._version and not self._busy:   # arrange in the background (no hitch)
            self._busy, version = True, self._version
            votes = {k: set(v) for k, v in self.votes.items()}
            threading.Thread(target=self._layout_job, args=(version, votes), daemon=True).start()
        if self._card_for != self.question and not self._card_busy:   # (re)draw the card in the background
            self._card_busy = True
            threading.Thread(target=self._card_job, daemon=True).start()
        if self._card is None:
            return frame                            # first moment after starting: card not ready yet

        card_left = self.W - int(self.W * 0.035) - self.w
        shift = int(max(0.0, self.W / 2 - card_left / 2) * self.camera_shift * level)
        if shift > 0:
            moved = np.empty_like(frame)
            moved[:, :self.W - shift] = frame[:, shift:]
            moved[:, self.W - shift:] = frame[:, self.W - 1:self.W]
            frame = moved
        if self.shade > 0:
            frame = self._shade_frame(frame, card_left, level)

        p_in = ease_out_cubic(level)
        offset = (1 - p_in) * (self.w * 0.45 + 80)
        opacity = min(1.0, level * 1.5)
        x0, y0 = card_left + offset, (self.H - self.h) // 2
        sprite, solid = self._card
        if opacity >= 0.998:
            blend_card(frame, sprite, x0 - self.m, y0 - self.m, solid)
        else:
            blend(frame, sprite, x0 - self.m, y0 - self.m, opacity)
        counter = self._counter()
        blend(frame, counter, x0 + self.w - int(30 * self.u) - counter.shape[1], y0 + int(24 * self.u), opacity)

        # words glide to their place and grow; new ones pop in
        k = 1 - math.exp(-GLIDE * dt) if dt else 1.0
        targets = self.targets
        for term in list(self.items):
            if term not in targets:
                del self.items[term]
        for term, (tx, ty, px, colour) in sorted(targets.items(), key=lambda kv: kv[1][2]):
            item = self.items.get(term)
            if item is None:
                item = self.items[term] = {"x": tx, "y": ty, "px": px * 0.6, "born": now}
            item["x"] += (tx - item["x"]) * k
            item["y"] += (ty - item["y"]) * k
            item["px"] += (px - item["px"]) * k
            spr = self._word(term, px, colour)
            age = now - item["born"]
            pop = ease_out_back(min(1.0, age / 0.5), 2.0) if age < 0.5 else 1.0
            factor = max(0.05, item["px"] / px * pop)
            if abs(factor - 1) > 0.01:
                spr = cv2.resize(spr, (max(1, int(spr.shape[1] * factor)), max(1, int(spr.shape[0] * factor))),
                                 interpolation=cv2.INTER_LINEAR)
            blend(frame, spr, x0 + item["x"] - spr.shape[1] / 2, y0 + item["y"] - spr.shape[0] / 2,
                  opacity * min(1.0, age / 0.2))
        if not targets:
            key = ("empty", self.prompt)
            if key not in self._sprites:
                f = font(int(22 * self.u), "medium")
                text = "Waiting for the first word..."
                img = Image.new("RGBA", (int(f.getlength(text) + 20), int(40 * self.u)), (0, 0, 0, 0))
                ImageDraw.Draw(img).text((10, img.height / 2), text, font=f,
                                         fill=(*mix(self.colours["text"], self.colours["accent"], 0.5), 200), anchor="lm")
                self._sprites[key] = to_array(img)
            spr = self._sprites[key]
            breathe = 0.6 + 0.4 * (0.5 + 0.5 * math.sin(now * 2.2))
            blend(frame, spr, x0 + (self.w - spr.shape[1]) / 2,
                  y0 + self.header + (self.h - self.header - spr.shape[0]) / 2, opacity * breathe)
        return frame
