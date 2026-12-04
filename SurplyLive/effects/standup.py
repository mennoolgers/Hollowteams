"""The stand-up wheel: the wheel with the people of the active sprint (first names you typed in the
Sprints panel). When it stops on someone, their card comes up: what they work on, written by you
before the session. Nothing comes from Jira and no points are shown: it is a stand-up, not a score.

Who is on the wheel: only the team of the active sprint (Sprints panel, Stand-up wheel). Whoever had
a turn leaves the wheel; Everyone back puts them all on again.

Web addresses (Stream Deck):
  /effect/standup            show / hide the stand-up wheel
  /effect/standup/spin       spin (shows the wheel first when it is hidden); the card follows
  /effect/standup/reset      everyone back on the wheel
"""
import re
import threading

import cv2
from PIL import Image, ImageDraw

from effects._glass import draw_label, glass_frame
from effects.preshow import dfont
from effects.wheel import Wheel, clean, name_key
from fx import blend, ease_out_back, ease_out_cubic, font, mix, to_array

KEY = re.compile(r"^([A-Z][A-Z0-9]{1,9}-\d{1,6})[\s:.\-–]*(.*)$")


class Standup(Wheel):
    keep_on_reload = Wheel.keep_on_reload + ("team", "cards")
    title = "Stand-up wheel"
    layer = 73
    min_pool = 1              # the last person still gets a spin

    def __init__(self, ctx, cfg):
        cfg = {**cfg, "from_call": False, "from_chat": False, "remove_winners": True,
               "question": cfg.get("question") or "Who's next?"}
        super().__init__(ctx, cfg)
        self.added = {}
        self.team = {}            # key -> first name, the active sprint's team, in your order
        self.cards = {}           # key -> {"items": [...], "note": "..."}

    # ---- who is on the wheel: the sprint's team only
    def everyone(self) -> dict:
        return dict(self.team)

    def handle(self, action, now, options):
        if action == "team":                  # the controller hands over the active sprint's team
            team, cards = {}, {}
            for p in options.get("people") or []:
                name = clean(p.get("name", ""))
                if name:
                    team[name_key(name)] = name
                    cards[name_key(name)] = {"items": list(p.get("items") or [])[:3], "note": str(p.get("note") or "")}
            if cards != self.cards or team != self.team:
                self._static = {k: v for k, v in self._static.items() if not (isinstance(k, tuple) and k[0] == "card")}
            self.team, self.cards = team, cards
            self.removed &= set(team)
            self.tapped_out &= set(team)
            return
        if action in ("add", "people", "chat", "names", "forget"):
            return                            # names only come from the sprint
        super().handle(action, now, options)

    def _tag_text(self, count):
        if not self.team:
            return "STAND-UP  ·  ADD THE TEAM IN THE SPRINTS PANEL"
        if not count and self._spin is None:
            return "STAND-UP  ·  EVERYONE HAD A TURN"
        return f"{self.question.upper()}  ·  {count} TO GO"

    def summary(self) -> dict:
        d = super().summary()
        d["team"] = len(self.team)
        return d

    # ---- the card of the person the wheel stopped on
    def _card(self, key, max_h):
        ck = ("card", key, int(max_h))
        if ck in self._static:
            return self._static[ck]
        u = self.u
        name = self.team.get(key, "")
        data = self.cards.get(key) or {}
        items, note = [x for x in data.get("items") or [] if x], data.get("note") or ""
        deep = self.colours.get("deep", (6, 30, 54))
        primary = self.colours.get("primary", (10, 58, 102))
        accent = self.glass
        white = (255, 255, 255, 255)
        soft = (*mix((255, 255, 255), accent, 0.25), 255)
        w = int(min(self.W - 120 * u, 840 * u))
        pad = int(34 * u)
        fname, ftext, fsmall = dfont(int(44 * u), 700), font(int(23 * u), "medium"), font(int(15 * u), "bold")
        probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        text_w = w - 2 * pad - 66 * u

        def wrap(text, f, width, lines=2):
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

        rows = []
        for i, item in enumerate(items):
            m = KEY.match(item)
            chip, text = (m.group(1), m.group(2) or m.group(1)) if m else ("", item)
            chip_w = (fsmall.getlength(chip) + 22 * u) if chip else 0
            lines = wrap(text, ftext, text_w - (chip_w + 10 * u if chip else 0))
            rows.append((i, chip, chip_w, lines))
        line_h = 31 * u
        h = pad + 30 * u + 56 * u + 14 * u
        h += sum(max(1, len(r[3])) * line_h + 16 * u for r in rows) if rows else 44 * u
        note_lines = wrap(note, ftext, w - 2 * pad - 40 * u) if note else []
        if note_lines:
            h += 4 * u + 30 * u + len(note_lines) * line_h + 10 * u + 6 * u
        h = int(h + pad - 8 * u)
        img, mg = glass_frame(w, h, u, deep, accent, radius=26 * u, body_alpha=238)
        d = ImageDraw.Draw(img)
        x0, y = mg + pad, mg + pad
        draw_label(d, x0, y + 8 * u, "WORKING ON", u, accent)
        y += 26 * u
        d.text((x0, y), name, font=fname, fill=white, anchor="lt")
        y += 56 * u + 14 * u
        if not rows:
            d.text((x0, y + 6 * u), "Nothing written down yet. Tell us!", font=ftext, fill=soft, anchor="lt")
        for i, chip, chip_w, lines in rows:
            cy = y + line_h / 2
            d.ellipse((x0, cy - 17 * u, x0 + 34 * u, cy + 17 * u), fill=(*mix(primary, accent, 0.45), 255))
            d.text((x0 + 17 * u, cy + 1 * u), str(i + 1), font=font(int(17 * u), "bold"), fill=white, anchor="mm")
            tx = x0 + 52 * u
            if chip:
                d.rounded_rectangle((tx, cy - 14 * u, tx + chip_w, cy + 14 * u), 14 * u, fill=(*mix(deep, accent, 0.55), 255))
                d.text((tx + chip_w / 2, cy + 1 * u), chip, font=fsmall, fill=white, anchor="mm")
                tx += chip_w + 10 * u
            for j, line in enumerate(lines):
                lx = tx if j == 0 else x0 + 52 * u
                d.text((lx, y + j * line_h + line_h / 2), line, font=ftext, fill=white, anchor="lm")
            y += max(1, len(lines)) * line_h + 16 * u
        if note_lines:
            y += 4 * u
            amber = (255, 196, 77)
            box_h = 30 * u + len(note_lines) * line_h + 10 * u
            d.rounded_rectangle((x0 - 8 * u, y, mg + w - pad + 8 * u, y + box_h), 16 * u, fill=(*mix(deep, amber, 0.18), 255))
            draw_label(d, x0 + 8 * u, y + 20 * u, "NEEDS HELP WITH", u, amber)
            for j, line in enumerate(note_lines):
                d.text((x0 + 8 * u, y + 34 * u + j * line_h + line_h / 2), line, font=ftext, fill=white, anchor="lm")
        arr = to_array(img)
        if arr.shape[0] > max_h:              # too tall above the wheel: a bit smaller
            f = max_h / arr.shape[0]
            arr = cv2.resize(arr, (max(2, int(arr.shape[1] * f)), max(2, int(max_h))), interpolation=cv2.INTER_AREA)
        if len(self._static) > 40:
            self._static = {k: v for k, v in self._static.items() if k == "pointer"}
        self._static[ck] = arr
        return arr

    def _card_space(self, cy, r):
        u = self.u
        top, bottom = 62 * u, cy - r - 34 * u           # between the corner tag and the pointer
        return top, bottom, max(120 * u, bottom - top)

    def _start_spin(self, now):
        super()._start_spin(now)
        if self._spin is not None:                      # the winner is known now: their card is ready long before the stop
            g = self._geometry()
            key, max_h = self._spin["key"], self._card_space(g["cy"], g["r"])[2]
            threading.Thread(target=lambda: self._card(key, max_h), daemon=True).start()

    def _draw_winner(self, frame, now, cx, cy, r, level):
        if not (self._won_at and self.winner and self._spin is None) or self.winner not in self.team:
            return
        u = self.u
        top, bottom, room = self._card_space(cy, r)
        card = self._card(self.winner, room)
        t = min(1.0, (now - self._won_at) / 0.55)
        scale = 0.7 + 0.3 * ease_out_back(t)
        if scale != 1.0:
            card = cv2.resize(card, (max(2, int(card.shape[1] * scale)), max(2, int(card.shape[0] * scale))),
                              interpolation=cv2.INTER_LINEAR)
        y = bottom - card.shape[0] + (1 - ease_out_cubic(t)) * 40 * u
        blend(frame, card, cx - card.shape[1] / 2, max(top - 20 * u, y), min(1.0, t * 2) * min(1.0, level * 1.4))
