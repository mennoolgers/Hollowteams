"""Live map: "Where are you calling from?" People type their city or country in the Teams or
Zoom chat, and a pin drops on the map for every person.

Three maps: Europe, the whole world, or the Netherlands (towns and villages).

Web addresses (Stream Deck):
  /effect/map                       show / hide the map
  /effect/map?area=world            show it with the world map (also europe, netherlands)
  /effect/map/area?name=netherlands show that map (press again to hide it)
  /effect/map/reset                 remove all pins
  /effect/map/add?name=Ana&place=Lyon     add a person by hand (also handy for testing)

Chat messages arrive through the 'chat' action. Answers typed shortly before you show the
map also count (people often answer while you are still asking), see 'lookback_seconds'.
One pin per person: if someone writes another place, their pin moves.

Map: Natural Earth (public domain). Places: GeoNames (CC BY 4.0), see assets/.
"""
import json
import math
import threading

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from effects._glass import accent_of, draw_label, glass_frame
from effects.preshow import dfont, tracked
from fx import (HERE, Effect, blend, blend_card, ease_in_out_cubic, ease_out_back, ease_out_cubic,
                font, mix, rgb, to_array)
from mapproj import to_map

AREAS = {"europe": "Europe", "world": "World", "netherlands": "Netherlands"}
ALIASES = {"eu": "europe", "europa": "europe", "wereld": "world", "earth": "world", "nl": "netherlands",
           "nederland": "netherlands", "holland": "netherlands", "the netherlands": "netherlands"}
EUROPE_BOX = (-24.0, 34.0, 42.0, 71.5)      # the world map prefers European places with the same name
LABEL_AT = {"Noord-Holland": [405, 385], "Flevoland": [600, 410]}
SS = 2                       # draw the map twice as big, then shrink: smooth coastlines
POP = 0.55                   # seconds for a pin to drop in
RIPPLE = 1.4                 # seconds for the ring around a new pin
BUBBLE = 5.0                 # seconds the "Ana · Lyon" bubble stays
SWITCH = 0.7                 # seconds to change from one map to another


def area_name(value, default="europe"):
    value = str(value or "").strip().lower()
    value = ALIASES.get(value, value)
    return value if value in AREAS else default


class Area:
    """One map (Europe, world, Netherlands): its outline, its card and where places sit on it."""

    def __init__(self, fx, name):
        self.name = name
        self.data = json.loads((HERE / "assets" / f"map_{name}.json").read_text())
        self.view = tuple(self.data["view"])
        self.provinces = self.data.get("provinces", [])
        for prov in self.provinces:            # the label sits on land, away from the IJsselmeer
            if prov["name"] in LABEL_AT and prov.get("label"):
                prov["label"] = LABEL_AT[prov["name"]]
        self.countries = {}                   # code -> lighter country sprite (or None)
        fx_w, fx_h = fx.W, fx.H
        u = fx_h * fx.size / 950
        header = int(152 * u)
        aspect = self.data["width"] / self.data["height"]
        map_h = fx_h * fx.size - header
        map_w = map_h * aspect
        widest = fx_w * (0.62 if aspect > 1.4 else 0.52)
        if map_w > widest:
            map_w, map_h = widest, widest / aspect
        self.w, self.map_h, self.header, self.u = int(map_w), int(map_h), header, u
        self.h = header + self.map_h
        self.m = int(fx_h * 0.05)             # room for the shadow
        self.base = fx._build_card(self)

    def xy(self, lat, lon):
        x, y = to_map(lon, lat, self.data["projection"])
        f = self.w / self.data["width"]
        return x * f, y * f + self.header

    def region_of(self, place):
        """Code for the lighter shape behind a pin: the province (Netherlands map) or the country."""
        if not self.provinces:
            return place["country"]
        x, y = to_map(place["lon"], place["lat"], self.data["projection"])
        for prov in self.provinces:
            for ring in prov["rings"]:
                if cv2.pointPolygonTest(np.array(ring, np.float32), (float(x), float(y)), False) >= 0:
                    return "prov:" + prov["name"]
        return None

    def on_map(self, place):
        px, py = self.xy(place["lat"], place["lon"])
        return 0 <= px <= self.w and self.header <= py <= self.h, px, py


