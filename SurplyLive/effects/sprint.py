"""Road to success: the team's sprint as a road trip, for sprint reviews and check-ins.

The road follows the ideal line from "Sprint start" to a finish flag that carries the sprint goal,
with a checkpoint every week. The team (one avatar, never a person) drives along the real progress:
green when on or ahead of the plan, amber when behind. A dotted line shows where the current pace
leads, the weather in the corner says how it is going, and three large numbers tell the rest.
All scoring is at team level: no names of people are ever shown.

The data comes from the Sprints panel (sprints.py keeps it in sprints.json); this effect only draws.

Moments:
  reveal     the road draws itself, then the team drives to where it is now (each time it is shown)
  checkin    the stories closed since the last check-in appear as cards and fly to the team one by
             one; with each card the team moves on. Without stories it drives from the last
             check-in to today.
  next       the same, one story per press (for talking about each story)
  celebrate  confetti and the goal banner (also by itself when the goal is reached, or when the
             team moves from behind to ahead of the plan)
  gallery    the last closed sprints side by side as small roads, with team records
  stats      team statistics: this week against last week, stories closed, the best day, say/do
             ratio, scope change, cycle time, points per working day as bars (never per person)
  confidence the team votes 1 to 5 in the chat: how sure are we to reach the sprint goal? A gauge
             with the average and a bar per answer, and the rounds before (counts only, no names)
  value      the value cards for the sprint review: what customers get, in their words, with an
             optional picture; they fly in one after another (or one per "next")

Web addresses (Stream Deck): /sprint/toggle, /sprint/show, /sprint/hide, /sprint/checkin,
/sprint/next, /sprint/celebrate, /sprint/mode, /sprint/fullscreen, /sprint/gallery, /sprint/stats,
/sprint/confidence, /sprint/value, /sprint/vote?n=4,
/sprint/save
(also as /effect/sprint/<action>).
"""
import math
import threading
import traceback

import cv2
import numpy as np
from PIL import Image, ImageDraw

from effects._confetti import Confetti
from effects._glass import accent_of, draw_label, glass_frame
from effects.preshow import dfont
from sprints import to_date as sprints_date
from fx import (Effect, blend, ease_in_out_cubic, ease_out_back, ease_out_cubic, font, mix, rgb, to_array,
                wrap_text)

GREEN = (75, 211, 138)
AMBER = (245, 165, 90)
GOLD = (255, 200, 97)
SOFT = (199, 208, 219)
MUTED = (142, 155, 172)
ROAD = (34, 42, 54)
CORAL = (224, 122, 95)


def clip(text, f, room):
    """Text cut with … to fit `room` pixels in font `f`."""
    text = str(text or "")
    if f.getlength(text) <= room:
        return text
    while text and f.getlength(text + "…") > room:
        text = text[:-1]
    return text.rstrip() + "…"


def fmt(n):
    n = float(n or 0)
    return str(int(round(n))) if abs(n - round(n)) < 0.05 else f"{n:.1f}"


