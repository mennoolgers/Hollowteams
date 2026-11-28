"""Live map: "Where are you calling from?" People type their city or country in the Teams or
Zoom chat, and a pin drops on a map of Europe for every person.

Web addresses (Stream Deck):
  /effect/map              show / hide the map
  /effect/map/reset        remove all pins
  /effect/map/add?name=Ana&place=Lyon     add a person by hand (also handy for testing)

Chat messages arrive through the 'chat' action. Answers typed shortly before you show the
map also count (people often answer while you are still asking), see 'lookback_seconds'.
One pin per person: if someone writes another place, their pin moves.

Map: Natural Earth (public domain). Places: GeoNames (CC BY 4.0), see assets/.
"""
import json
import math
import threading
import time

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from effects.preshow import dfont, tracked
from fx import (HERE, Effect, blend, blend_card, ease_out_back, ease_out_cubic, font, mix, rgb,
                to_array)

MAP_FILE = HERE / "assets" / "europe_map.json"
SS = 2                       # draw the map twice as big, then shrink: smooth coastlines
POP = 0.55                   # seconds for a pin to drop in
RIPPLE = 1.4                 # seconds for the ring around a new pin
BUBBLE = 5.0                 # seconds the "Ana · Lyon" bubble stays


class Map(Effect):
    title = "Map"
    kind = "toggle"
    layer = 22               # like slides: beside you, below key word / timer / poll

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.fade.seconds_in = self.cfg.get("fade_in", 0.7)
        self.fade.seconds_out = self.cfg.get("fade_out", 0.55)
        self.heading = str(self.cfg.get("title", "Where are you calling from?"))
        self.prompt = str(self.cfg.get("prompt", "Type your city or country in the chat"))
        self.label = str(self.cfg.get("label", "Live map")).upper()
        self.lookback = float(self.cfg.get("lookback_seconds", 180))
        self.size = float(self.cfg.get("size", 0.88))           # card height, part of the picture
        self.shade = float(self.cfg.get("shade", 0.75))
        self.camera_shift = float(self.cfg.get("camera_shift", 0.7))
        self.labels = int(self.cfg.get("labels", 8))            # place names written on the map
        self.pin_colour = rgb(self.cfg.get("pin_colour", "#FFC861"))
        self.land = rgb(self.cfg.get("land_colour", "#1F4772"))
        self.sea = rgb(self.cfg.get("sea_colour", "#081C33"))

        self.places = None                  # loaded in the background (takes a moment)
        self.inbox = []                     # recent chat messages: (time, voter, name, text)
        self.people = {}                    # voter -> {"name", "place", "t"}
        self.groups = []                    # pins: one per place, biggest first
        self.newest = None                  # (name, place label, time) for the bubble
        self._version = 0                   # goes up when the pins change
        self._drawn_version = -1
        self._dynamic = None                # counter sprite
        self._pins, self._labels, self._countries = {}, {}, {}
        self._lock = threading.Lock()
        self._base = None
        self._full_shade = None
        self.problem = None
        threading.Thread(target=self._load, daemon=True).start()

    # ---- loading -------------------------------------------------------------
    def _load(self):
        try:
            from places import Places
            self.mapdata = json.loads(MAP_FILE.read_text())
            self._build_base()
            self.places = Places()
        except Exception as err:  # noqa: BLE001
            self.problem = f"Map: could not load the map ({err})."
            print(self.problem, flush=True)

    def _geometry(self):
        """Card size and where the map sits inside it (for a 1920 x 1080 picture: about 900 x 950)."""
        h = int(self.H * self.size)
        header = int(h * 0.16)
        map_h = h - header
        map_w = int(map_h * self.mapdata["width"] / self.mapdata["height"])
        return map_w, h, header, map_h

    def _build_base(self):
        """The card: header with the question, the map below. Drawn once."""
        w, h, header, map_h = self._geometry()
        u = h / 950
        radius = int(26 * u)
        m = int(self.H * 0.05)                       # room for the shadow
        img = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
        shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rounded_rectangle((m, m + m // 4, m + w, m + h + m // 4), radius,
                                                 fill=(0, 0, 0, 140))
        img = Image.alpha_composite(img, shadow.filter(ImageFilter.GaussianBlur(m // 2)))

        card = Image.new("RGBA", (w, h), (*self.colours["deep"], 255))
        card.paste(self._draw_map(w, map_h), (0, header))
        d = ImageDraw.Draw(card)
        # soft fade from the header into the map
        fade = Image.new("L", (1, int(46 * u)))
        fade.putdata([int(255 * (1 - i / fade.height) ** 1.6) for i in range(fade.height)])
        band = Image.new("RGBA", (w, fade.height), (*self.colours["deep"], 255))
        band.putalpha(fade.resize((w, fade.height)))
        card.alpha_composite(band, (0, header))
        accent = self.pin_colour
        pad = int(34 * u)
        tracked(d, (pad, int(34 * u)), self.label, font(int(15 * u), "bold"), (*accent, 255), 3 * u, "l")
        d.ellipse((pad - int(16 * u), int(34 * u) - int(4 * u), pad - int(8 * u), int(34 * u) + int(4 * u)),
                  fill=(*accent, 255))
        d.text((pad - int(16 * u) + int(0 * u), int(74 * u)), self.heading, font=dfont(int(40 * u), 700),
               fill=(*self.colours["text"], 255), anchor="lm")
        d.text((pad - int(16 * u), int(116 * u)), self.prompt, font=font(int(20 * u), "medium"),
               fill=(*mix(self.colours["text"], self.colours["accent"], 0.45), 255), anchor="lm")
        credit = "Map: Natural Earth · Places: GeoNames"
        d.text((w - int(30 * u), int(116 * u)), credit, font=font(int(12 * u), "medium"),
               fill=(*self.colours["accent"], 150), anchor="rm")
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=255)
        img.paste(card, (m, m), mask)
        ImageDraw.Draw(img).rounded_rectangle((m, m, m + w - 1, m + h - 1), radius,
                                              outline=(*self.colours["accent"], 60), width=max(1, int(1.5 * u)))
        self._card = (w, h, header, map_h, m, u)
        self._base = (to_array(img), (m + radius, m + radius, m + w - radius, m + h - radius))

    def _draw_map(self, w, h):
        k = w * SS / self.mapdata["width"]
        sea = Image.new("RGB", (w * SS, h * SS), self.sea)
        # a soft lighter sea in the middle, darker to the edges
        glow = Image.new("L", (64, 64), 0)
        ImageDraw.Draw(glow).ellipse((4, 6, 60, 62), fill=70)
        glow = glow.filter(ImageFilter.GaussianBlur(10)).resize(sea.size)
        sea.paste(Image.new("RGB", sea.size, mix(self.sea, self.colours["accent"], 0.22)), (0, 0), glow)
        d = ImageDraw.Draw(sea)
        border = mix(self.land, self.colours["accent"], 0.45)
        for country in self.mapdata["countries"]:
            for ring in country["rings"]:
                d.polygon([(x * k, y * k) for x, y in ring], fill=self.land)
        for country in self.mapdata["countries"]:
            for ring in country["rings"]:
                d.line([(x * k, y * k) for x, y in ring] + [(ring[0][0] * k, ring[0][1] * k)],
                       fill=border, width=SS)
        return sea.resize((w, h), Image.LANCZOS).convert("RGBA")

    def _country_sprite(self, code):
        """A lighter version of one country, shown once someone from there joins."""
        if code not in self._countries:
            w, _h, _header, map_h, _m, _u = self._card
            k = w * SS / self.mapdata["width"]
            rings = [r for c in self.mapdata["countries"] if c.get("c") == code for r in c["rings"]]
            if not rings:
                self._countries[code] = None
                return None
            xs = [x * k for r in rings for x, _y in r]
            ys = [y * k for r in rings for _x, y in r]
            x0, y0 = max(0, int(min(xs)) - 4), max(0, int(min(ys)) - 4)
            x1, y1 = min(w * SS, int(max(xs)) + 4), min(map_h * SS, int(max(ys)) + 4)
            if x1 <= x0 or y1 <= y0:
                self._countries[code] = None
                return None
            img = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            fill = (*mix(self.land, self.colours["accent"], 0.35), 255)
            line = (*mix(self.land, self.colours["accent"], 0.8), 255)
            for r in rings:
                pts = [(x * k - x0, y * k - y0) for x, y in r]
                d.polygon(pts, fill=fill)
                d.line(pts + [pts[0]], fill=line, width=SS)
            size = (max(1, img.width // SS), max(1, img.height // SS))
            self._countries[code] = (to_array(img.resize(size, Image.LANCZOS)), x0 // SS, y0 // SS)
        return self._countries[code]

    # ---- where on the card is a place ---------------------------------------
    def _xy(self, lat, lon):
        p = self.mapdata["projection"]
        l, ph, p0 = math.radians(lon - p["lon0"]), math.radians(lat), math.radians(p["lat0"])
        kk = math.sqrt(2 / (1 + math.sin(p0) * math.sin(ph) + math.cos(p0) * math.cos(ph) * math.cos(l)))
        x = kk * math.cos(ph) * math.sin(l)
        y = -kk * (math.cos(p0) * math.sin(ph) - math.sin(p0) * math.cos(ph) * math.cos(l))
        w = self._card[0]
        f = w / self.mapdata["width"]
        return (x - p["x0"]) * p["scale"] * f, (y - p["y0"]) * p["scale"] * f + self._card[2]

    # ---- controls -------------------------------------------------------------
    def set(self, on, now, options=None):
        was_on = self.fade.on
        super().set(on, now, options)
        if on and not was_on:
            self._take_inbox(now, lookback=True)

    def handle(self, action, now, options):
        if action == "chat":
            name, text = str(options.get("name") or "Guest"), str(options.get("text") or "")
            voter = str(options.get("voter") or name)
            self.inbox.append((now, voter, name, text))
            self.inbox = [m for m in self.inbox if now - m[0] < max(self.lookback, 10)][-400:]
            if self.fade.on:
                self._take_inbox(now)
        elif action == "reset":
            self.people.clear()
            self.inbox.clear()
            self._regroup(now)
        elif action == "add":
            place = str(options.get("place") or options.get("text") or "")
            name = str(options.get("name") or "")          # added by hand: no name in the bubble
            self.inbox.append((now, f"hand:{len(self.people)}:{name}", name, place))   # one pin per press
            self._take_inbox(now)

    def _take_inbox(self, now, lookback=False):
        if self.places is None:
            return                                 # still loading: the messages wait in the inbox
        changed = False
        for t, voter, name, text in self.inbox:
            if lookback and now - t > self.lookback:
                continue
            found = self.places.find(text)
            if found is None:
                continue
            old = self.people.get(voter)
            if old and old["place"]["name"] == found["name"] and old["place"]["country"] == found["country"]:
                continue
            self.people[voter] = {"name": name, "place": found, "t": now}
            self.newest = (name, found, now)
            changed = True
        self.inbox.clear()
        if changed:
            self._regroup(now)

    def _regroup(self, now):
        groups = {}
        for voter, person in self.people.items():
            p = person["place"]
            key = (p["name"], p["country"])
            g = groups.setdefault(key, {"place": p, "names": [], "t": person["t"], "count": 0})
            g["names"].append(person["name"])
            g["count"] += 1
            g["t"] = min(g["t"], person["t"])
            g["last"] = max(g.get("last", 0), person["t"])
        with self._lock:
            self.groups = sorted(groups.values(), key=lambda g: (-g["count"], g["t"]))
            self._version += 1
        missing = {k[1] for k in groups} - set(self._countries)
        if missing and self._base is not None:     # prepare the lighter countries before they show
            threading.Thread(target=lambda: [self._country_sprite(c) for c in sorted(missing)],
                             daemon=True).start()

    def summary(self) -> dict:
        with self._lock:
            groups = list(self.groups)
        return {"on": self.fade.on, "people": len(self.people), "places": len(groups),
                "top": [{"name": g["place"]["name"], "country": g["place"]["country"], "count": g["count"]}
                        for g in groups[:8]],
                "ready": self.places is not None}

    # ---- drawing ----------------------------------------------------------------
    def _pin(self, size):
        """A glowing pin of a given radius (pixels), made once per size."""
        if size not in self._pins:
            r = size
            pad = r * 3
            n = 2 * pad
            img = Image.new("RGBA", (n * SS, n * SS), (0, 0, 0, 0))
            glow = Image.new("L", img.size, 0)
            ImageDraw.Draw(glow).ellipse(((pad - r * 1.6) * SS, (pad - r * 1.6) * SS,
                                          (pad + r * 1.6) * SS, (pad + r * 1.6) * SS), fill=150)
            glow = glow.filter(ImageFilter.GaussianBlur(r * SS * 0.9))
            layer = Image.new("RGBA", img.size, (*self.pin_colour, 0))
            layer.putalpha(glow)
            img = Image.alpha_composite(img, layer)
            d = ImageDraw.Draw(img)
            d.ellipse(((pad - r) * SS, (pad - r) * SS, (pad + r) * SS, (pad + r) * SS),
                      fill=(*self.pin_colour, 255), outline=(255, 255, 255, 255), width=max(2, int(r * 0.28 * SS)))
            self._pins[size] = to_array(img.resize((n, n), Image.LANCZOS))
        return self._pins[size]

    def _label(self, text, count, u):
        key = (text, count)
        if key not in self._labels:
            if len(self._labels) > 200:
                self._labels.clear()
            f1 = font(int(17 * u), "semibold")
            f2 = font(int(15 * u), "bold")
            extra = f"×{count}" if count > 1 else ""
            tw = int(f1.getlength(text) + (f2.getlength(extra) + 8 * u if extra else 0))
            ph, px = int(30 * u), int(11 * u)
            img = Image.new("RGBA", (tw + 2 * px, ph), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle((0, 0, img.width - 1, ph - 1), ph // 2, fill=(*self.colours["deep"], 215))
            d.text((px, ph / 2), text, font=f1, fill=(*self.colours["text"], 255), anchor="lm")
            if extra:
                d.text((img.width - px, ph / 2), extra, font=f2, fill=(*self.pin_colour, 255), anchor="rm")
            self._labels[key] = to_array(img)
        return self._labels[key]

    def _bubble(self, name, place, u):
        key = ("bubble", name, place["name"])
        if key not in self._labels:
            first = name.split()[0] if name.split() else ""
            f1, f2 = font(int(20 * u), "bold"), font(int(17 * u), "medium")
            where = place["name"] if place["kind"] == "country" else f"{place['name']}, {place['countryName']}"
            w1, w2 = f1.getlength(first), f2.getlength(where)
            pad, gap, ph = int(16 * u), int(10 * u) if first else 0, int(44 * u)
            w = int(w1 + gap + w2 + 2 * pad)
            img = Image.new("RGBA", (w, ph + int(10 * u)), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle((0, 0, w - 1, ph - 1), int(12 * u), fill=(255, 255, 255, 245))
            cx = w // 2
            d.polygon([(cx - int(8 * u), ph - 1), (cx + int(8 * u), ph - 1), (cx, ph + int(9 * u))],
                      fill=(255, 255, 255, 245))
            d.text((pad, ph / 2), first, font=f1, fill=(*self.colours["deep"], 255), anchor="lm")
            d.text((pad + w1 + gap, ph / 2), where, font=f2, fill=(*self.colours["primary"], 255), anchor="lm")
            self._labels[key] = to_array(img)
        return self._labels[key]

    def _counter(self, u):
        if self._drawn_version != self._version or self._dynamic is None:
            people, places = len(self.people), len(self.groups)
            big, small = dfont(int(44 * u), 700), font(int(14 * u), "semibold")
            line = "people" if people != 1 else "person"
            sub = f"{line} · {places} place{'s' if places != 1 else ''}"
            img = Image.new("RGBA", (int(220 * u), int(90 * u)), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.text((img.width, int(30 * u)), str(people), font=big, fill=(*self.colours["text"], 255), anchor="rm")
            d.text((img.width, int(66 * u)), sub.upper(), font=small,
                   fill=(*mix(self.colours["text"], self.colours["accent"], 0.5), 255), anchor="rm")
            self._dynamic = to_array(img)
            self._drawn_version = self._version
        return self._dynamic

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
        if level >= 0.998:
            return shaded
        return cv2.addWeighted(frame, 1 - level, shaded, level, 0)

    def render(self, frame, now):
        level = self.fade.value(now)
        if self._base is None:
            return frame                            # map still loading (first second after start)
        if self.places is not None and self.inbox and self.fade.on:
            self._take_inbox(now)
        sprite, solid = self._base
        w, h, header, map_h, m, u = self._card
        right = int(self.W * 0.035)
        card_left = self.W - right - w

        # 1. Move the camera picture left and darken towards the map (like slides).
        shift = int(max(0.0, self.W / 2 - card_left / 2) * self.camera_shift * level)
        if shift > 0:
            moved = np.empty_like(frame)
            moved[:, :self.W - shift] = frame[:, shift:]
            moved[:, self.W - shift:] = frame[:, self.W - 1:self.W]
            frame = moved
        if self.shade > 0:
            frame = self._shade_frame(frame, card_left, level)

        # 2. The card slides in from the right.
        p_in = ease_out_cubic(level)
        offset = (1 - p_in) * (w * 0.45 + 80)
        opacity = min(1.0, level * 1.5)
        x0 = card_left + offset
        y0 = (self.H - h) // 2
        if opacity >= 0.998:
            blend_card(frame, sprite, x0 - m, y0 - m, solid)
        else:
            blend(frame, sprite, x0 - m, y0 - m, opacity)

        with self._lock:
            groups = list(self.groups)
        # 3. Countries where people are, a little lighter.
        for code in sorted({g["place"]["country"] for g in groups}):
            c = self._countries.get(code)          # made in the background (see _regroup)
            if c is not None:
                first = min(g["t"] for g in groups if g["place"]["country"] == code)
                blend(frame, c[0], x0 + c[1], y0 + header + c[2],
                      opacity * 0.9 * ease_out_cubic((now - first) / 0.8))

        # 4. Counter in the header.
        counter = self._counter(u)
        blend(frame, counter, x0 + w - int(30 * u) - counter.shape[1], y0 + int(24 * u), opacity)

        # 5. Pins: small ones first, so big groups sit on top.
        placed = []
        for g in sorted(groups, key=lambda g: g["count"]):
            px, py = self._xy(g["place"]["lat"], g["place"]["lon"])
            if not (0 <= px <= w and header <= py <= h):
                continue
            r = max(4, int(round(7 * u * (1 + 0.32 * math.log2(g["count"])))))
            age = now - g["t"]
            grow = ease_out_back(age / POP, 2.2) if age < POP else 1.0
            pin = self._pin(r)
            if age < RIPPLE:                         # a ring that spreads out once
                t = age / RIPPLE
                rr = int(r * (1.2 + 3.2 * ease_out_cubic(t)))
                ring = np.zeros((2 * rr + 6, 2 * rr + 6, 4), np.uint8)
                cv2.circle(ring, (rr + 3, rr + 3), rr, (*self.pin_colour, 255), max(2, int(2 * u)), cv2.LINE_AA)
                blend(frame, ring, x0 + px - rr - 3, y0 + py - rr - 3, opacity * (1 - t))
            drop = (1 - ease_out_cubic(min(1.0, age / POP))) * 40 * u
            if grow < 0.999:
                size = max(1, int(pin.shape[0] * max(grow, 0.05)))
                pin = cv2.resize(pin, (size, size), interpolation=cv2.INTER_LINEAR)
            ph = pin.shape[0]
            blend(frame, pin, x0 + px - ph / 2, y0 + py - ph / 2 - drop, opacity * min(1.0, age / 0.15))
            placed.append((g, px, py, r))

        # 6. Names of the biggest places (skipped where they would overlap).
        boxes = []
        for g, px, py, r in sorted(placed, key=lambda e: (-e[0]["count"], e[0]["t"]))[:self.labels]:
            if now - g["t"] < POP * 0.8:
                continue
            lab = self._label(g["place"]["name"], g["count"], u)
            lh, lw = lab.shape[:2]
            lx = px + r + 6 * u
            if lx + lw > w - 8 * u:
                lx = px - r - 6 * u - lw
            ly = py - lh / 2
            box = (lx, ly, lx + lw, ly + lh)
            if any(not (box[2] < b[0] or box[0] > b[2] or box[3] < b[1] or box[1] > b[3]) for b in boxes) \
                    or ly < header + 4 or ly + lh > h - 4:
                continue
            boxes.append(box)
            blend(frame, lab, x0 + lx, y0 + ly, opacity * ease_out_cubic((now - g["t"] - POP * 0.8) / 0.4))

        # 7. Bubble with the newest person's name.
        if self.newest is not None:
            name, place, t = self.newest
            age = now - t
            if age > BUBBLE:
                self.newest = None
            else:
                px, py = self._xy(place["lat"], place["lon"])
                b = self._bubble(name, place, u)
                bh, bw = b.shape[:2]
                appear = ease_out_back(min(1.0, (age - 0.15) / 0.4), 1.6) if age > 0.15 else 0.0
                fade_out = min(1.0, (BUBBLE - age) / 0.5)
                bx = min(max(px - bw / 2, 8 * u), w - bw - 8 * u)
                by = py - bh - 14 * u - (1 - appear) * 10 * u
                if by < header:
                    by = py + 18 * u
                blend(frame, b, x0 + bx, y0 + by, opacity * min(appear, 1.0) * fade_out)
        return frame