class Map(Effect):
    # what carries over when the Settings page changes this effect's settings
    keep_on_reload = ("area", "people", "inbox", "newest")
    title = "Map"
    kind = "toggle"
    layer = 22               # like slides: beside you, below timer / poll

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.fade.seconds_in = self.cfg.get("fade_in", 0.7)
        self.fade.seconds_out = self.cfg.get("fade_out", 0.55)
        self.label = str(self.cfg.get("label", "Live map")).upper()
        self.lookback = float(self.cfg.get("lookback_seconds", 180))
        self.size = float(self.cfg.get("size", 0.88))           # card height, part of the picture
        self.shade = float(self.cfg.get("shade", 0.75))
        self.camera_shift = float(self.cfg.get("camera_shift", 0.7))
        self.labels = int(self.cfg.get("labels", 8))            # place names written on the map
        self.pin_colour = rgb(self.cfg.get("pin_colour", "#FFC861"))
        self.glass = accent_of(self.cfg)               # the glass look (poll card) accent
        self.land = rgb(self.cfg.get("land_colour", "#1F4772"))
        self.sea = rgb(self.cfg.get("sea_colour", "#081C33"))

        self.area = area_name(self.cfg.get("area"), "europe")
        self.areas = {}                     # name -> Area, made in the background
        self.switch = None                  # (old area, time) while changing maps
        self.places = None                  # loaded in the background (takes a moment)
        self.inbox = []                     # recent chat messages: (time, voter, name, text)
        self.people = {}                    # voter -> {"name", "text", "place", "t"}
        self.groups = []                    # pins: one per place, biggest first
        self.newest = None                  # (name, place, time) for the bubble
        self._version = 0                   # goes up when the pins change
        self._counters = {}
        self._pins, self._labels = {}, {}
        self._lock = threading.Lock()
        self._full_shade = None
        self.problem = None
        threading.Thread(target=self._load, daemon=True).start()

    # ---- texts (each map can have its own) -----------------------------------------
    def _text(self, key, area, default):
        """e.g. prompt_netherlands, else prompt (the Netherlands map has its own default prompt)."""
        if self.cfg.get(f"{key}_{area}"):
            return str(self.cfg[f"{key}_{area}"])
        if key == "prompt" and area == "netherlands":
            return default
        return str(self.cfg.get(key) or default)

    # ---- loading -------------------------------------------------------------
    def _load(self):
        try:
            self._area(self.area)
            from places import Places
            self.places = Places()
            for name in AREAS:              # the other maps, ready for a quick switch
                self._area(name)
        except Exception as err:  # noqa: BLE001
            self.problem = f"Map: could not load the map ({err})."
            print(self.problem, flush=True)

    def _area(self, name):
        if name not in self.areas:
            self.areas[name] = Area(self, name)
        return self.areas[name]

    def _build_card(self, a):
        """The card: header with the question, the map below. Drawn once per map."""
        w, h, header, u, m = a.w, a.h, a.header, a.u, a.m
        ug = self.H / 720                              # the glass look of the poll card
        radius = int(24 * ug)
        glass, gm = glass_frame(w, h, ug, self.colours["deep"], self.glass, wave=False)
        img = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
        img.alpha_composite(glass, (m - gm, m - gm)) if gm <= m else img.alpha_composite(glass.crop((gm - m, gm - m, gm - m + img.width, gm - m + img.height)))

        card = Image.new("RGBA", (w, h), (*mix(self.colours["deep"], self.glass, 0.1), 255))
        card.paste(self._draw_map(a), (0, header))
        d = ImageDraw.Draw(card)
        fade = Image.new("L", (1, int(46 * u)))         # soft fade from the header into the map
        fade.putdata([int(255 * (1 - i / fade.height) ** 1.6) for i in range(fade.height)])
        band = Image.new("RGBA", (w, fade.height), (*mix(self.colours["deep"], self.glass, 0.1), 255))
        band.putalpha(fade.resize((w, fade.height)))
        card.alpha_composite(band, (0, header))

        pad = int(34 * u)
        left = pad - int(16 * u)
        room = w - left - int(30 * u) - int(150 * u)      # leave space for the counter
        heading = self._text("title", a.name, "Where are you calling from?")
        size = 40
        while size > 24 and dfont(int(size * u), 700).getlength(heading) > room:
            size -= 2
        prompt_default = "Type your town or village in the chat" if a.name == "netherlands" \
            else "Type your city or country in the chat"
        prompt = self._text("prompt", a.name, prompt_default)
        credit = "Map: Natural Earth · Places: GeoNames"
        f_credit = font(int(12 * u), "medium")
        psize = 20
        while psize > 14 and font(int(psize * u), "medium").getlength(prompt) > room:
            psize -= 1
        draw_label(d, left, int(34 * u), self.label, ug, self.glass)
        d.text((left, int(74 * u)), heading, font=dfont(int(size * u), 700),
               fill=(*self.colours["text"], 255), anchor="lm")
        d.text((left, int(116 * u)), prompt, font=font(int(psize * u), "medium"),
               fill=(*mix(self.colours["text"], self.colours["accent"], 0.45), 255), anchor="lm")
        cw, ch = int(f_credit.getlength(credit) + 20 * u), int(22 * u)       # credit: bottom right
        cx, cy = w - cw - int(12 * u), h - ch - int(12 * u)
        d.rounded_rectangle((cx, cy, cx + cw, cy + ch), ch // 2, fill=(*self.colours["deep"], 170))
        d.text((cx + cw / 2, cy + ch / 2), credit, font=f_credit, fill=(*self.colours["accent"], 200), anchor="mm")
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius, fill=255)
        img.paste(card, (m, m), mask)
        ImageDraw.Draw(img).rounded_rectangle((m, m, m + w - 1, m + h - 1), radius,
                                              outline=(*self.glass, 235), width=max(2, int(2.2 * ug)))
        return to_array(img), (m + radius, m + radius, m + w - radius, m + h - radius)

    def _draw_map(self, a):
        w, h, data = a.w, a.map_h, a.data
        k = w * SS / data["width"]
        sea = Image.new("RGB", (w * SS, h * SS), self.sea)
        glow = Image.new("L", (64, 64), 0)               # a lighter sea in the middle
        ImageDraw.Draw(glow).ellipse((4, 6, 60, 62), fill=70)
        glow = glow.filter(ImageFilter.GaussianBlur(10)).resize(sea.size)
        sea.paste(Image.new("RGB", sea.size, mix(self.sea, self.colours["accent"], 0.22)), (0, 0), glow)
        d = ImageDraw.Draw(sea)
        border = mix(self.land, self.colours["accent"], 0.45)
        dim = mix(self.land, self.sea, 0.45)
        line_w = SS if a.name != "world" else max(1, SS // 2)
        for country in data["countries"]:
            for ring in country["rings"]:
                d.polygon([(x * k, y * k) for x, y in ring], fill=dim if country.get("dim") else self.land)
        tones = (0.0, 0.07, 0.14, 0.04)               # provinces: soft alternating shades of land
        for i, prov in enumerate(a.provinces):
            for ring in prov["rings"]:
                d.polygon([(x * k, y * k) for x, y in ring], fill=mix(self.land, self.colours["accent"], tones[i % 4]))
        for prov in a.provinces:
            for ring in prov["rings"]:
                d.line([(x * k, y * k) for x, y in ring + ring[:1]],
                       fill=mix(self.land, self.colours["accent"], 0.5), width=max(1, SS * 3 // 4), joint="curve")
        for lake in data.get("lakes", []):
            d.polygon([(x * k, y * k) for x, y in lake], fill=mix(self.sea, self.colours["accent"], 0.1))
        for country in data["countries"]:
            colour = mix(dim, self.colours["accent"], 0.25) if country.get("dim") else border
            for line in country.get("lines") or [r + r[:1] for r in country["rings"]]:
                d.line([(x * k, y * k) for x, y in line], fill=colour, width=line_w)
        for lake in data.get("lakes", []):
            d.line([(x * k, y * k) for x, y in lake + lake[:1]], fill=border, width=line_w)
        img = sea.resize((w, h), Image.LANCZOS).convert("RGBA")
        a.names = []                                      # province names: drawn on top of the lit shapes
        for prov in a.provinces:
            if prov.get("label"):
                f = font(max(9, int(12 * a.u)), "semibold")
                text, spacing = prov["name"].upper(), 1.8 * a.u
                tw = int(sum(f.getlength(ch) + spacing for ch in text)) + 4
                th = int(f.size * 1.6)
                tag = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
                tracked(ImageDraw.Draw(tag), (2, th / 2), text, f,
                        (*mix(self.land, self.colours["text"], 0.62), 255), spacing, "l")
                a.names.append((to_array(tag), prov["label"][0] * k / SS - tw / 2, prov["label"][1] * k / SS - th / 2))
        return img

    def _country_sprite(self, a, code):
        """A lighter version of one country, shown once someone from there joins."""
        if code in a.countries:
            return a.countries[code]
        k = a.w * SS / a.data["width"]
        if code.startswith("prov:"):
            found = [p for p in a.provinces if p["name"] == code[5:]]
        else:
            found = [c for c in a.data["countries"] if c.get("c") == code]
        rings = [r for c in found for r in c["rings"]]
        sprite = None
        if rings:
            xs = [x * k for r in rings for x, _y in r]
            ys = [y * k for r in rings for _x, y in r]
            x0, y0 = max(0, int(min(xs)) - 4), max(0, int(min(ys)) - 4)
            x1, y1 = min(a.w * SS, int(max(xs)) + 4), min(a.map_h * SS, int(max(ys)) + 4)
            if x1 > x0 and y1 > y0:
                img = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
                d = ImageDraw.Draw(img)
                fill = (*mix(self.land, self.colours["accent"], 0.35), 255)
                line = (*mix(self.land, self.colours["accent"], 0.8), 255)
                for r in rings:
                    d.polygon([(x * k - x0, y * k - y0) for x, y in r], fill=fill)
                for lake in a.data.get("lakes", []):          # lakes stay water
                    d.polygon([(x * k - x0, y * k - y0) for x, y in lake], fill=(0, 0, 0, 0))
                for c in found:
                    for pts in c.get("lines") or [r + r[:1] for r in c["rings"]]:
                        d.line([(x * k - x0, y * k - y0) for x, y in pts], fill=line, width=SS)
                size = (max(1, img.width // SS), max(1, img.height // SS))
                sprite = (to_array(img.resize(size, Image.LANCZOS)), x0 // SS, y0 // SS)
        a.countries[code] = sprite
        return sprite

    # ---- controls -------------------------------------------------------------
    def press(self, now, options):
        if options.get("area"):
            self._set_area(options["area"], now)
        super().press(now, options)

    def set(self, on, now, options=None):
        was_on = self.fade.on
        if on and options and options.get("area"):
            self._set_area(options["area"], now)
        super().set(on, now, options)
        if on and not was_on:
            self._take_inbox(now, lookback=True)

    def _set_area(self, value, now):
        new = area_name(value, self.area)
        if new == self.area:
            return
        if self.fade.visible(now) and self.area in self.areas:
            self.switch = (self.area, now)          # cross-fade from the old map
        self.area = new
        self._regeocode(now)
        if new not in self.areas:
            threading.Thread(target=self._area, args=(new,), daemon=True).start()

    def handle(self, action, now, options):
        if action == "chat":
            name, text = str(options.get("name") or "Guest"), str(options.get("text") or "")
            voter = str(options.get("voter") or name)
            self.inbox.append((now, voter, name, text))
            self.inbox = [m for m in self.inbox if now - m[0] < max(self.lookback, 10)][-400:]
            if self.fade.on:
                self._take_inbox(now)
        elif action == "area":                     # Stream Deck key: this map, shown (again: hidden)
            new = area_name(options.get("name") or options.get("area"), self.area)
            if self.fade.on and new == self.area:
                self.set(False, now)
            else:
                self._set_area(new, now)
                if not self.fade.on:
                    self.set(True, now, {})
        elif action == "choose":                   # the window's Europe / World / Netherlands switch
            self._set_area(options.get("name") or options.get("area"), now)
        elif action == "reset":
            self.people.clear()
            self.inbox.clear()
            self.newest = None
            self._regroup(now)
        elif action == "add":
            place = str(options.get("place") or options.get("text") or "")
            name = str(options.get("name") or "")          # added by hand: no name in the bubble
            self.inbox.append((now, f"hand:{len(self.people)}:{name}", name, place))   # one pin per press
            self._take_inbox(now)

    def after_reload(self, now):
        self._regroup(now)

    def _find(self, text):
        if self.area == "world":
            return self.places.find(text, home=EUROPE_BOX)
        view = tuple(json.loads((HERE / "assets" / f"map_{self.area}.json").read_text())["view"]) \
            if self.area not in self.areas else self.areas[self.area].view
        return self.places.find(text, box=view, home=EUROPE_BOX)

    def _take_inbox(self, now, lookback=False):
        if self.places is None:
            return                                 # still loading: the messages wait in the inbox
        changed = False
        for t, voter, name, text in self.inbox:
            if lookback and now - t > self.lookback:
                continue
            found = self._find(text)
            if found is None:
                continue
            old = self.people.get(voter)
            if old and old["place"]["name"] == found["name"] and old["place"]["country"] == found["country"]:
                continue
            self.people[voter] = {"name": name, "text": text, "place": found, "t": now}
            self.newest = (name, found, now)
            changed = True
        self.inbox.clear()
        if changed:
            self._regroup(now)

    def _regeocode(self, now):
        """Another map: look up everyone's answer again ("Bergen" is in Norway on the Europe map,
        in Noord-Holland on the Netherlands map)."""
        if self.places is None or not self.people:
            return
        for person in self.people.values():
            found = self._find(person["text"])
            if found is not None:
                person["place"] = found
        self._regroup(now)

    def _regroup(self, now):
        groups = {}
        for person in self.people.values():
            p = person["place"]
            g = groups.setdefault((p["name"], p["country"]),
                                  {"place": p, "names": [], "t": person["t"], "count": 0})
            g["names"].append(person["name"])
            g["count"] += 1
            g["t"] = min(g["t"], person["t"])
        with self._lock:
            self.groups = sorted(groups.values(), key=lambda g: (-g["count"], g["t"]))
            self._version += 1
        a = self.areas.get(self.area)
        if a is not None:
            missing = {a.region_of(g["place"]) for g in groups.values()} - set(a.countries) - {None}
            if missing:                            # prepare the lighter countries before they show
                threading.Thread(target=lambda: [self._country_sprite(a, c) for c in sorted(missing)],
                                 daemon=True).start()

    def summary(self) -> dict:
        with self._lock:
            groups = list(self.groups)
        a = self.areas.get(self.area)
        outside = sum(g["count"] for g in groups if a is not None and not a.on_map(g["place"])[0])
        return {"on": self.fade.on, "area": self.area, "areas": [{"name": k, "title": v} for k, v in AREAS.items()],
                "people": len(self.people), "places": len(groups), "outside": outside,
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
        key = ("bubble", name, place["name"], place["country"])
        if key not in self._labels:
            first = name.split()[0] if name.split() else ""
            f1, f2 = font(int(20 * u), "bold"), font(int(17 * u), "medium")
            where = place["name"] if place["kind"] == "country" or self.area == "netherlands" and \
                place["country"] == "NL" else f"{place['name']}, {place['countryName']}"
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

    def _counter(self, a, groups):
        outside = sum(g["count"] for g in groups if not a.on_map(g["place"])[0])
        key = (a.name, self._version)
        if key not in self._counters:
            if len(self._counters) > 6:
                self._counters.clear()
            u = a.u
            people, places = len(self.people), len(groups)
            big, small = dfont(int(44 * u), 700), font(int(14 * u), "semibold")
            sub = f"{'people' if people != 1 else 'person'} · {places} place{'s' if places != 1 else ''}"
            img = Image.new("RGBA", (int(260 * u), int(100 * u)), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.text((img.width, int(30 * u)), str(people), font=big, fill=(*self.colours["text"], 255), anchor="rm")
            d.text((img.width, int(66 * u)), sub.upper(), font=small,
                   fill=(*mix(self.colours["text"], self.colours["accent"], 0.5), 255), anchor="rm")
            if outside:
                d.text((img.width, int(88 * u)), f"+{outside} OUTSIDE THIS MAP", font=font(int(12 * u), "semibold"),
                       fill=(*self.pin_colour, 230), anchor="rm")
            self._counters[key] = to_array(img)
        return self._counters[key]

    def _shade_frame(self, frame, card_left, level):
        card_left = int(card_left) // 8 * 8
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

    def _left(self, a):
        return self.W - int(self.W * 0.035) - a.w

    def render(self, frame, now):
        level = self.fade.value(now)
        a = self.areas.get(self.area)
        old = None
        if self.switch is not None:
            old = self.areas.get(self.switch[0])
            if a is None:                           # new map still being drawn: keep the old one
                a, p = old, 0.0
            else:
                p = (now - self.switch[1]) / SWITCH
                if p >= 1 or old is None:
                    self.switch, old = None, None
        if a is None:
            return frame                            # map still loading (first second after start)
        if self.places is not None and self.inbox and self.fade.on:
            self._take_inbox(now)

        # 1. Move the camera picture left and darken towards the map (like slides).
        card_left = self._left(a)
        if old is not None and old is not a:
            card_left = self._left(old) + (card_left - self._left(old)) * ease_in_out_cubic(p)
        shift = int(max(0.0, self.W / 2 - card_left / 2) * self.camera_shift * level)
        if shift > 0:
            moved = np.empty_like(frame)
            moved[:, :self.W - shift] = frame[:, shift:]
            moved[:, self.W - shift:] = frame[:, self.W - 1:self.W]
            frame = moved
        if self.shade > 0:
            frame = self._shade_frame(frame, card_left, level)

        # 2. The card slides in from the right; when changing maps, the old one fades out first.
        p_in = ease_out_cubic(level)
        opacity = min(1.0, level * 1.5)
        if old is not None and old is not a:
            if p < 0.5:
                self._draw_card(frame, old, now, opacity * (1 - ease_in_out_cubic(p * 2)), 0)
            else:
                self._draw_card(frame, a, now, opacity * ease_in_out_cubic(p * 2 - 1), 0)
        else:
            self._draw_card(frame, a, now, opacity, (1 - p_in) * (a.w * 0.45 + 80))
        return frame

    def _draw_card(self, frame, a, now, opacity, offset):
        if opacity <= 0.002:
            return
        sprite, solid = a.base
        w, h, header, m, u = a.w, a.h, a.header, a.m, a.u
        x0 = self._left(a) + offset
        y0 = (self.H - h) // 2
        if opacity >= 0.998:
            blend_card(frame, sprite, x0 - m, y0 - m, solid)
        else:
            blend(frame, sprite, x0 - m, y0 - m, opacity)

        with self._lock:
            groups = list(self.groups)
        # Countries (or provinces on the Netherlands map) where people are, a little lighter.
        regions = {}
        for g in groups:
            if "region" not in g or g["region"][0] != a.name:
                g["region"] = (a.name, a.region_of(g["place"]))
            code = g["region"][1]
            if code is not None:
                regions[code] = min(regions.get(code, g["t"]), g["t"])
        for code, first in sorted(regions.items()):
            c = a.countries.get(code)               # made in the background (see _regroup)
            if c is not None:
                blend(frame, c[0], x0 + c[1], y0 + header + c[2],
                      opacity * 0.9 * ease_out_cubic((now - first) / 0.8))

        for tag, tx, ty in getattr(a, "names", []):
            blend(frame, tag, x0 + tx, y0 + header + ty, opacity)

        counter = self._counter(a, groups)
        blend(frame, counter, x0 + w - int(30 * u) - counter.shape[1], y0 + int(24 * u), opacity)

        # Pins: small ones first, so big groups sit on top.
        placed = []
        base_r = 7 if a.name != "world" else 5.5
        for g in sorted(groups, key=lambda g: g["count"]):
            visible, px, py = a.on_map(g["place"])
            if not visible:
                continue
            r = max(4, int(round(base_r * u * (1 + 0.32 * math.log2(g["count"])))))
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

        # Names of the biggest places (skipped where they would overlap).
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

        # Bubble with the newest person's name.
        if self.newest is not None:
            name, place, t = self.newest
            age = now - t
            if age > BUBBLE:
                self.newest = None
            else:
                visible, px, py = a.on_map(place)
                if visible:
                    b = self._bubble(name, place, u)
                    bh, bw = b.shape[:2]
                    appear = ease_out_back(min(1.0, (age - 0.15) / 0.4), 1.6) if age > 0.15 else 0.0
                    fade_out = min(1.0, (BUBBLE - age) / 0.5)
                    bx = min(max(px - bw / 2, 8 * u), w - bw - 8 * u)
                    by = py - bh - 14 * u - (1 - appear) * 10 * u
                    if by < header:
                        by = py + 18 * u
                    blend(frame, b, x0 + bx, y0 + by, opacity * min(appear, 1.0) * fade_out)