class Sprint(Effect):
    keep_on_reload = ("data", "full", "view", "_version")
    title = "Road to success"
    kind = "toggle"
    layer = 25               # like slides and the map: beside you, below the logo and timer

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.u = self.H / 720
        self.fade.seconds_in = self.cfg.get("fade_in", 0.6)
        self.fade.seconds_out = self.cfg.get("fade_out", 0.5)
        self.accent = accent_of(self.cfg)
        self.deep = self.colours.get("deep", (6, 30, 54))
        self.ahead_colour = rgb(self.cfg.get("ahead_colour", "#4BD38A"))
        self.behind_colour = rgb(self.cfg.get("behind_colour", "#F5A55A"))
        self.team = str(self.cfg.get("team_name", "Team"))[:16] or "Team"
        self.camera_shift = float(self.cfg.get("camera_shift", 0.7))
        self.full = bool(self.cfg.get("fullscreen", False))
        self.data = None
        self.view = "road"               # or "gallery" or "stats"
        self.moment = None               # {"kind": "checkin" | "steps", ...}
        self.reveal_t0 = -1e9
        self.view_t0 = -1e9
        self.celebrate_t0 = None
        self.celebrate_text = ""
        self.value_step = None           # None: the value cards come in by themselves; else one per "next"
        self._conf_shown = None
        self._conf_t = None
        self._version = 0
        self._built = None               # the prepared pictures for (version, full, view)
        self._busy = False
        self._lock = threading.Lock()
        self._texts = {}
        self._weather = {}
        self._avatars = {}
        self._cards = {}
        self._backdrop = None
        self._conf = [Confetti(n=80), Confetti(n=80)]

    # ---- controls ---------------------------------------------------------------------------------
    def set(self, on, now, options=None):
        options = options or {}
        if "full" in options:
            self.full = str(options["full"]).lower() in ("1", "true", "yes", "on")
        if on and not self.fade.on:
            self.reveal_t0 = now
            self.moment = None
            self.celebrate_t0 = None
            if options.get("view") in ("road", "gallery", "stats", "confidence", "value"):
                self.view = options["view"]
            else:
                self.view = "road"
            self.view_t0 = now
        self.fade.set(on, now)

    def handle(self, action, now, options):
        if action == "data":
            payload = options.get("payload")
            if isinstance(payload, dict):
                self.data = payload
                self._version += 1
            return
        if action in ("show", "reveal"):
            if not self.fade.on:
                self.set(True, now, options)
            else:
                self.reveal_t0, self.moment, self.view, self.view_t0 = now, None, "road", now
            return
        if action == "hide":
            self.set(False, now)
            return
        if action in ("fullscreen", "full"):
            self.full = not self.full if "on" not in options else str(options["on"]).lower() in ("1", "true", "yes")
            return
        if action in ("gallery", "stats", "confidence", "value"):
            self.value_step = {"shown": 0, "times": []} if action == "value" and str(options.get("step", "")) in ("1", "true", "yes") else None
            self._conf_shown = None
            if not self.fade.on:
                self.set(True, now, {"view": action})
            else:
                self.view = "road" if self.view == action else action
                self.view_t0 = now
                self.moment = None
                if self.view == "road":
                    self.reveal_t0 = now
            return
        if action == "next" and self.fade.on and self.view == "value":     # the value cards, one per press
            n = len((self.data or {}).get("values") or [])
            st = self.value_step
            if st is None:
                self.value_step = {"shown": min(1, n), "times": [now]}
            elif st["shown"] < n:
                st["shown"] += 1
                st["times"].append(now)
            return
        if not self._has_road():
            return
        if action == "checkin":
            self._show_road(now, reveal=False)
            ck = self.data["checkin"]
            # (starts once the road has drawn itself, when it was just switched on)
            self.moment = {"kind": "checkin", "t0": max(now, self.reveal_t0 + 1.7), "cards": list(ck.get("cards") or []),
                           "celebrate": bool(ck.get("celebrate")), "done_at": None}
            self.celebrate_t0 = None
        elif action == "next":
            self._show_road(now, reveal=False)
            m = self.moment
            if m is None or m["kind"] != "steps":
                cards = list(self.data["checkin"].get("cards") or [])
                self.moment = m = {"kind": "steps", "cards": cards, "step": 0, "t_step": now,
                                   "celebrate": bool(self.data["checkin"].get("celebrate"))}
                self.celebrate_t0 = None
                if not cards:                          # nothing to step through: drive in one go
                    m["step"] = 1
            if m["step"] >= len(m["cards"]):
                if m.get("finished"):
                    self.moment = None
                else:
                    m["finished"] = True
                    m["step"] = len(m["cards"])
                    if m["celebrate"]:
                        self._celebrate(now)
                return
            m["step"] += 1
            m["t_step"] = now
        elif action == "celebrate":
            self._show_road(now, reveal=False)
            self._celebrate(now, manual=True)

    def _show_road(self, now, reveal):
        if not self.fade.on:
            self.fade.set(True, now)
            self.reveal_t0 = now if reveal else now - 10
        if self.view != "road":
            self.view, self.view_t0 = "road", now
            self.reveal_t0 = now if reveal else now - 10

    def _celebrate(self, now, manual=False):
        d = self.data or {}
        to = (d.get("checkin") or {}).get("to") or {}
        reached = (d.get("now") or {}).get("remaining", 1) <= 0
        self.celebrate_text = "Goal reached!" if reached else ("Ahead of the plan!" if to.get("remaining", 1) <= to.get("ideal", 0)
                                                               else "Well done, team!")
        self.celebrate_t0 = now

    def _has_road(self):
        return bool(self.data) and not self.data.get("none") and len(self.data.get("days") or []) > 0

    def summary(self) -> dict:
        m = self.moment
        step = None
        if m and m["kind"] == "steps":
            step = {"at": min(m["step"], len(m["cards"])), "of": len(m["cards"]), "finished": bool(m.get("finished"))}
        vs = self.value_step
        n = len((self.data or {}).get("values") or [])
        return {"on": self.is_on(), "full": self.full, "view": self.view,
                "moment": m["kind"] if m else None, "step": step,
                "valueStep": {"at": vs["shown"], "of": n} if vs is not None else None}

    # ---- geometry ---------------------------------------------------------------------------------
    def _geometry(self):
        """(left, top, width, height) of the card."""
        u = self.u
        if self.full:
            w, h = int(self.W - 120 * u), int(self.H - 100 * u)
            return int((self.W - w) / 2), int((self.H - h) / 2), w, h
        w, h = int(700 * u), int(580 * u)
        return int(self.W - 44 * u - w), int((self.H - h) / 2), w, h

    def shift_px(self, now):
        """Beside you: how far the camera picture moves aside (done by the effects manager first,
        so the logo and other overlays stay where they are). Full screen: no shift."""
        if self.full:
            return 0
        level = self.fade.value(now)
        left = self._geometry()[0]
        return int(max(0.0, self.W / 2 - left / 2) * self.camera_shift * ease_out_cubic(level))

    def _layout(self, w, h):
        u = self.u
        k = 1.22 if self.full else 1.0
        pad = 34 * u * k
        lay = {"k": k, "pad": pad, "w": w, "h": h}
        lay["num_y"] = h - pad - 58 * u * k                 # centre of the big numbers
        lay["msg_y"] = lay["num_y"] - 66 * u * k              # the forecast message
        lay["x0"], lay["x1"] = pad + 24 * u, w - pad - 46 * u * k
        lay["y0"], lay["y1"] = pad + 100 * u * k, lay["msg_y"] - 42 * u * k
        lay["weather"] = (w - pad - 88 * u * k, pad - 8 * u, 96 * u * k)
        return lay

    # ---- the data on the road ---------------------------------------------------------------------
    def _scale(self, lay, data=None):
        d = data or self.data
        n = len(d["days"])
        mode = d.get("mode", "burndown")
        tops = [float(d.get("committed") or 0)] + [float(a[3]) for a in d.get("actual") or []] + \
            [float((d.get("now") or {}).get("scope") or 0)]
        vmax = max(1.0, max(tops)) * 1.08
        x0, x1, y0, y1 = lay["x0"], lay["x1"], lay["y0"], lay["y1"]

        def X(i):
            return x0 + (x1 - x0) * (float(i) / (n - 1) if n > 1 else 1.0)

        def Y(v):
            return y1 - (y1 - y0) * max(0.0, min(vmax, float(v))) / vmax
        return X, Y, mode, n

    def _value(self, done, remaining):
        return remaining if (self.data.get("mode", "burndown") == "burndown") else done

    def _actual_points(self):
        """[(i, done, remaining)] up to today, ending at the current numbers."""
        d = self.data
        pts = [(a[0], a[1], a[2]) for a in d.get("actual") or []]
        now = d.get("now") or {}
        if d.get("started", True):
            ti = d.get("today_i", 0)
            pts = [p for p in pts if p[0] < ti] + [(ti, now.get("done", 0), now.get("remaining", 0))]
        if not pts:
            pts = [(0, 0.0, float(d.get("committed") or 0))]
        return pts

    def _ahead(self, i, done, remaining):
        d = self.data
        ideal = d["ideal"]
        j = max(0, min(len(ideal) - 1, int(round(i))))
        return remaining <= ideal[j] + 1e-6

    # ---- building the pictures (in the background) ----------------------------------------------------
    def _want(self):
        return (self._version, self.full, self.view)

    def _build_async(self):
        if self._busy:
            return
        key = self._want()
        data = self.data
        self._busy = True

        def job():
            try:
                built = self._build(key, data)
                with self._lock:
                    self._built = built
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            finally:
                self._busy = False
        threading.Thread(target=job, daemon=True).start()

    def _build(self, key, data):
        left, top, w, h = self._geometry()
        u = self.u
        lay = self._layout(w, h)
        frame_img, m = glass_frame(w, h, u, self.deep, self.accent, body_alpha=232 if self.full else 220, wave=False)
        out = {"key": key, "m": m, "lay": lay, "geo": (left, top, w, h)}
        if key[2] == "gallery":
            base, tiles = self._build_gallery(frame_img, m, lay, data)
            out.update(base=to_array(base), tiles=tiles)
            return out
        if key[2] in ("stats", "confidence", "value"):
            out.update(getattr(self, "_build_" + key[2])(frame_img, m, lay, data))
            return out
        d = ImageDraw.Draw(frame_img)
        k, pad = lay["k"], lay["pad"]
        draw_label(d, m + pad, m + pad + 6 * u, "Road to success", u * k, self.accent, size=12)
        if data and not data.get("none"):
            name = data.get("name") or "Sprint"
            f = dfont(int(28 * u * k), 700)
            while f.getlength(name) > w - 2 * pad - 120 * u * k and len(name) > 4:
                name = name[:-2].rstrip() + "…" if not name.endswith("…") else name[:-3].rstrip() + "…"
            d.text((m + pad, m + pad + 30 * u * k), name, font=f, fill=(255, 255, 255, 255), anchor="lt")
            cols = [("Done", 0.0), ("Remaining", 1 / 3), ("Days left", 2 / 3)]
            fl = font(int(11.5 * u * k), "bold")
            for label, fx in cols:
                x = m + pad + (w - 2 * pad) * fx
                tx = x
                for ch in label.upper():
                    d.text((tx, m + lay["num_y"] + 30 * u * k), ch, font=fl, fill=(*MUTED, 255), anchor="lm")
                    tx += fl.getlength(ch) + 1.8 * u
            out["base"] = to_array(frame_img)
            if data.get("days"):
                road = self._build_road(frame_img.size, m, lay, data)
                out["road"] = to_array(road)
                out["full_img"] = to_array(Image.alpha_composite(frame_img, road))
                out["road_end"] = m + lay["x1"] + 40 * u * k
        else:
            f = font(int(18 * u * k), "medium")
            for i, line in enumerate(wrap_text("No active sprint yet. Make one in the Sprints panel of SurplyLive.", f, int(w - 2 * pad))):
                d.text((m + pad, m + pad + 60 * u + i * 28 * u * k), line, font=f, fill=(*SOFT, 255), anchor="lt")
            out["base"] = to_array(frame_img)
        return out

    def _build_road(self, size, m, lay, data):
        """The road along the ideal line, the weekly checkpoints, the start and the finish flag."""
        u, k = self.u, lay["k"]
        s = 2                                                   # drawn twice as big: smooth edges
        X, Y, mode, n = self._scale(lay, data)
        committed = float(data.get("committed") or 0)

        def P(i, v):
            return ((m + X(i)) * s, (m + Y(v)) * s)
        img = Image.new("RGBA", (size[0] * s, size[1] * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        ideal = data["ideal"] if mode == "burndown" else [committed - v for v in data["ideal"]]
        pts = [P(i, v) for i, v in enumerate(ideal)] if n > 1 else [P(0, committed), P(0, 0)]
        rw = 30 * u * k * s
        # the zero line
        d.line([((m + lay["x0"] - 10 * u) * s, (m + lay["y1"]) * s), ((m + lay["x1"] + 10 * u) * s, (m + lay["y1"]) * s)],
               fill=(255, 255, 255, 34), width=max(1, int(1.5 * u * s)))
        # scope line in burn-up (honest: shows when the work grew)
        if mode == "burnup":
            steps = [(a[0], a[3]) for a in data.get("actual") or []] or [(0, committed)]
            xy, level = [], None
            for i, sc in steps:                                 # a step up (or down) where the scope changed
                if level is not None:
                    xy.append(P(i, level))
                xy.append(P(i, sc))
                level = sc
            xy.append(P(n - 1 if n > 1 else 0, level))
            self._dashed(d, xy, (*SOFT, 120), max(1, int(2 * u * s)), 9 * u * s, 7 * u * s)
            lx, ly = xy[-1]
            d.text((lx, ly - 6 * u * s), "scope", font=font(int(11 * u * k * s), "semibold"), fill=(*SOFT, 170), anchor="rb")
        # the road: a soft glow, the asphalt, the edges and the dashed middle line
        for width, colour in ((rw + 14 * u * s, (*self.accent, 40)), (rw, (*ROAD, 240))):
            d.line(pts, fill=colour, width=int(width), joint="curve")
            for ex_, ey_ in (pts[0], pts[-1]):                  # round ends
                d.ellipse((ex_ - width / 2, ey_ - width / 2, ex_ + width / 2, ey_ + width / 2), fill=colour)
        for side in (-1, 1):
            off = self._offset(pts, side * (rw / 2 - 2.5 * u * s))
            d.line(off, fill=(255, 255, 255, 70), width=max(1, int(1.6 * u * s)))
        self._dashed(d, pts, (255, 255, 255, 190), max(1, int(2.4 * u * s)), 12 * u * s, 10 * u * s)
        # weekly checkpoints
        fl = font(int(11 * u * k * s), "bold")
        for wk, i in enumerate(range(5, n - 1, 5), start=2):
            x, y = P(i, ideal[i])
            r = 6 * u * k * s
            d.ellipse((x - r, y - r, x + r, y + r), fill=(*GOLD, 255), outline=(*ROAD, 255), width=max(1, int(2 * u * s)))
            ly = y + rw / 2 + 16 * u * s if mode == "burndown" else y - rw / 2 - 16 * u * s
            self._tag(d, x, ly, f"WEEK {wk}", fl, u * s, (255, 255, 255, 230), (*ROAD, 220))
        # start
        x, y = P(0, ideal[0])
        r = 7 * u * k * s
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, 255))
        ly = y - rw / 2 - 20 * u * s if mode == "burndown" else y + 16 * u * s
        tw = sum(fl.getlength(ch) + 1.6 * u * s for ch in "SPRINT START")
        self._tag(d, x - 12 * u * s + tw / 2, ly, "SPRINT START", fl, u * s, (*self.accent, 255), (*ROAD, 220))
        # the finish: a chequered flag, and a pennant with the sprint goal
        ex, ey = P(n - 1 if n > 1 else 0, ideal[-1])
        goal = (data.get("goal") or "Sprint goal").strip()
        fg = font(int(15 * u * k * s), "bold")
        fs = font(int(10.5 * u * k * s), "bold")
        pw = 190 * u * k * s
        lines = wrap_text(goal, fg, int(pw - 26 * u * s))[:2]
        ph = (34 + 20 * len(lines)) * u * k * s
        px1 = ex + 20 * u * s
        px0 = px1 - pw
        if mode == "burndown":
            wx, wy, ws = lay["weather"]
            py0 = (m + max(lay["y0"] + 4 * u, wy + ws + 8 * u)) * s
            pole = (ex, ey, ex, py0 + ph)
        else:
            py0 = (m + lay["y1"]) * s - ph - 6 * u * s
            pole = (ex, ey, ex, py0)
        d.line(pole, fill=(255, 255, 255, 200), width=max(1, int(2.4 * u * s)))
        d.rounded_rectangle((px0, py0, px1, py0 + ph), int(12 * u * s), fill=(*GOLD, 245))
        tx = px0 + 14 * u * s
        for ch in "FINISH":
            d.text((tx, py0 + 15 * u * k * s), ch, font=fs, fill=(70, 46, 8, 255), anchor="lm")
            tx += fs.getlength(ch) + 2 * u * s
        for j, line in enumerate(lines):
            d.text((px0 + 14 * u * s, py0 + (30 + 20 * j) * u * k * s), line, font=fg, fill=(26, 18, 6, 255), anchor="lt")
        # the chequered flag itself, on the finish point
        fw, fh = 30 * u * k * s, 20 * u * k * s
        top = ey - 40 * u * k * s
        d.line((ex, ey, ex, top), fill=(255, 255, 255, 255), width=max(1, int(2.6 * u * s)))
        cells = 5
        for cx in range(cells):
            for cy in range(3):
                colour = (255, 255, 255, 255) if (cx + cy) % 2 == 0 else (20, 24, 30, 255)
                d.rectangle((ex + cx * fw / cells, top + cy * fh / 3, ex + (cx + 1) * fw / cells, top + (cy + 1) * fh / 3), fill=colour)
        return img.resize(size, Image.LANCZOS)

    @staticmethod
    def _tag(d, x, y, text, fnt, u, fg, bg):
        tw = sum(fnt.getlength(ch) + 1.6 * u for ch in text)
        h = fnt.size * 1.9
        d.rounded_rectangle((x - tw / 2 - 9 * u, y - h / 2, x + tw / 2 + 9 * u, y + h / 2), int(h / 2), fill=bg)
        tx = x - tw / 2
        for ch in text:
            d.text((tx, y), ch, font=fnt, fill=fg, anchor="lm")
            tx += fnt.getlength(ch) + 1.6 * u

    @staticmethod
    def _offset(pts, dist):
        out = []
        for j, (x, y) in enumerate(pts):
            a = pts[max(0, j - 1)]
            b = pts[min(len(pts) - 1, j + 1)]
            dx, dy = b[0] - a[0], b[1] - a[1]
            ln = math.hypot(dx, dy) or 1
            out.append((x - dy / ln * dist, y + dx / ln * dist))
        return out

    @staticmethod
    def _dashed(d, pts, fill, width, dash, gap):
        on, left = True, dash
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            seg = math.hypot(bx - ax, by - ay)
            pos = 0.0
            while pos < seg - 1e-6:
                step = min(left, seg - pos)
                if on:
                    t0, t1 = pos / seg, (pos + step) / seg
                    d.line(((ax + (bx - ax) * t0, ay + (by - ay) * t0), (ax + (bx - ax) * t1, ay + (by - ay) * t1)),
                           fill=fill, width=width)
                pos += step
                left -= step
                if left <= 1e-6:
                    on = not on
                    left = dash if on else gap

    def _build_gallery(self, frame_img, m, lay, data):
        u, k, pad, w, h = self.u, lay["k"], lay["pad"], lay["w"], lay["h"]
        d = ImageDraw.Draw(frame_img)
        draw_label(d, m + pad, m + pad + 6 * u, "Team records", u * k, self.accent, size=12)
        d.text((m + pad, m + pad + 30 * u * k), "Our road so far", font=dfont(int(28 * u * k), 700),
               fill=(255, 255, 255, 255), anchor="lt")
        tiles_data = (data or {}).get("gallery") or []
        tiles = []
        if not tiles_data:
            f = font(int(17 * u * k), "medium")
            for i, line in enumerate(wrap_text("No closed sprints yet. When you close a sprint in the Sprints panel, "
                                               "it joins the gallery here.", f, int(w - 2 * pad))):
                d.text((m + pad, m + pad + 100 * u * k + i * 26 * u * k), line, font=f, fill=(*SOFT, 255), anchor="lt")
            return frame_img, tiles
        n = len(tiles_data)
        gap = 16 * u * k
        tw = (w - 2 * pad - gap * (n - 1)) / n
        ty = pad + 92 * u * k
        th = h - ty - pad
        for j, t in enumerate(tiles_data):
            tiles.append((m + pad + j * (tw + gap), m + ty, to_array(self._tile(t, int(tw), int(th), k))))
        return frame_img, tiles

    def _tile(self, t, w, h, k):
        u, s = self.u, 2
        img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), int(16 * u * s), fill=(255, 255, 255, 14),
                            outline=(255, 255, 255, 40), width=max(1, int(1.4 * u * s)))
        p = 16 * u * k * s
        fn = font(int(17 * u * k * s), "bold")
        name = t["name"]
        while fn.getlength(name) > w * s - 2 * p and len(name) > 4:
            name = name[:-2] + "…" if not name.endswith("…") else name[:-3] + "…"
        d.text((p, p), name, font=fn, fill=(255, 255, 255, 255), anchor="lt")
        fg = font(int(12 * u * k * s), "medium")
        for i, line in enumerate(wrap_text(t.get("goal") or "", fg, int(w * s - 2 * p))[:2]):
            d.text((p, p + 26 * u * k * s + i * 16 * u * k * s), line, font=fg, fill=(*SOFT, 230), anchor="lt")
        # the small road
        rx0, rx1 = p + 6 * u * s, w * s - p - 6 * u * s
        nb = len(t.get("badges") or [])
        ry0, ry1 = p + 70 * u * k * s, h * s - p - (78 + 28 * max(1, nb)) * u * k * s
        road = t.get("road") or {}
        rn = max(2, int(road.get("n") or 2))
        com = max(1.0, float(road.get("committed") or 1), *[float(v) for _i, v in road.get("actual") or []])
        X = lambda i: rx0 + (rx1 - rx0) * i / (rn - 1)            # noqa: E731
        Y = lambda v: ry1 - (ry1 - ry0) * max(0.0, float(v)) / com   # noqa: E731
        d.line([(X(0), Y(road.get("committed") or com)), (X(rn - 1), Y(0))], fill=(*ROAD, 255), width=int(12 * u * s))
        d.line([(X(0), Y(road.get("committed") or com)), (X(rn - 1), Y(0))], fill=(255, 255, 255, 90), width=max(1, int(1.5 * u * s)))
        reached = t.get("remaining", 1) <= 0
        colour = self.ahead_colour if reached else self.behind_colour
        pts = [(X(i), Y(v)) for i, v in road.get("actual") or []]
        if len(pts) > 1:
            d.line(pts, fill=(*colour, 255), width=max(2, int(3.2 * u * s)), joint="curve")
        if pts:
            x, y = pts[-1]
            r = 6 * u * s
            d.ellipse((x - r, y - r, x + r, y + r), fill=(*colour, 255), outline=(255, 255, 255, 255), width=max(1, int(1.5 * u * s)))
        # numbers
        fb = dfont(int(30 * u * k * s), 700)
        y = ry1 + 18 * u * k * s
        d.text((p, y), f"{fmt(t['done'])}", font=fb, fill=(255, 255, 255, 255), anchor="lt")
        d.text((p + fb.getlength(fmt(t["done"])) + 6 * u * s, y + 12 * u * k * s), f"/ {fmt(t['committed'])} pts",
               font=font(int(13 * u * k * s), "semibold"), fill=(*SOFT, 255), anchor="lt")
        if reached and t.get("early"):
            line = f"Finished {t['early']} day{'s' if t['early'] != 1 else ''} early"
        elif reached:
            line = "Finished on time"
        else:
            line = f"{fmt(t.get('remaining'))} points to go"
        d.text((p, y + 42 * u * k * s), line, font=font(int(12.5 * u * k * s), "medium"), fill=(*colour, 255), anchor="lt")
        # team records
        fbd = font(int(11 * u * k * s), "bold")
        by = h * s - p - 22 * u * k * s
        for badge in reversed(t.get("badges") or []):
            bw = fbd.getlength(badge.upper()) + 30 * u * s + len(badge) * 1.2 * u * s
            d.rounded_rectangle((p, by - 11 * u * k * s, p + bw, by + 11 * u * k * s), int(11 * u * k * s), fill=(*GOLD, 255))
            d.ellipse((p + 8 * u * s, by - 3.5 * u * s, p + 15 * u * s, by + 3.5 * u * s), fill=(70, 46, 8, 255))
            tx = p + 21 * u * s
            for ch in badge.upper():
                d.text((tx, by), ch, font=fbd, fill=(40, 26, 4, 255), anchor="lm")
                tx += fbd.getlength(ch) + 1.2 * u * s
            by -= 28 * u * k * s
        return img.resize((w, h), Image.LANCZOS)

    # ---- the header of the extra pages: label, title, and the goal with why it matters ----------------
    def _header(self, d, m, lay, label, title, data):
        u, k, pad, w = self.u, lay["k"], lay["pad"], lay["w"]
        draw_label(d, m + pad, m + pad + 6 * u, label, u * k, self.accent, size=12)
        f = dfont(int(28 * u * k), 700)
        d.text((m + pad, m + pad + 30 * u * k), clip(title, f, w - 2 * pad), font=f, fill=(255, 255, 255, 255), anchor="lt")
        goal, why = (data or {}).get("goal") or "", (data or {}).get("why") or ""
        if not goal and not why:
            return pad + 80 * u * k
        fg = font(int(13.5 * u * k), "bold")
        fw = font(int(13.5 * u * k), "medium")
        x, y = m + pad, m + pad + 80 * u * k
        room = w - 2 * pad
        if goal:
            g = clip("Goal: " + goal, fg, room * (0.55 if why else 1.0))
            d.text((x, y), g, font=fg, fill=(*self.accent, 255), anchor="lm")
            x += fg.getlength(g) + 14 * u
            room -= fg.getlength(g) + 14 * u
        if why:
            d.text((x, y), clip(why, fw, room), font=fw, fill=(*SOFT, 255), anchor="lm")
        return pad + 102 * u * k

    # ---- team statistics ------------------------------------------------------------------------------
    def _build_stats(self, frame_img, m, lay, data):
        """Six number tiles, the points per working day as bars (separate pictures, so they can grow
        in) and the facts along the bottom. Team level only."""
        u, k, pad, w, h = self.u, lay["k"], lay["pad"], lay["w"], lay["h"]
        d = ImageDraw.Draw(frame_img)
        st = (data or {}).get("stats")
        title = f"How we are doing in {data['name']}" if st and data.get("name") else "Team stats"
        top = self._header(d, m, lay, "Team stats", title, data if st else None)
        if not st:
            fm = font(int(17 * u * k), "medium")
            for i, line in enumerate(wrap_text("No active sprint yet. Make one in the Sprints panel of SurplyLive.", fm, int(w - 2 * pad))):
                d.text((m + pad, m + pad + 100 * u * k + i * 26 * u * k), line, font=fm, fill=(*SOFT, 255), anchor="lt")
            return {"base": to_array(frame_img), "tiles": [], "bars": []}
        # the six tiles: one row in full screen, two rows beside you
        week, before = st.get("week", 0), st.get("weekBefore")
        if before is None:
            wsub, wcol = "first week of the sprint", SOFT
        elif week != before:
            up = week > before
            wsub, wcol = f"{'▲' if up else '▼'} {fmt(abs(week - before))} vs the week before", self.ahead_colour if up else self.behind_colour
        else:
            wsub, wcol = "same as the week before", SOFT
        ws, best = st.get("weekStories"), st.get("best")
        if best:
            bd = sprints_date(best["date"])
            bsub = bd.strftime("%a ") + str(bd.day) + bd.strftime(" %b")
        sd = st.get("sayDo") or {}
        sd_val = sd.get("avg") if sd.get("avg") is not None else sd.get("heading")
        health = {"healthy": ("healthy", self.ahead_colour), "over": ("overcommitting", self.behind_colour),
                  "under": ("undercommitting", self.accent)}.get(sd.get("health"), ("", SOFT))
        if sd.get("avg") is not None and sd.get("heading") is not None:
            sd_sub = f"{health[0]} · last 3 sprints · now {sd['heading']}%"
        elif sd.get("heading") is not None:
            sd_sub = f"{health[0]}: where this sprint is heading"
        else:
            sd_sub = "needs committed points"
        sc = st.get("scopeChange") or {}
        ch = float(sc.get("change") or 0)
        if abs(ch) < 0.05:
            sc_val, sc_unit, sc_sub, sc_col = "0", "pts", "no change since the start", (255, 255, 255)
        else:
            sc_val, sc_unit = ("+" if ch > 0 else "−") + fmt(abs(ch)), "pts " + ("added" if ch > 0 else "taken out")
            sc_sub = f"{fmt(sc.get('committed'))} → {fmt(sc.get('scope'))} since the start"
            sc_col = self.behind_colour if ch > 0 and abs(sc.get("pct") or 0) > 10 else (255, 255, 255)
        cy = st.get("cycle") or {}
        if cy.get("avg") is not None:
            cy_val, cy_unit = fmt(cy["avg"]), "days"
            cy_sub = f"created to done; earlier {fmt(cy['earlier'])}" if cy.get("earlier") is not None else "from created to done"
        else:
            cy_val, cy_unit, cy_sub = "–", "", "needs Created dates in the import"
        specs = [("Last 7 days", fmt(week), "pts", wsub, wcol),
                 ("Stories closed", str(ws) if ws is not None else fmt(st.get("done")), "in 7 days" if ws is not None else "pts done",
                  f"{st.get('storiesDone') or 0} in this sprint" if ws is not None else "no stories imported", SOFT),
                 ("Best day", fmt(best["points"]) if best else "–", "pts" if best else "", bsub if best else "no points yet",
                  GOLD if best else SOFT),
                 ("Say / do", f"{sd_val}%" if sd_val is not None else "–", "", sd_sub, health[1] if sd_val is not None else SOFT),
                 ("Scope change", sc_val, sc_unit, sc_sub, SOFT, sc_col),
                 ("Cycle time", cy_val, cy_unit, cy_sub, SOFT)]
        cols = 6 if self.full else 3
        gap = 12 * u * k
        th = (106 if self.full else 96) * u * k
        tw = (w - 2 * pad - gap * (cols - 1)) / cols
        tiles = []
        for j, spec in enumerate(specs):
            r, c = divmod(j, cols)
            tiles.append((m + pad + c * (tw + gap), m + top + r * (th + gap), to_array(self._stat_tile(spec, int(tw), int(th), k))))
        rows = math.ceil(len(specs) / cols)
        # the chart: points per working day
        cy0 = top + rows * (th + gap) + 14 * u * k
        draw_label(d, m + pad, m + cy0, "Points per working day", u * k, self.accent, size=11)
        base_y = h - pad - 74 * u * k                          # the bars stand on this line
        top_y = cy0 + 30 * u * k
        per = st.get("perDay") or []
        days = st.get("days") or []
        n = max(1, len(per))
        vmax = max([1.0] + [v for v in per if v is not None])
        slot = (w - 2 * pad) / n
        bw = max(4 * u, min(46 * u * k, slot * 0.62))
        d.line((m + pad, m + base_y, m + w - pad, m + base_y), fill=(*mix(self.deep, (255, 255, 255), 0.3), 255), width=max(1, int(1.2 * u)))
        avg = float(st.get("avgPerDay") or 0)
        fl = font(int(10.5 * u * k), "bold")
        if avg > 0:                                            # the team's average as a dashed line
            ay = base_y - (base_y - top_y) * min(1.0, avg / vmax)
            x = pad
            while x < w - pad:
                d.line((m + x, m + ay, m + min(w - pad, x + 7 * u), m + ay), fill=(*mix(self.deep, (255, 255, 255), 0.5), 255), width=max(1, int(1.4 * u)))
                x += 13 * u
            d.text((m + w - pad, m + ay - 4 * u), f"AVG {fmt(avg)}", font=fl, fill=(*SOFT, 230), anchor="rb")
        fd = font(int(11 * u * k), "semibold")
        today_i = st.get("todayIndex", -1)
        bars = []
        best_date = best["date"] if best else None
        for i, v in enumerate(per):
            cx = pad + slot * (i + 0.5)
            day = sprints_date(days[i]) if i < len(days) else None
            label = (day.strftime("%a")[:1] if n > 12 else day.strftime("%a ") + str(day.day)) if day else ""
            col = (*SOFT, 255) if v is not None else (*MUTED, 150)
            if i == today_i and v is not None:
                col = (255, 255, 255, 255)
            d.text((m + cx, m + base_y + 8 * u * k), label, font=fd, fill=col, anchor="mt")
            if i == today_i and v is not None:
                d.text((m + cx, m + base_y + 23 * u * k), "TODAY", font=fl, fill=(*self.accent, 255), anchor="mt")
            if v is None:                                      # still to come: a faint outline
                d.rounded_rectangle((m + cx - bw / 2, m + base_y - 10 * u, m + cx + bw / 2, m + base_y), int(6 * u),
                                    outline=(*mix(self.deep, (255, 255, 255), 0.25), 255), width=max(1, int(1.2 * u)))
                continue
            bh = (base_y - top_y) * v / vmax
            colour = GOLD if days[i] == best_date else (self.accent if i != today_i else self.ahead_colour)
            sprite = self._bar(int(bw), max(1, int(bh)), colour) if bh >= 1 else None
            bars.append({"x": m + cx - bw / 2, "base": m + base_y, "h": bh, "sprite": sprite,
                         "val": self._text(fmt(v), 15 * u * k, (255, 255, 255), "bold"), "cx": m + cx})
        # the facts along the bottom
        facts = [f"{st.get('pct', 0)}% done: {fmt(st.get('done'))} of {fmt(st.get('scope'))} pts", f"{fmt(avg)} pts per day"]
        if st.get("streak", 0) >= 2:
            facts.append(f"{st['streak']} days in a row with progress")
        conf = st.get("confidence")
        if conf and conf.get("n"):
            facts.append(f"goal confidence {conf['avg']:.1f} / 5")
        big = st.get("biggest")
        if big:
            facts.append(f"biggest story: {big['title']} ({fmt(big['points'])} pts)")
        fy = h - pad - 14 * u * k
        fp = font(int(12.5 * u * k), "semibold")
        x = pad
        for fact in facts:
            room = w - pad - x - 26 * u * k
            if fp.getlength(fact) > room:                       # only the biggest story may be cut short
                if not fact.startswith("biggest") or room < 160 * u:
                    continue
                fact = clip(fact, fp, room)
            pw = fp.getlength(fact) + 26 * u * k
            d.rounded_rectangle((m + x, m + fy - 14 * u * k, m + x + pw, m + fy + 14 * u * k), int(14 * u * k),
                                fill=(*self.deep, 235), outline=(255, 255, 255, 60), width=max(1, int(1.2 * u)))
            d.text((m + x + pw / 2, m + fy), fact, font=fp, fill=(238, 242, 247, 255), anchor="mm")
            x += pw + 10 * u * k
        return {"base": to_array(frame_img), "tiles": tiles, "bars": bars}

    def _stat_tile(self, spec, w, h, k):
        label, value, unit, sub, sub_col = spec[:5]
        value_col = spec[5] if len(spec) > 5 else (255, 255, 255)
        unit_col = spec[6] if len(spec) > 6 else SOFT
        u, s = self.u, 2
        img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), int(14 * u * s), fill=(255, 255, 255, 16),
                            outline=(255, 255, 255, 44), width=max(1, int(1.4 * u * s)))
        p = 13 * u * k * s
        fl = font(int(10.5 * u * k * s), "bold")
        tx = p
        for ch in label.upper():
            d.text((tx, p + 5 * u * s), ch, font=fl, fill=(*MUTED, 255), anchor="lm")
            tx += fl.getlength(ch) + 1.6 * u * s
        fv = dfont(int(34 * u * k * s), 700)
        vy = p + 15 * u * k * s
        d.text((p, vy), value, font=fv, fill=(*value_col, 255), anchor="lt")
        if unit:
            fu = font(int(13 * u * k * s), "semibold")
            ux = p + fv.getlength(value) + 6 * u * s
            d.text((ux, vy + 19 * u * k * s), clip(unit, fu, w * s - ux - p), font=fu, fill=(*unit_col, 255), anchor="lt")
        fs = font(int(11.5 * u * k * s), "semibold")
        lh = 15 * u * k * s
        lines = wrap_text(sub, fs, int(w * s - 2 * p))
        if len(lines) > 2:
            lines = lines[:1] + [clip(" ".join(lines[1:]), fs, w * s - 2 * p)]
        y = h * s - p + 2 * u * s - lh * (len(lines) - 1)
        for line in lines:
            d.text((p, y), line, font=fs, fill=(*sub_col, 255), anchor="ls")
            y += lh
        return img.resize((w, h), Image.LANCZOS)

    # ---- goal confidence: the team votes 1 to 5 ---------------------------------------------------------
    CONF_LABELS = ("Not at all", "Doubtful", "Maybe", "Likely", "Very sure")

    def _conf_colour(self, avg):
        return CORAL if avg < 2.5 else GOLD if avg < 3.5 else self.ahead_colour

    def _build_confidence(self, frame_img, m, lay, data):
        u, k, pad, w, h = self.u, lay["k"], lay["pad"], lay["w"], lay["h"]
        d = ImageDraw.Draw(frame_img)
        top = self._header(d, m, lay, "Goal confidence", "How sure are we to reach the goal?", data)
        conf = (data or {}).get("confidence") or {}
        # left: the gauge (drawn each frame); right: one bar per answer
        left_w = (w - 2 * pad) * 0.42
        avail = h - top - pad - 64 * u * k                     # above the prompt along the bottom
        g = {"cx": m + pad + left_w / 2, "r": min(left_w / 2 - 14 * u, (avail - 60 * u * k) * 0.9)}
        g["cy"] = m + top + (avail - g["r"] - 54 * u * k) / 2 + g["r"]
        fl = font(int(11 * u * k), "bold")
        d.text((g["cx"] - g["r"], g["cy"] + 16 * u), "1", font=fl, fill=(*MUTED, 255), anchor="mt")
        d.text((g["cx"] + g["r"], g["cy"] + 16 * u), "5", font=fl, fill=(*MUTED, 255), anchor="mt")
        rx0 = pad + left_w + 26 * u * k
        rows, rh = [], min(56 * u * k, avail / 5)
        fn = font(int(15 * u * k), "bold")
        ft = font(int(14.5 * u * k), "semibold")
        track_x0 = rx0 + 132 * u * k
        track_x1 = w - pad - 34 * u * k
        for i in range(5):                                     # 5 at the top
            val = 5 - i
            y = top + (avail - 5 * rh) / 2 + i * rh + rh / 2
            col = self._conf_colour(val)
            r = 14 * u * k
            d.ellipse((m + rx0, m + y - r, m + rx0 + 2 * r, m + y + r), fill=(*col, 255))
            d.text((m + rx0 + r, m + y), str(val), font=fn, fill=(20, 24, 30, 255), anchor="mm")
            d.text((m + rx0 + 2 * r + 10 * u, m + y), self.CONF_LABELS[val - 1], font=ft, fill=(*SOFT, 255), anchor="lm")
            d.rounded_rectangle((m + track_x0, m + y - 9 * u * k, m + track_x1, m + y + 9 * u * k), int(9 * u * k),
                                fill=(*mix(self.deep, (255, 255, 255), 0.1), 255))
            rows.append({"val": val, "y": m + y, "x0": m + track_x0, "x1": m + track_x1, "hh": 9 * u * k, "col": col})
        # bottom: how to vote, and the rounds before
        fy = h - pad - 18 * u * k
        fp = font(int(13.5 * u * k), "bold")
        prompt = "Type 1 to 5 in the chat"
        pw = fp.getlength(prompt) + 30 * u * k
        d.rounded_rectangle((m + pad, m + fy - 16 * u * k, m + pad + pw, m + fy + 16 * u * k), int(16 * u * k), fill=(*self.accent, 255))
        d.text((m + pad + pw / 2, m + fy), prompt, font=fp, fill=(10, 22, 34, 255), anchor="mm")
        today = conf.get("today")
        earlier = [r for r in conf.get("rounds") or [] if r.get("date") != today and r.get("n")][-5:]
        if earlier:
            x = pad + pw + 22 * u * k
            fe = font(int(12 * u * k), "semibold")
            d.text((m + x, m + fy), "Before:", font=fe, fill=(*MUTED, 255), anchor="lm")
            x += fe.getlength("Before:") + 10 * u
            for r in earlier:
                dd = sprints_date(r["date"])
                lab = f"{dd.strftime('%a')} {dd.day}"
                val = f"{r['avg']:.1f}"
                need = fe.getlength(lab) + fe.getlength(val) + 30 * u * k
                if x + need > w - pad:
                    break
                col = self._conf_colour(r["avg"])
                d.ellipse((m + x, m + fy - 4 * u, m + x + 8 * u, m + fy + 4 * u), fill=(*col, 255))
                d.text((m + x + 13 * u, m + fy), lab, font=fe, fill=(*SOFT, 255), anchor="lm")
                d.text((m + x + 17 * u + fe.getlength(lab), m + fy), val, font=fe, fill=(255, 255, 255, 255), anchor="lm")
                x += need
        return {"base": to_array(frame_img), "gauge": g, "rows": rows}

    def _conf_today(self):
        conf = (self.data or {}).get("confidence") or {}
        today = conf.get("today")
        return next((r for r in conf.get("rounds") or [] if r.get("date") == today), None)

    def _render_confidence(self, frame, b, ox, oy, op, now):
        u = self.u
        k = b["lay"]["k"]
        blend(frame, b["base"], ox, oy, op)
        r = self._conf_today() or {"counts": [0] * 5, "n": 0, "avg": 0.0}
        dt = max(0.0, min(0.2, now - (self._conf_t or now)))
        self._conf_t = now
        want = [float(c) for c in r["counts"]] + [float(r.get("avg") or 0)]
        if self._conf_shown is None:
            self._conf_shown = [0.0] * 6
        a = 1 - math.exp(-dt * 6)
        self._conf_shown = [s + (t - s) * a for s, t in zip(self._conf_shown, want)]
        grow = ease_out_cubic((now - self.view_t0 - 0.3) / 0.8)
        counts, avg = self._conf_shown[:5], self._conf_shown[5]
        g = b["gauge"]
        cx, cy, rr = int(ox + g["cx"]), int(oy + g["cy"]), int(g["r"])
        thick = max(4, int(18 * u * k))
        cv2.ellipse(frame, (cx, cy), (rr, rr), 0, 180, 360, mix(self.deep, (255, 255, 255), 0.16), thick, cv2.LINE_AA)
        if r["n"] and avg >= 1:
            frac = (avg - 1) / 4 * grow
            col = self._conf_colour(avg)
            cv2.ellipse(frame, (cx, cy), (rr, rr), 0, 180, 180 + 180 * frac, col, thick, cv2.LINE_AA)
            ang = math.pi * (1 - frac)
            px, py = cx + rr * math.cos(ang), cy - rr * math.sin(ang)
            cv2.circle(frame, (int(px), int(py)), int(thick * 0.75), (255, 255, 255), -1, cv2.LINE_AA)
            cv2.circle(frame, (int(px), int(py)), int(thick * 0.5), col, -1, cv2.LINE_AA)
            big = self._text(f"{avg:.1f}", min(72 * u * k, g["r"] * 0.62), (255, 255, 255), display=True)
        else:
            big = self._text("–", min(72 * u * k, g["r"] * 0.62), (255, 255, 255), display=True)
        blend(frame, big, cx - big.shape[1] / 2, cy - big.shape[0] + 4 * u, op)
        n = r["n"]
        sub = self._text("no votes yet" if not n else f"{n} vote{'s' if n != 1 else ''}", 14 * u * k, SOFT, "semibold")
        blend(frame, sub, cx - sub.shape[1] / 2, cy + 12 * u * k, op)
        most = max([1.0] + counts)
        for row in b["rows"]:
            c = counts[row["val"] - 1]
            x0, x1, y, hh = ox + row["x0"], ox + row["x1"], oy + row["y"], row["hh"]
            length = (x1 - x0) * (c / most) * grow
            if length > 1:
                pts = (int(x0), int(y - hh), int(x0 + max(length, 2 * hh)), int(y + hh))
                cv2.rectangle(frame, (pts[0] + int(hh), pts[1]), (pts[2] - int(hh), pts[3]), row["col"], -1, cv2.LINE_AA)
                cv2.circle(frame, (pts[0] + int(hh), int(y)), int(hh), row["col"], -1, cv2.LINE_AA)
                cv2.circle(frame, (pts[2] - int(hh), int(y)), int(hh), row["col"], -1, cv2.LINE_AA)
            num = self._text(str(int(round(c))), 13 * u * k, (255, 255, 255), "bold")
            blend(frame, num, x1 + 10 * u, y - num.shape[0] / 2, op)

    # ---- value cards: what customers get ------------------------------------------------------------------
    def _build_value(self, frame_img, m, lay, data):
        u, k, pad, w, h = self.u, lay["k"], lay["pad"], lay["w"], lay["h"]
        d = ImageDraw.Draw(frame_img)
        top = self._header(d, m, lay, "Sprint review", "What customers get", data)
        values = (data or {}).get("values") or []
        if not values:
            fm = font(int(17 * u * k), "medium")
            for i, line in enumerate(wrap_text("No value cards yet. Add them in the Sprints panel: what customers get from this "
                                               "sprint, in their words.", fm, int(w - 2 * pad))):
                d.text((m + pad, m + top + 10 * u * k + i * 26 * u * k), line, font=fm, fill=(*SOFT, 255), anchor="lt")
            return {"base": to_array(frame_img), "cards": []}
        n = len(values)
        cols = (n if n <= 3 else 2 if n == 4 else 3) if self.full else (1 if n <= 3 else 2)
        rows = math.ceil(n / cols)
        gap = 14 * u * k
        area = h - top - pad
        ch = min(150 * u * k, (area - gap * (rows - 1)) / rows)
        cw = (w - 2 * pad - gap * (cols - 1)) / cols
        y0 = top + max(0.0, (area - rows * ch - (rows - 1) * gap) / 2) * 0.6
        cards = []
        for j, v in enumerate(values):
            r, c = divmod(j, cols)
            cards.append((m + pad + c * (cw + gap), m + y0 + r * (ch + gap), to_array(self._value_card(v, int(cw), int(ch), k))))
        return {"base": to_array(frame_img), "cards": cards}

    def _value_card(self, v, w, h, k):
        u, s = self.u, 2
        img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        rad = int(16 * u * s)
        d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), rad, fill=(*mix(self.deep, (255, 255, 255), 0.07), 245),
                            outline=(*self.accent, 150), width=max(1, int(1.6 * u * s)))
        p = 16 * u * k * s
        x = p
        pic = None
        if v.get("image"):
            try:
                pic = Image.open(v["image"]).convert("RGBA")
            except Exception:  # noqa: BLE001 - a missing picture just leaves the card without one
                pic = None
        if pic is not None:                                     # the picture on the left, cut to fit
            ph = int(h * s - 2 * p)
            pw = int(min(w * s * 0.42, ph * 1.5))
            sc = max(pw / pic.width, ph / pic.height)
            pic = pic.resize((max(1, int(pic.width * sc)), max(1, int(pic.height * sc))), Image.LANCZOS)
            l, t = (pic.width - pw) // 2, (pic.height - ph) // 2
            pic = pic.crop((l, t, l + pw, t + ph))
            mask = Image.new("L", (pw, ph), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, pw - 1, ph - 1), int(10 * u * s), fill=255)
            img.paste(pic, (int(p), int(p)), mask)
            x = p + pw + 16 * u * k * s
        else:                                                   # a tick in a circle
            r = 17 * u * k * s
            cy = p + r
            d.ellipse((x, cy - r, x + 2 * r, cy + r), fill=(*self.ahead_colour, 255))
            d.line([(x + r * 0.55, cy + r * 0.02), (x + r * 0.88, cy + r * 0.36), (x + r * 1.48, cy - r * 0.34)],
                   fill=(14, 40, 26, 255), width=max(2, int(4 * u * s)), joint="curve")
            x += 2 * r + 14 * u * k * s
        room = w * s - x - p
        ft = font(int(19 * u * k * s), "bold")
        fd = font(int(13 * u * k * s), "medium")
        lines = wrap_text(v.get("text") or "", ft, int(room))
        dl = wrap_text(v.get("detail") or "", fd, int(room)) if v.get("detail") else []
        lh, dh = 25 * u * k * s, 18 * u * k * s
        fit = int((h * s - 2 * p) // lh)
        keep = max(1, min(3, fit))
        if len(lines) > keep:
            lines = lines[:keep - 1] + [clip(" ".join(lines[keep - 1:]), ft, room)]
        dkeep = max(0, min(2, int((h * s - 2 * p - len(lines) * lh - 6 * u * s) // dh)))
        if len(dl) > dkeep:
            dl = dl[:max(0, dkeep - 1)] + ([clip(" ".join(dl[dkeep - 1:]), fd, room)] if dkeep else [])
        block = len(lines) * lh + (6 * u * s + len(dl) * dh if dl else 0)
        y = max(p, (h * s - block) / 2) if pic is not None else p + 2 * u * s
        for line in lines:
            d.text((x, y + lh * 0.78), line, font=ft, fill=(255, 255, 255, 255), anchor="ls")
            y += lh
        y += 6 * u * s
        for line in dl:
            d.text((x, y + dh * 0.78), line, font=fd, fill=(*SOFT, 255), anchor="ls")
            y += dh
        return img.resize((w, h), Image.LANCZOS)

    def _render_value(self, frame, b, ox, oy, op, now):
        u = self.u
        blend(frame, b["base"], ox, oy, op)
        st = self.value_step
        for j, (cx, cy, card) in enumerate(b.get("cards") or []):
            if st is None:
                t0 = self.view_t0 + 0.45 + 0.55 * j
            elif j < st["shown"]:
                t0 = st["times"][j]
            else:
                continue
            t = (now - t0) / 0.6
            if t <= 0:
                continue
            e = ease_out_back(min(1.0, t))
            a = min(1.0, t * 1.6)
            blend(frame, card, ox + cx + (1 - e) * 70 * u, oy + cy, op * a)

    def _bar(self, w, h, colour):
        u, s = self.u, 2
        img = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        r = int(min(8 * u * s, w * s / 2, h * s / 2))
        d.rounded_rectangle((0, 0, w * s - 1, h * s + r), r, fill=(*colour, 255))     # square at the bottom
        d.rounded_rectangle((0, 0, w * s - 1, h * s + r), r, fill=None, outline=(255, 255, 255, 70), width=max(1, int(1.2 * u * s)))
        return to_array(img.resize((w, h), Image.LANCZOS))

    # ---- small pictures, made once ----------------------------------------------------------------------
    def _text(self, text, size, colour=(255, 255, 255), weight="bold", display=False):
        key = (text, int(size), colour, weight, display)
        if key not in self._texts:
            if len(self._texts) > 300:
                self._texts.clear()
            f = dfont(int(size), 700) if display else font(int(size), weight)
            l, t, r, b = f.getbbox(text)
            img = Image.new("RGBA", (max(1, r - min(l, 0) + 4), max(1, b + 6)), (0, 0, 0, 0))
            ImageDraw.Draw(img).text((2 - min(l, 0), 2), text, font=f, fill=(*colour, 255))
            self._texts[key] = to_array(img)
        return self._texts[key]

    def _avatar(self, colour, size):
        key = (colour, size)
        if key not in self._avatars:
            u, s = self.u, 3
            pad = int(size * 0.6)
            S = (size + 2 * pad) * s
            img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            c = S / 2
            for k in range(10, 0, -1):                          # a soft glow
                r = size * s / 2 + k * pad * s / 10
                d.ellipse((c - r, c - r, c + r, c + r), fill=(*colour, int(9 * (11 - k) / 2)))
            r = size * s / 2
            d.ellipse((c - r, c - r, c + r, c + r), fill=(*colour, 255), outline=(255, 255, 255, 255), width=int(2.5 * u * s))
            # three heads: the team, never one person
            for dx, sc in ((-0.32, 0.8), (0.32, 0.8), (0.0, 1.0)):
                hr = r * 0.17 * sc
                hx, hy = c + dx * r, c - r * 0.18 - (0.06 * r if sc == 1.0 else 0)
                d.ellipse((hx - hr, hy - hr, hx + hr, hy + hr), fill=(255, 255, 255, 255))
                bw = r * 0.3 * sc
                d.pieslice((hx - bw, hy + hr * 0.9, hx + bw, hy + hr * 0.9 + 2 * bw), 180, 360, fill=(255, 255, 255, 255))
            img = img.resize((S // s, S // s), Image.LANCZOS)
            self._avatars[key] = (to_array(img), pad + size / 2)
        return self._avatars[key]

    def _story_card(self, card, big):
        key = (card["key"], card["title"], card["points"], big)
        if key not in self._cards:
            if len(self._cards) > 60:
                self._cards.clear()
            u = self.u * (1.25 if big else 1.0) * (1.15 if self.full else 1.0)
            w, h = int(340 * u), int(86 * u)
            img, m = glass_frame(w, h, u, self.deep, self.accent, radius=int(18 * u), body_alpha=236, wave=False)
            d = ImageDraw.Draw(img)
            draw_label(d, m + 20 * u, m + 24 * u, card["key"], u, self.accent, size=11)
            f = font(int(19 * u), "bold")
            title = card["title"]
            pill = f"+{fmt(card['points'])} pts"
            fp = font(int(15 * u), "bold")
            pw = fp.getlength(pill) + 26 * u
            while f.getlength(title) > w - 60 * u - pw and len(title) > 4:
                title = title[:-2] + "…" if not title.endswith("…") else title[:-3] + "…"
            d.text((m + 20 * u, m + 56 * u), title, font=f, fill=(255, 255, 255, 255), anchor="lm")
            d.rounded_rectangle((m + w - 18 * u - pw, m + 56 * u - 15 * u, m + w - 18 * u, m + 56 * u + 15 * u), int(15 * u), fill=(*GOLD, 255))
            d.text((m + w - 18 * u - pw / 2, m + 56 * u), pill, font=fp, fill=(40, 26, 4, 255), anchor="mm")
            self._cards[key] = (to_array(img), m, w, h)
        return self._cards[key]

    def _banner(self, text, sub):
        key = ("banner", text, sub, self.full)
        if key not in self._cards:
            u = self.u * (1.2 if self.full else 1.0)
            f = dfont(int(34 * u), 700)
            lines = wrap_text(text, f, int(520 * u))[:2]
            w = int(max(320 * u, max(f.getlength(l) for l in lines) + 70 * u))
            h = int((84 + 42 * len(lines)) * u)
            img, m = glass_frame(w, h, u, self.deep, GOLD, radius=int(24 * u), body_alpha=240, wave=False)
            d = ImageDraw.Draw(img)
            fl = font(int(13 * u), "bold")
            label = "SPRINT GOAL"
            tw = sum(fl.getlength(c) + 2.4 * u for c in label)
            tx = m + w / 2 - tw / 2
            for ch in label:
                d.text((tx, m + 32 * u), ch, font=fl, fill=(*GOLD, 255), anchor="lm")
                tx += fl.getlength(ch) + 2.4 * u
            for j, line in enumerate(lines):
                d.text((m + w / 2, m + 52 * u + 42 * u * j), line, font=f, fill=(255, 255, 255, 255), anchor="mt")
            d.text((m + w / 2, m + h - 26 * u), sub, font=font(int(17 * u), "bold"), fill=(*GOLD, 255), anchor="mm")
            self._cards[key] = (to_array(img), m, w, h)
        return self._cards[key]

    def _weather_parts(self, size):
        if size not in self._weather:
            s = 3
            S = int(size * s)

            def canvas():
                return Image.new("RGBA", (S, S), (0, 0, 0, 0))
            sun = canvas()
            d = ImageDraw.Draw(sun)
            c, r = S * 0.5, S * 0.2
            d.ellipse((c - r * 1.6, c - r * 1.6, c + r * 1.6, c + r * 1.6), fill=(*GOLD, 50))
            d.ellipse((c - r, c - r, c + r, c + r), fill=(*GOLD, 255))
            rays = canvas()
            d = ImageDraw.Draw(rays)
            for i in range(10):
                a = math.radians(i * 36)
                d.line((c + math.cos(a) * r * 1.45, c + math.sin(a) * r * 1.45, c + math.cos(a) * r * 2.1, c + math.sin(a) * r * 2.1),
                       fill=(*GOLD, 255), width=int(S * 0.035))

            def cloud(colour, alpha):
                img = canvas()
                d = ImageDraw.Draw(img)
                y = S * 0.6
                for cx, cy, rr in ((0.36, 0.0, 0.15), (0.55, -0.07, 0.19), (0.7, 0.02, 0.13)):
                    d.ellipse((S * cx - S * rr, y + S * cy - S * rr, S * cx + S * rr, y + S * cy + S * rr), fill=(*colour, alpha))
                d.rounded_rectangle((S * 0.22, y - S * 0.02, S * 0.83, y + S * 0.15), int(S * 0.08), fill=(*colour, alpha))
                return img
            light = cloud((236, 242, 248), 245)
            dark = cloud((120, 132, 150), 250)
            bolt = canvas()
            ImageDraw.Draw(bolt).polygon([(S * 0.52, S * 0.66), (S * 0.42, S * 0.86), (S * 0.5, S * 0.86), (S * 0.44, S * 1.0),
                                          (S * 0.62, S * 0.8), (S * 0.53, S * 0.8), (S * 0.6, S * 0.66)], fill=(*GOLD, 255))
            down = lambda img: to_array(img.resize((size, size), Image.LANCZOS))   # noqa: E731
            self._weather[size] = {"sun": down(sun), "rays": down(rays), "light": down(light), "dark": down(dark), "bolt": down(bolt)}
        return self._weather[size]

    def _draw_weather(self, frame, x, y, size, kind, now, op):
        size = int(size) // 2 * 2
        parts = self._weather_parts(size)
        if kind == "sunny":
            M = cv2.getRotationMatrix2D((size / 2, size / 2), -now * 10, 1.0)
            rays = cv2.warpAffine(parts["rays"], M, (size, size), flags=cv2.INTER_LINEAR, borderValue=(0, 0, 0, 0))
            blend(frame, rays, x, y, op)
            pulse = 0.92 + 0.08 * math.sin(now * 1.6)
            blend(frame, parts["sun"], x, y, op * pulse)
        elif kind == "cloudy":
            blend(frame, parts["sun"], x + size * 0.14, y - size * 0.14, op)
            blend(frame, parts["light"], x + math.sin(now * 0.7) * size * 0.05, y, op)
        else:
            blend(frame, parts["dark"], x + math.sin(now * 0.5) * size * 0.03, y - size * 0.06, op)
            u = self.u
            for j in range(7):                                  # rain
                ph = (now * 1.6 + j * 0.37) % 1.0
                rx = x + size * (0.28 + 0.08 * j) - ph * size * 0.08
                ry = y + size * (0.66 + ph * 0.3)
                cv2.line(frame, (int(rx), int(ry)), (int(rx - 3 * u), int(ry + 8 * u)), (150, 175, 205), max(1, int(1.6 * u)), cv2.LINE_AA)
            flash = (now % 4.2)
            if flash < 0.12 or 0.22 < flash < 0.3:
                blend(frame, parts["bolt"], x, y - size * 0.06, op)

    # ---- where the team is ---------------------------------------------------------------------------
    def _rest(self):
        pts = self._actual_points()
        i, done, rem = pts[-1]
        return float(i), done, rem

    def _path_px(self, X, Y, pts):
        return [(X(i), Y(self._value(done, rem))) for i, done, rem in pts]

    def _drive(self, path, t):
        """A point a share t along a path of pixels."""
        if len(path) < 2:
            return path[0], len(path) - 1
        lens = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(path, path[1:])]
        total = sum(lens) or 1
        goal = total * max(0.0, min(1.0, t))
        for j, ln in enumerate(lens):
            if goal <= ln or j == len(lens) - 1:
                f = 0 if ln == 0 else min(1.0, goal / ln)
                a, b = path[j], path[j + 1]
                return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), j
            goal -= ln
        return path[-1], len(path) - 1

    def _steps(self, ck, cards):
        """The team's stops during a check-in: from the last check-in, one stop per story, to now."""
        frm, to = ck["from"], ck["to"]
        total = sum(max(0.0, c["points"]) for c in cards)
        stops = [(frm["i"], frm["done"], frm["remaining"])]
        cum = 0.0
        for j, c in enumerate(cards):
            cum += max(0.0, c["points"])
            share = cum / total if total > 0 else (j + 1) / len(cards)
            stops.append((frm["i"] + (to["i"] - frm["i"]) * share, frm["done"] + (to["done"] - frm["done"]) * share,
                          frm["remaining"] + (to["remaining"] - frm["remaining"]) * share))
        if not cards:
            stops.append((to["i"], to["done"], to["remaining"]))
        stops[-1] = (to["i"], to["done"], to["remaining"])
        return stops

    def _position(self, now, X, Y):
        """(i, done, remaining, line up to here [(i, done, rem)], progress 0..1 of a check-in) right now."""
        d = self.data
        pts = self._actual_points()
        m = self.moment
        if m and m["kind"] in ("checkin", "steps"):
            ck = d["checkin"]
            stops = self._steps(ck, m["cards"])
            before = [p for p in pts if p[0] < ck["from"]["i"]] + [stops[0]]
            if m["kind"] == "checkin":
                n = len(m["cards"])
                if n == 0:
                    t = ease_in_out_cubic((now - m["t0"] - 0.4) / 2.4)
                    a, b = stops[0], stops[-1]
                    cur = tuple(a[q] + (b[q] - a[q]) * t for q in range(3))
                    if t >= 1 and m["done_at"] is None:
                        m["done_at"] = now
                    return cur, before, t
                k = (now - m["t0"] - 0.5) / self._card_time(n)    # in card times since the first card
                done, frac = 0, 0.0
                for idx in range(n):                            # card idx moves the team from k = idx + 0.85
                    start = idx + 0.85
                    if k >= start + 0.6:
                        done = idx + 1
                    elif k >= start:
                        frac = ease_in_out_cubic((k - start) / 0.6)
                        break
                    else:
                        break
                a, b = stops[done], stops[min(n, done + 1)]
                cur = tuple(a[q] + (b[q] - a[q]) * frac for q in range(3))
                if done >= n and m["done_at"] is None:
                    m["done_at"] = now
                return cur, before + stops[1:done + 1], (done + frac) / n
            # steps: one story per press
            j = min(m["step"], len(stops) - 1)
            a = stops[max(0, j - 1)]
            b = stops[j]
            t = ease_in_out_cubic((now - m["t_step"]) / 0.9)
            cur = tuple(a[q] + (b[q] - a[q]) * t for q in range(3))
            progress = 1.0 if m.get("finished") and t >= 1 else (max(0, j - 1) + t) / max(1, len(stops) - 1)
            return cur, before + stops[1:max(1, j)], progress
        # the reveal: drive along the real progress
        t = ease_in_out_cubic((now - self.reveal_t0 - 1.6) / 1.9)
        path = self._path_px(X, Y, pts)
        if t >= 1 or len(pts) < 2:
            return pts[-1], pts[:-1], 1.0
        (px, py), seg = self._drive(path, t)
        a, b = pts[seg], pts[min(len(pts) - 1, seg + 1)]
        ax, bx = X(a[0]), X(b[0])
        f = 0 if bx == ax else (px - ax) / (bx - ax)
        cur = tuple(a[q] + (b[q] - a[q]) * f for q in range(3))
        return cur, pts[:seg + 1], t

    @staticmethod
    def _card_time(n):
        return max(0.75, min(1.3, 5.0 / max(1, n)))

    # ---- each frame ---------------------------------------------------------------------------------
    def active(self, now):
        return self.fade.visible(now)

    def render(self, frame, now):
        level = self.fade.value(now)
        if level <= 0.002:
            return frame
        if self._built is None or self._built["key"] != self._want():
            self._build_async()
        b = self._built
        if b is None:
            return frame
        u = self.u
        left, top, w, h = b["geo"]
        m, lay = b["m"], b["lay"]
        if self.full:                                          # full screen: the camera goes dark behind it
            if self._backdrop is None or self._backdrop.shape != frame.shape:
                self._backdrop = np.empty_like(frame)
                self._backdrop[:] = mix(self.deep, (0, 0, 0), 0.4)
            a = 0.86 * min(1.0, level * 1.4)
            frame = cv2.addWeighted(frame, 1 - a, self._backdrop, a, 0)
        op = min(1.0, level * 1.3)
        slide = (1 - ease_out_cubic(level)) * 80 * u
        ox, oy = left + slide - m, top - m                    # where the sprite's corner goes
        if b["key"][2] == "gallery":
            blend(frame, b["base"], ox, oy, op)
            for j, (tx, ty, tile) in enumerate(b.get("tiles") or []):
                t = ease_out_cubic((now - self.view_t0 - 0.25 - 0.18 * j) / 0.6)
                if t > 0:
                    blend(frame, tile, ox + tx, oy + ty + (1 - t) * 24 * u, op * t)
            return frame
        if b["key"][2] in ("stats", "confidence", "value"):
            getattr(self, "_render_" + b["key"][2])(frame, b, ox, oy, op, now)
            return frame
        if not self._has_road() or "road" not in b:
            blend(frame, b["base"], ox, oy, op)
            return frame
        # the card and the road, drawing itself from start to finish
        reveal = ease_in_out_cubic((now - self.reveal_t0 - 0.2) / 1.4)
        if reveal >= 1:
            blend(frame, b["full_img"], ox, oy, op)
        else:
            blend(frame, b["base"], ox, oy, op)
            cut = int(b["road_end"] * reveal)
            if cut > 2:
                blend(frame, b["road"][:, :cut], ox, oy, op)
        X0, Y0, mode, n = self._scale(lay)
        X = lambda i: ox + m + X0(i)                           # noqa: E731
        Y = lambda v: oy + m + Y0(v)                           # noqa: E731
        k = lay["k"]
        if reveal > 0.85:
            vis = min(1.0, (reveal - 0.85) / 0.15) * op if reveal < 1 else op
            cur, line, progress = self._position(now, X, Y)
            ci, cdone, crem = cur
            ahead = self._ahead(ci, cdone, crem)
            colour = self.ahead_colour if ahead else self.behind_colour
            # the real progress so far
            pts = [(X(i), Y(self._value(dn, rm))) for i, dn, rm in line] + [(X(ci), Y(self._value(cdone, crem)))]
            if len(pts) > 1:
                arr = np.array([[int(px), int(py)] for px, py in pts], np.int32)
                thick = max(2, int(4.2 * u * k))
                if vis >= 0.99:
                    cv2.polylines(frame, [arr], False, (255, 255, 255), thick + max(2, int(3 * u)), cv2.LINE_AA)
                    cv2.polylines(frame, [arr], False, colour, thick, cv2.LINE_AA)
            # where this pace leads (only when the team is at rest)
            settled = (self.moment is None or self.moment.get("finished")) and progress >= 1 and not self.data.get("ended")
            if settled and self.data.get("started", True):
                self._forecast_line(frame, X, Y, ci, cdone, crem, colour, vis, now)
            # the team
            size = int(46 * u * k)
            av, half = self._avatar(colour, size)
            bob = math.sin(now * 2.2) * 1.6 * u if settled else 0.0
            ax, ay = X(ci), Y(self._value(cdone, crem)) + bob
            blend(frame, av, ax - half, ay - half, vis)
            tag = self._text(self.team.upper(), 11 * u * k, (255, 255, 255), "bold")
            tx, ty = ax - tag.shape[1] / 2, ay - size / 2 - 12 * u - tag.shape[0]
            cv2.rectangle(frame, (int(tx - 7 * u), int(ty - 2 * u)), (int(tx + tag.shape[1] + 7 * u), int(ty + tag.shape[0] + 1 * u)),
                          mix(self.deep, (0, 0, 0), 0.2), -1, cv2.LINE_AA) if vis > 0.99 else None
            blend(frame, tag, tx, ty, vis)
            # the numbers
            self._numbers(frame, ox + m, oy + m, lay, cdone, crem, op)
            self._message(frame, ox + m, oy + m, lay, op if self.moment is None or progress >= 1 else op * 0.4)
            # the weather
            wx, wy, ws = lay["weather"]
            self._draw_weather(frame, ox + m + wx, oy + m + wy, ws, self.data.get("weather", "sunny"), now, op)
            # the moments on top
            self._moment_overlays(frame, now, X, Y, ax, ay, ox + m, oy + m, lay, op)
        else:
            self._numbers(frame, ox + m, oy + m, lay, None, None, op)
        self._celebration(frame, now, ox + m, oy + m, w, h, op)
        return frame

    def _render_stats(self, frame, b, ox, oy, op, now):
        u = self.u
        blend(frame, b["base"], ox, oy, op)
        t_view = now - self.view_t0
        for j, (tx, ty, tile) in enumerate(b.get("tiles") or []):
            t = ease_out_cubic((t_view - 0.2 - 0.15 * j) / 0.55)
            if t > 0:
                blend(frame, tile, ox + tx, oy + ty + (1 - t) * 20 * u, op * t)
        for i, bar in enumerate(b.get("bars") or []):
            t = ease_out_back(min(1.0, max(0.0, (t_view - 0.75 - 0.07 * i) / 0.55)))
            if t <= 0 or bar["sprite"] is None:
                continue
            hh = max(1, int(bar["h"] * min(t, 1.08)))
            spr = bar["sprite"] if hh == bar["sprite"].shape[0] else \
                cv2.resize(bar["sprite"], (bar["sprite"].shape[1], hh), interpolation=cv2.INTER_LINEAR)
            blend(frame, spr, ox + bar["x"], oy + bar["base"] - hh, op)
            if t >= 0.9:
                v = bar["val"]
                blend(frame, v, ox + bar["cx"] - v.shape[1] / 2, oy + bar["base"] - hh - v.shape[0] - 3 * u,
                      op * min(1.0, (t - 0.9) / 0.1 if t < 1 else 1.0))

    def _forecast_line(self, frame, X, Y, ci, cdone, crem, colour, op, now):
        d = self.data
        n = len(d["days"])
        pace = float(d.get("pace") or 0)
        last = n - 1
        if ci >= last:
            return
        if d.get("mode", "burndown") == "burndown":
            if pace > 0 and crem / pace <= last - ci:
                ei, ev = ci + crem / pace, 0.0
            else:
                ei, ev = last, max(0.0, crem - pace * (last - ci))
            a, b = (X(ci), Y(crem)), (X(ei), Y(ev))
        else:
            scope = float((d.get("now") or {}).get("scope") or d.get("committed") or 0)
            if pace > 0 and (scope - cdone) / pace <= last - ci:
                ei, ev = ci + (scope - cdone) / pace, scope
            else:
                ei, ev = last, cdone + pace * (last - ci)
            a, b = (X(ci), Y(cdone)), (X(ei), Y(ev))
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        u = self.u
        step = 13 * u
        shift = (now * 18 * u) % step                          # the dots move gently towards the finish
        r = max(2, int(2.6 * u))
        q = 28 * u + shift
        while q < dist:
            f = q / dist
            cv2.circle(frame, (int(a[0] + (b[0] - a[0]) * f), int(a[1] + (b[1] - a[1]) * f)), r, colour, -1, cv2.LINE_AA)
            q += step
        if dist > 30 * u:
            cv2.circle(frame, (int(b[0]), int(b[1])), int(6 * u), colour, max(1, int(2 * u)), cv2.LINE_AA)

    def _numbers(self, frame, cx, cy, lay, done, rem, op):
        d = self.data or {}
        now = d.get("now") or {}
        u, k, pad, w = self.u, lay["k"], lay["pad"], lay["w"]
        done = now.get("done", 0) if done is None else done
        rem = now.get("remaining", 0) if rem is None else rem
        values = [fmt(done), fmt(rem), str(now.get("daysLeft", 0))]
        for j, v in enumerate(values):
            t = self._text(v, 46 * u * k, (255, 255, 255), display=True)
            x = cx + pad + (w - 2 * pad) * j / 3
            blend(frame, t, x - 2 * u, cy + lay["num_y"] - t.shape[0] / 2 - 10 * u * k, op)

    def _message(self, frame, cx, cy, lay, op):
        d = self.data or {}
        msg = (d.get("forecast") or {}).get("message") or ""
        if not msg:
            return
        u, k = self.u, lay["k"]
        ahead = (d.get("weather") or "sunny") == "sunny"
        dot = self.ahead_colour if ahead else self.behind_colour
        t = self._text(msg, 21 * u * k, (238, 242, 247), "semibold")
        x, y = cx + lay["pad"], cy + lay["msg_y"] - t.shape[0] / 2
        cv2.circle(frame, (int(x + 6 * u), int(y + t.shape[0] / 2)), int(6 * u * k), dot, -1, cv2.LINE_AA) if op > 0.5 else None
        blend(frame, t, x + 22 * u * k, y, op)

    def _moment_overlays(self, frame, now, X, Y, ax, ay, cx, cy, lay, op):
        m = self.moment
        if not m:
            return
        u = self.u
        mid_x = cx + (lay["x0"] + lay["x1"]) / 2
        top_y = cy + lay["y0"] - 6 * u
        if m["kind"] == "checkin":
            n = len(m["cards"])
            dur = self._card_time(n)
            for j, card in enumerate(m["cards"]):
                a = (now - m["t0"] - 0.5 - j * dur) / dur
                if a < 0 or a > 1.25:
                    continue
                spr, cm, cw, ch = self._story_card(card, False)
                if a < 0.3:                                  # pops up
                    sc = max(0.05, ease_out_back(a / 0.3, 1.5))
                    x, y, o = mid_x, top_y + ch / 2, min(1.0, a / 0.15)
                elif a < 0.7:                                # stays a moment
                    sc, x, y, o = 1.0, mid_x, top_y + ch / 2, 1.0
                else:                                        # flies to the team
                    f = ease_in_out_cubic((a - 0.7) / 0.45)
                    sc = 1 - 0.75 * f
                    x = mid_x + (ax - mid_x) * f
                    y = top_y + ch / 2 + (ay - top_y - ch / 2) * f
                    o = 1 - max(0.0, (a - 1.0) / 0.25)
                img = spr if abs(sc - 1) < 0.01 else cv2.resize(spr, (max(2, int(spr.shape[1] * sc)), max(2, int(spr.shape[0] * sc))),
                                                                interpolation=cv2.INTER_LINEAR)
                blend(frame, img, x - img.shape[1] / 2, y - img.shape[0] / 2, op * max(0.0, o))
            if m["done_at"] is not None:
                if m["celebrate"] and self.celebrate_t0 is None:
                    self._celebrate(now)
                if now - m["done_at"] > 0.8:
                    self.moment = None
        elif m["kind"] == "steps":
            cards = m["cards"]
            j = m["step"]
            if 1 <= j <= len(cards) and not m.get("finished"):
                spr, cm, cw, ch = self._story_card(cards[j - 1], True)
                t = now - m["t_step"]
                sc = max(0.05, ease_out_back(min(1.0, t / 0.35), 1.4))
                img = spr if abs(sc - 1) < 0.01 else cv2.resize(spr, (max(2, int(spr.shape[1] * sc)), max(2, int(spr.shape[0] * sc))),
                                                                interpolation=cv2.INTER_LINEAR)
                blend(frame, img, mid_x - img.shape[1] / 2, top_y + ch / 2 - img.shape[0] / 2, op * min(1.0, t / 0.2))
                tag = self._text(f"Story {j} of {len(cards)}", 13 * u * lay["k"], (199, 208, 219), "semibold")
                blend(frame, tag, mid_x - tag.shape[1] / 2, top_y + ch + 14 * u, op)

    def _celebration(self, frame, now, cx, cy, w, h, op):
        if self.celebrate_t0 is None:
            return
        t = now - self.celebrate_t0
        if t > 6.0:
            self.celebrate_t0 = None
            return
        u = self.u
        seed = self.celebrate_t0
        for j, c in enumerate(self._conf):
            c.burst(seed + j * 0.37)
            c.draw(frame, cx + w * (0.3 + 0.4 * j), cy + h * 0.2, t - 0.15 * j, u, op)
        goal = (self.data or {}).get("goal") or "Sprint goal"
        spr, m, bw, bh = self._banner(goal, self.celebrate_text)
        pop = ease_out_back(min(1.0, max(0.0, (t - 0.2) / 0.5)), 1.5)
        fade = min(1.0, max(0.0, (6.0 - t) / 0.6))
        if pop > 0.03:
            img = spr if abs(pop - 1) < 0.01 else cv2.resize(spr, (max(2, int(spr.shape[1] * pop)), max(2, int(spr.shape[0] * pop))),
                                                             interpolation=cv2.INTER_LINEAR)
            blend(frame, img, cx + w / 2 - img.shape[1] / 2, cy + h * 0.42 - img.shape[0] / 2, op * fade * min(1.0, pop))
