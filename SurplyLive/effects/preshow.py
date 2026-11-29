"""Pre-show: a full-screen waiting scene before you start, in three styles.

  aurora     soft drifting light over your blurred camera, a countdown ring, "Live soon"
  editorial  a calm magazine layout: big title, countdown, agenda, you behind frosted glass
  ring       you fully blurred, rising specks of light, a glass disc with the countdown

Every style: your logo slowly breathing, "We start in" with a countdown, music (the bars
move with the music), and "We're starting!" at zero. Style and texts can be set per scene
in a timeline, or as defaults in config.yaml (effects > preshow).

Countdown: minutes or a start time:   /effect/preshow?minutes=10   /effect/preshow?at=10:00
Style:                                 /effect/preshow?style=aurora
"""
import math
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from audio import MusicPlayer
from fx import HERE, Effect, blend, font, mix, rgb, scale_sprite, to_array, trim_transparent, wrap_text

PLACEHOLDER_MUSIC = HERE / "assets" / "preshow-loop.wav"
MUSIC_DIR = HERE / "music"
AUDIO_TYPES = (".mp3", ".wav", ".m4a", ".aac", ".aif", ".aiff", ".flac", ".ogg")
STYLES = ("aurora", "editorial", "ring")
TEAL = (79, 179, 169)
RED = (242, 85, 90)
GREEN = (76, 195, 138)


def find_music(setting: str):
    """Which music to play, and a problem to report (or None).

    Empty setting: the first music file in the music folder, else the placeholder loop.
    A name: tried as given, inside the SurplyLive folder and inside the music folder."""
    setting = setting.strip().strip('"').strip("'")
    if not setting:
        found = sorted((p for p in MUSIC_DIR.glob("*") if p.suffix.lower() in AUDIO_TYPES),
                       key=lambda p: p.name.lower()) if MUSIC_DIR.is_dir() else []
        return (found[0] if found else PLACEHOLDER_MUSIC), None
    candidate = Path(setting).expanduser()
    for path in (candidate, HERE / candidate, MUSIC_DIR / candidate, MUSIC_DIR / candidate.name):
        if path.is_file():
            return path, None
    return PLACEHOLDER_MUSIC, (f"Pre-show music '{setting}' was not found (looked in the music folder). "
                               "Playing the placeholder for now.")


def parse_start(at: str):
    """'10:00' or '9:30' -> seconds from now until then (tomorrow if already past)."""
    try:
        hours, minutes = (int(x) for x in str(at).strip().replace(".", ":").split(":")[:2])
    except (TypeError, ValueError):
        return None
    now = datetime.now()
    start = now.replace(hour=hours % 24, minute=minutes % 60, second=0, microsecond=0)
    if start <= now - timedelta(minutes=1):
        start += timedelta(days=1)
    return max(0.0, (start - now).total_seconds())


_display_fonts = {}


def blur_amount(value, default):
    """0 (sharp camera) to 100 (very strong blur); anything else gives the default."""
    try:
        return max(0.0, min(100.0, float(value)))
    except (TypeError, ValueError):
        return default


def dfont(size, weight=600):
    """Space Grotesk (the display font of the SurplyLive design); Inter as a fallback."""
    key = (int(size), weight)
    if key not in _display_fonts:
        try:
            _display_fonts[key] = ImageFont.truetype(str(HERE / "fonts" / f"SpaceGrotesk-{weight}.woff2"), int(size))
        except OSError:
            _display_fonts[key] = font(size, "bold")
    return _display_fonts[key]


def tracked(draw, xy, text, fnt, fill, spacing, anchor="m"):
    """Letter-spaced text; anchor 'm' centres it on x, 'l' starts at x."""
    x, y = xy
    width = sum(fnt.getlength(ch) + spacing for ch in text) - spacing
    if anchor == "m":
        x -= width / 2
    for ch in text:
        draw.text((x, y), ch, font=fnt, fill=fill, anchor="lm")
        x += fnt.getlength(ch) + spacing


def radial_alpha(w, h, power=2.0):
    """0..1, brightest in the middle, fading out to the edges (for soft light and glows)."""
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt(((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2)
    return np.clip(1 - r, 0, 1) ** power


class PreShow(Effect):
    title = "Pre-show"
    kind = "toggle"
    layer = 92            # on top of everything, also above "Back in a moment"

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.fade.seconds_in = self.cfg.get("fade_in", 1.0)
        self.fade.seconds_out = self.cfg.get("fade_out", 1.2)
        self.u = self.H / 720.0                       # the designs are drawn for 1280 x 720
        style = str(self.cfg.get("style", "ring")).lower()
        agenda = self.cfg.get("agenda") or []
        self.defaults = {
            "style": style if style in STYLES else "ring",
            "minutes": float(self.cfg.get("minutes", 5)),
            "label": str(self.cfg.get("title", "We start in")),
            "event": str(self.cfg.get("event", "") or ""),
            "tagline": str(self.cfg.get("tagline", "") or self.cfg.get("subtitle", "") or ""),
            "details": str(self.cfg.get("details", "") or ""),
            "presenter": str(self.cfg.get("presenter", "") or ""),
            "time_slot": str(self.cfg.get("time_slot", "") or ""),
            "agenda": "\n".join(agenda) if isinstance(agenda, list) else str(agenda),
            "end_text": str(self.cfg.get("end_text", "We're starting!")),
            "blur": blur_amount(self.cfg.get("blur"), 60),
        }
        self.opts = dict(self.defaults)
        self.music_path, self.problem = find_music(str(self.cfg.get("music", "") or ""))
        print(f"Pre-show music: {self.music_path}", flush=True)
        self.track = self.music_path.stem.replace("-", " ").replace("_", " ").strip() \
            if self.music_path != PLACEHOLDER_MUSIC else "SurplyLive intro"
        self.outputs = self.cfg.get("outputs") or [{"device": "default", "volume": 0.4}]
        self.music_on = bool(self.cfg.get("play_music", True))
        self.player = MusicPlayer()
        if self.music_on and self.music_path.exists():
            self.player.preload(self.music_path)
        self.logo_img = self._load_logo()
        self.end_wall, self.total = None, 1.0
        self.previous, self.switch_t = None, None      # the look we cross-fade from
        self.timing = None                             # the start time / length the countdown uses
        self.layers, self._building = {}, set()
        self._digits, self._logos = {}, {}
        c = self.colours
        self.deep = np.empty((self.H, self.W, 3), np.uint8)
        self.deep[:] = c["deep"]
        self._prepare_shared()
        self._build_async(self.opts)                  # the default look is ready before you need it

    # ---- shared pieces, made once ------------------------------------------------------
    def _load_logo(self):
        path = HERE / str(self.cfg.get("logo", "assets/logo.png"))
        if not path.exists():
            path = HERE / "assets" / "logo-placeholder.png"
        return trim_transparent(Image.open(path))

    def _prepare_shared(self):
        u, W, H = self.u, self.W, self.H
        # darker towards the edges (multiplied over the picture)
        v = radial_alpha(int(W * 1.5), int(H * 1.5), 1.0)[int(H * 0.25):int(H * 0.25) + H, int(W * 0.25):int(W * 0.25) + W]
        self.vignette_soft = np.repeat((255 * (0.28 + 0.72 * v))[..., None], 3, axis=2).astype(np.uint8)
        self.vignette_strong = np.repeat((255 * (0.12 + 0.88 * v ** 1.4))[..., None], 3, axis=2).astype(np.uint8)
        # aurora light, at a quarter of the size (it is soft anyway), added over the picture
        q = 4
        self.aur_q = q
        self.aur_a = (radial_alpha(int(760 * u / q), int(620 * u / q), 1.6)[..., None] * np.array(self.colours["accent"]) * 0.55)
        self.aur_b = (radial_alpha(int(820 * u / q), int(680 * u / q), 1.6)[..., None] * np.array(TEAL) * 0.45)
        # a soft glowing dot (specks, the spark on the ring)
        g = int(18 * u) | 1
        glow = radial_alpha(g, g, 2.2)
        dot = np.zeros((g, g, 4), np.uint8)
        dot[..., :3] = mix(self.colours["accent"], (255, 255, 255), 0.5)
        dot[..., 3] = (glow * 255).astype(np.uint8)
        self.glow_dot = dot
        rng = np.random.default_rng(3)
        self.specks = [(rng.uniform(0, W), rng.uniform(10, 16), rng.uniform(0, 14), rng.uniform(0.6, 1.0))
                       for _ in range(16)]

    def _logo(self, height):
        """The logo at a height, with a soft glow (cached)."""
        key = int(height)
        if key not in self._logos:
            img = self.logo_img.resize((max(1, round(self.logo_img.width * height / self.logo_img.height)),
                                        int(height)), Image.LANCZOS)
            pad = int(height * 0.45)
            canvas = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
            glow = Image.new("L", canvas.size, 0)
            glow.paste(img.getchannel("A"), (pad, pad))
            glow = glow.filter(ImageFilter.GaussianBlur(pad // 2)).point(lambda v: int(v * 0.6))
            halo = Image.new("RGBA", canvas.size, (*self.colours["accent"], 0))
            halo.putalpha(glow)
            canvas = Image.alpha_composite(canvas, halo)
            canvas.alpha_composite(img, (pad, pad))
            self._logos[key] = to_array(canvas)
        return self._logos[key]

    def _digits_sprite(self, text, size, weight=600):
        key = (text, int(size), weight)
        if key not in self._digits:
            if len(self._digits) > 40:
                self._digits.clear()
            fnt = dfont(size, weight)
            digit_w = max(fnt.getlength(str(n)) for n in range(10))
            widths = [digit_w if ch.isdigit() else fnt.getlength(ch) for ch in text]
            pad = int(size * 0.25)
            w, h = int(sum(widths)) + 2 * pad, int(size * 1.3)
            img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            shadow = Image.new("L", (w, h), 0)
            for target, fill in ((ImageDraw.Draw(shadow), 150), (None, None)):
                if target is None:
                    img_shadow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
                    img_shadow.putalpha(shadow.filter(ImageFilter.GaussianBlur(pad // 2)))
                    img = Image.alpha_composite(img, img_shadow)
                    target, fill = ImageDraw.Draw(img), (*self.colours["text"], 255)
                x = pad
                for ch, cw in zip(text, widths):         # fixed-width digits: no wobble
                    target.text((x + cw / 2, h / 2), ch, font=fnt, fill=fill, anchor="mm")
                    x += cw
            self._digits[key] = to_array(img)
        return self._digits[key]

    # ---- the fixed parts of each style (texts, frames), made when the pre-show starts -------
    def chat_spot(self):
        """Where a chat message fits on this pre-show style without covering its texts:
        (x, y, 'top' or 'bottom' edge, widest card, 'centre' or 'right' (x is then the right edge))
        in pixels, or None when not showing."""
        if not self.fade.on:
            return None
        u, W, H = self.u, self.W, self.H
        style = self.opts.get("style", "ring")
        if style == "aurora":                  # bottom middle, between "Now playing" and your name
            return W / 2, H - 14 * u, "bottom", 600 * u, "centre"
        if style == "editorial":               # under the camera window, on the right
            return 980 * u, 506 * u, "top", 520 * u, "centre"
        return W - 24 * u, H - 18 * u, "bottom", 430 * u, "right"   # glass ring: bottom-right corner

    def _key(self, o):
        return tuple(str(o[k]) for k in ("style", "label", "event", "tagline", "details", "presenter",
                                         "time_slot", "agenda"))

    def _build_async(self, o):
        key = self._key(o)
        if key in self.layers or key in self._building:
            return
        self._building.add(key)

        def work():
            try:
                for height in (72 * self.u, 34 * self.u, 44 * self.u):
                    self._logo(height)
                self.layers[key] = getattr(self, "_build_" + o["style"])(o)
            except Exception:  # noqa: BLE001
                import traceback
                traceback.print_exc()
            finally:
                self._building.discard(key)
        threading.Thread(target=work, daemon=True).start()

    def _canvas(self):
        return Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))

    def _shadowed(self, draw_fn, blur=10, opacity=0.5):
        """Draw with a soft shadow under everything drawn."""
        img = self._canvas()
        mask = Image.new("L", img.size, 0)
        draw_fn(ImageDraw.Draw(mask), shadow=True)
        shade = Image.new("RGBA", img.size, (0, 0, 0, 0))
        shade.putalpha(mask.filter(ImageFilter.GaussianBlur(blur)).point(lambda v: int(v * opacity)))
        img = Image.alpha_composite(img, shade)
        draw_fn(ImageDraw.Draw(img), shadow=False)
        return img

    def _label(self, o, size, spacing):
        img = Image.new("RGBA", (int(self.W * 0.6), int(size * 2.2)), (0, 0, 0, 0))
        tracked(ImageDraw.Draw(img), (img.width / 2, img.height / 2), o["label"].upper(), font(size, "bold"),
                (*mix(self.colours["accent"], (255, 255, 255), 0.25), 255), spacing)
        return to_array(img)

    def _build_aurora(self, o):
        u, W, H, c = self.u, self.W, self.H, self.colours
        soft = (*mix(c["text"], c["accent"], 0.2), 190)

        def draw(d, shadow):
            white = 255 if shadow else (255, 255, 255, 255)
            # top: "LIVE SOON" pill and details
            if not shadow:
                d.rounded_rectangle((48 * u, 40 * u, 210 * u, 76 * u), 18 * u, fill=(255, 255, 255, 22),
                                    outline=(255, 255, 255, 46), width=max(1, int(u)))
            tracked(d, (82 * u, 58 * u), "LIVE SOON", font(13 * u, "semibold"), white, 2.2 * u, anchor="l")
            if o["details"]:
                f = font(14 * u, "regular")
                d.text((W - 48 * u, 58 * u), o["details"], font=f, fill=255 if shadow else (255, 255, 255, 180), anchor="rm")
            # the ring's track
            if not shadow:
                cx, cy, r = W / 2, 392 * u, 106 * u
                d.ellipse((cx - r - 3 * u, cy - r - 3 * u, cx + r + 3 * u, cy + r + 3 * u), fill=(*c["deep"], 140),
                          outline=(255, 255, 255, 30), width=int(6 * u))
            if o["event"]:
                d.text((W / 2, 550 * u), o["event"], font=dfont(34 * u), fill=white, anchor="mm")
            if o["tagline"]:
                d.text((W / 2, 590 * u), o["tagline"], font=font(16 * u, "regular"), fill=255 if shadow else soft, anchor="mm")
            # bottom: now playing card and presenter
            if not shadow:
                d.rounded_rectangle((48 * u, H - 96 * u, 330 * u, H - 40 * u), 14 * u, fill=(255, 255, 255, 18),
                                    outline=(255, 255, 255, 32), width=max(1, int(u)))
                tracked(d, (104 * u, H - 77 * u), "NOW PLAYING", font(11 * u, "bold"),
                        (*mix(c["accent"], (255, 255, 255), 0.3), 255), 1.6 * u, anchor="l")
                d.text((104 * u, H - 57 * u), self.track[:30], font=font(14 * u, "semibold"), fill=(255, 255, 255, 240), anchor="lm")
            if o["presenter"]:
                d.text((W - 48 * u, H - 56 * u), o["presenter"], font=font(14 * u, "regular"),
                       fill=255 if shadow else (255, 255, 255, 160), anchor="rm")

        return {"layer": to_array(self._shadowed(draw, blur=int(8 * u))), "label": self._label(o, 14 * u, 4.5 * u)}

    def _build_editorial(self, o):
        u, W, H, c = self.u, self.W, self.H, self.colours
        # background: deep marine, a soft marine glow, and the window's shadow
        bg = Image.new("RGB", (W, H), c["deep"])
        glow_a = radial_alpha(int(640 * u), int(640 * u), 1.4)
        glow = Image.fromarray(np.dstack([np.full_like(glow_a, v) for v in c["primary"]] + [glow_a * 230]).astype(np.uint8), "RGBA")
        bg = bg.convert("RGBA")
        bg.alpha_composite(glow, (int(-120 * u), int(260 * u)))
        win = (int(736 * u), int(56 * u), int(1224 * u), int(486 * u))
        shadow = Image.new("L", (W, H), 0)
        ImageDraw.Draw(shadow).rounded_rectangle((win[0], win[1] + 26 * u, win[2], win[3] + 26 * u), 22 * u, fill=120)
        shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        shade.putalpha(shadow.filter(ImageFilter.GaussianBlur(int(26 * u))))
        bg = Image.alpha_composite(bg, shade)
        # the window: rounded mask and a darker fade towards the bottom
        ww, wh = win[2] - win[0], win[3] - win[1]
        mask = Image.new("L", (ww, wh), 0)
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, ww - 1, wh - 1), int(22 * u), fill=255)
        fade = np.linspace(0.85, 0.45, wh)[:, None, None] * np.ones((1, ww, 3))
        soft = (*mix(c["text"], c["accent"], 0.15), 200)

        # the left column flows from top to bottom, whatever the title's length
        x = 56 * u
        logo_w = self._logo(34 * u).shape[1] - 2 * int(34 * u * 0.45)
        tf = dfont(70 * u)
        lines = wrap_text(o["event"] or "Welcome", tf, int(630 * u))[:2]
        y_title = 172 * u
        y_tag = y_title + (len(lines) - 1) * 70 * u + 46 * u
        y_label = (y_tag if o["tagline"] else y_tag - 30 * u) + 56 * u
        y_digits = y_label + 66 * u
        y_bar = y_digits + 64 * u
        geo = {"x": x, "logo_cx": x + logo_w / 2, "label": y_label, "digits": y_digits, "bar": y_bar}

        def draw(d, shadow):
            white = 255 if shadow else (255, 255, 255, 255)
            tracked(d, (x + logo_w + 16 * u, 83 * u), ("WORKSHOP" + (" · " + o["details"].upper() if o["details"] else "")),
                    font(13 * u, "bold"), 255 if shadow else (*mix(c["accent"], (255, 255, 255), 0.25), 255), 3 * u, anchor="l")
            for i, line in enumerate(lines):
                d.text((x, y_title + i * 70 * u), line, font=tf, fill=white, anchor="ls")
            if o["tagline"]:
                d.text((x, y_tag), o["tagline"], font=font(19 * u, "regular"), fill=255 if shadow else soft, anchor="ls")
            if o["time_slot"]:
                lx = x + 300 * u
                if not shadow:
                    d.line((lx, y_digits - 30 * u, lx, y_digits + 32 * u), fill=(255, 255, 255, 46), width=max(1, int(u)))
                d.text((lx + 22 * u, y_digits - 14 * u), "Today", font=font(13 * u, "regular"),
                       fill=255 if shadow else (255, 255, 255, 150), anchor="lm")
                d.text((lx + 22 * u, y_digits + 14 * u), o["time_slot"], font=font(20 * u, "semibold"), fill=white, anchor="lm")
            if not shadow:
                d.rounded_rectangle((x, y_bar, x + 520 * u, y_bar + 4 * u), 2 * u, fill=(255, 255, 255, 30))
                # window border and the "getting ready" badge
                d.rounded_rectangle(win, int(22 * u), outline=(255, 255, 255, 42), width=max(1, int(u)))
                name = (o["presenter"] + " is getting ready") if o["presenter"] else "Getting ready"
                bf = font(14 * u, "semibold")
                bw = bf.getlength(name) + 46 * u
                d.rounded_rectangle((win[0] + 18 * u, win[3] - 54 * u, win[0] + 18 * u + bw, win[3] - 18 * u),
                                    18 * u, fill=(*c["deep"], 190))
                d.text((win[0] + 50 * u, win[3] - 36 * u), name, font=bf, fill=(255, 255, 255, 255), anchor="lm")
            items = [a.strip() for a in o["agenda"].splitlines() if a.strip()][:4]
            for i, item in enumerate(items):
                yy = win[3] + 40 * u + i * 30 * u
                d.text((win[0] + 4 * u, yy), f"{i + 1:02d}", font=dfont(15 * u), fill=255 if shadow else (*c["accent"], 255), anchor="lm")
                d.text((win[0] + 40 * u, yy), item[:44], font=font(15 * u, "regular"),
                       fill=255 if shadow else (255, 255, 255, 215), anchor="lm")
            if not shadow:
                d.text((96 * u, H - 48 * u), "Now playing · " + self.track[:34], font=font(13 * u, "regular"),
                       fill=(255, 255, 255, 175), anchor="lm")

        fade8 = (fade * 255).astype(np.uint8)
        deep_part = (np.array(c["deep"], np.float32) * (1 - fade)).astype(np.uint8)
        return {"bg": np.asarray(bg.convert("RGB")).copy(), "win": win, "geo": geo,
                "win_mask": np.asarray(mask), "win_fade8": fade8, "win_deep": deep_part,
                "layer": to_array(self._shadowed(draw, blur=int(8 * u), opacity=0.35)),
                "label": None, "label_img": self._label_left(o, 12 * u, 3 * u)}

    def _label_left(self, o, size, spacing):
        img = Image.new("RGBA", (int(self.W * 0.4), int(size * 2.2)), (0, 0, 0, 0))
        tracked(ImageDraw.Draw(img), (0, img.height / 2), o["label"].upper(), font(size, "bold"),
                (*mix(self.colours["accent"], (255, 255, 255), 0.25), 255), spacing, anchor="l")
        return to_array(img)

    def _build_ring(self, o):
        u, W, H, c = self.u, self.W, self.H, self.colours
        cx, cy, R = W / 2, 330 * u, 200 * u
        size = int(2 * R + 4)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((2, 2, size - 3, size - 3), fill=255)

        def draw(d, shadow):
            white = 255 if shadow else (255, 255, 255, 255)
            if shadow:
                d.ellipse((cx - R, cy - R + 26 * u, cx + R, cy + R + 26 * u), fill=170)   # the disc's shadow
            else:
                d.ellipse((cx - R, cy - R, cx + R, cy + R), outline=(255, 255, 255, 44), width=max(1, int(1.2 * u)))
                d.arc((cx - R + 2 * u, cy - R + 2 * u, cx + R - 2 * u, cy + R - 2 * u), 200, 340,
                      fill=(255, 255, 255, 60), width=max(1, int(1.5 * u)))           # a soft highlight
                r2 = 184 * u
                d.ellipse((cx - r2, cy - r2, cx + r2, cy + r2), outline=(255, 255, 255, 26), width=int(3 * u))
            if o["event"]:
                d.text((W / 2, 620 * u), o["event"], font=dfont(28 * u), fill=white, anchor="mm")
            line = " · ".join(x for x in (o["details"], o["presenter"]) if x) or o["tagline"]
            if line:
                d.text((W / 2, 656 * u), line, font=font(15 * u, "regular"), fill=255 if shadow else (255, 255, 255, 170), anchor="mm")

        return {"layer": to_array(self._shadowed(draw, blur=int(22 * u), opacity=0.45)),
                "disc": (int(cx - size / 2), int(cy - size / 2), np.asarray(mask)),
                "label": self._label(o, 12 * u, 3.6 * u)}

    # ---- controls -------------------------------------------------------------------------
    def _look(self, options):
        """Style and texts from a scene (or the Stream Deck), on top of the defaults."""
        o = dict(self.defaults)
        for k in ("style", "event", "tagline", "details", "presenter", "time_slot", "agenda", "label", "end_text"):
            if k in options:
                o[k] = str(options[k])
        if isinstance(options.get("agenda"), list):
            o["agenda"] = "\n".join(options["agenda"])
        o["style"] = o["style"].lower() if o["style"].lower() in STYLES else self.defaults["style"]
        o["blur"] = blur_amount(options.get("blur"), self.defaults["blur"])
        return o

    def change(self, now, options=None):
        """The pre-show is already showing: switch to another style or texts with a short
        cross-fade. The countdown keeps running (unless a new time or length is given)."""
        options = {k: v for k, v in (options or {}).items() if v not in (None, "")}
        o = self._look(options)
        if self._key(o) != self._key(self.opts):
            self._build_async(o)
            self.previous, self.switch_t = self.opts, None      # start fading once the new look is ready
            self.opts = o
        self.opts["blur"] = o["blur"]                 # the blur changes at once (nothing to redraw)
        timing = (str(options.get("at", "")), str(float(options.get("minutes") or self.defaults["minutes"])))
        if timing != self.timing:                     # a different start time or length: restart it
            self._start_countdown(options)

    def _start_countdown(self, options):
        seconds = parse_start(options["at"]) if options.get("at") else None
        if seconds is None:
            seconds = float(options.get("minutes") or self.defaults["minutes"]) * 60
        self.total = max(1.0, seconds)
        self.end_wall = time.time() + seconds
        self.timing = (str(options.get("at", "")), str(float(options.get("minutes") or self.defaults["minutes"])))

    def handle(self, action, now, options):
        if action == "blur":                                      # /effect/preshow/blur?n=30
            self.opts["blur"] = blur_amount(options.get("n") or options.get("blur"), self.opts.get("blur", 60))
            return
        if action == "style":                                     # /effect/preshow/style?style=aurora
            if self.fade.on:
                self.change(now, options)
            else:
                self.set(True, now, options)

    def set(self, on, now, options=None):
        options = {k: v for k, v in (options or {}).items() if v not in (None, "")}
        if on:
            o = self._look(options)
            self.opts, self.previous = o, None
            self._build_async(o)
            self._start_countdown(options)
            if not self.fade.on and self.music_on and self.music_path.exists():
                self.player.play(self.music_path, self.outputs)
        elif self.fade.on:
            self.player.stop(self.fade.seconds_out + 0.8)
        self.fade.set(on, now)

    def press(self, now, options):
        self.set(not self.fade.on, now, options)

    def clear(self, now):
        self.set(False, now)

    # ---- each frame ---------------------------------------------------------------------------
    def _blurred(self, frame, scale=32, sigma=1.2):
        """The camera, blurred. The numbers per style are the look at blur 60 (the default);
        the 'blur' setting makes it stronger (up to 100) or softer (0 = sharp)."""
        amount = float(self.opts.get("blur", 60))
        if amount < 1:
            return frame.copy()
        f = amount / 60
        scale = max(2, int(round(scale * f)))
        sigma = max(0.3, sigma * min(f, 1.4))
        small = cv2.resize(frame, (max(8, self.W // scale), max(5, self.H // scale)), interpolation=cv2.INTER_AREA)
        return cv2.resize(cv2.GaussianBlur(small, (0, 0), sigma), (self.W, self.H), interpolation=cv2.INTER_CUBIC)

    def _countdown(self):
        remaining = (self.end_wall or time.time()) - time.time()
        if remaining <= 0:
            return None, 1.0
        secs = math.ceil(remaining)
        text = f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}" if secs >= 3600 else f"{secs // 60}:{secs % 60:02d}"
        return text, 1 - remaining / self.total

    def _breathing_logo(self, scene, height, cx, cy, now):
        breath = (math.sin(now * 2 * math.pi / 5.0) + 1) / 2
        logo = scale_sprite(self._logo(height), 0.95 + 0.11 * breath)
        lh, lw = logo.shape[:2]
        blend(scene, logo, cx - lw / 2, cy - lh / 2)

    def _bars(self, scene, x, y_mid, n, width, gap, max_h, now, colour, centred=False):
        """Music bars: they follow the loudness of the music (and idle gently without it)."""
        level = min(1.0, self.player.level() * 5.0)
        u = self.u
        for i in range(n):
            wave = 0.5 + 0.5 * math.sin(now * (5.3 + i * 1.7) + i * 1.3)
            amount = (0.25 + 0.75 * level) * (0.35 + 0.65 * wave) if level > 0.01 else 0.18 + 0.22 * wave
            h = max(3 * u, max_h * amount)
            x0 = int(x + i * (width + gap))
            y0, y1 = (int(y_mid - h / 2), int(y_mid + h / 2)) if centred else (int(y_mid - h), int(y_mid))
            cv2.rectangle(scene, (x0, y0), (x0 + int(width), y1), colour, -1, cv2.LINE_AA)

    def _arc(self, scene, cx, cy, r, progress, thickness, colour):
        if progress <= 0.001:
            return
        cv2.ellipse(scene, (int(cx), int(cy)), (int(r), int(r)), -90, 0, 360 * min(1.0, progress), colour,
                    max(1, int(thickness)), cv2.LINE_AA)

    def render(self, frame, now):
        level = self.fade.value(now)
        if level <= 0.002:
            return frame
        o = self.opts
        parts = self.layers.get(self._key(o))
        if self.previous is not None:                 # switching style: keep the old look until the
            old_parts = self.layers.get(self._key(self.previous))      # new one is ready, then fade
            if parts is None:
                return self._finish(frame, getattr(self, "_render_" + self.previous["style"])(frame, now, old_parts), level)
            if self.switch_t is None:                 # capture the old look once, then fade it out
                self.switch_t = now
                self._old_still = getattr(self, "_render_" + self.previous["style"])(frame, now, old_parts)
            p = (now - self.switch_t) / 0.6
            new = getattr(self, "_render_" + o["style"])(frame, now, parts)
            if p >= 1:
                self.previous, self._old_still = None, None
                return self._finish(frame, new, level)
            return self._finish(frame, cv2.addWeighted(self._old_still, 1 - p, new, p, 0), level)
        draw = getattr(self, "_render_" + o["style"])
        scene = draw(frame, now, parts)
        return self._finish(frame, scene, level)

    def _finish(self, frame, scene, level):
        if level >= 0.998:
            return scene
        return cv2.addWeighted(frame, 1 - level, scene, level, 0)

    def _render_aurora(self, frame, now, parts):
        u, W, H, c = self.u, self.W, self.H, self.colours
        scene = cv2.addWeighted(self._blurred(frame), 0.5, self.deep, 0.5, 0)
        # two soft fields of light drifting slowly
        q = self.aur_q
        light = np.zeros((H // q, W // q, 3), np.float32)
        for blob, (bx, by), (dx, dy), period in ((self.aur_a, (-160, -220), (60, -30), 14),
                                                 (self.aur_b, (W / u - 620, H / u - 420), (-80, 40), 18)):
            p = math.sin(now * 2 * math.pi / period)
            x = int((bx + dx * p) * u / q)
            y = int((by + dy * p) * u / q)
            bh, bw = blob.shape[:2]
            x0, y0, x1, y1 = max(0, x), max(0, y), min(W // q, x + bw), min(H // q, y + bh)
            if x0 < x1 and y0 < y1:
                light[y0:y1, x0:x1] += blob[y0 - y:y1 - y, x0 - x:x1 - x]
        scene = cv2.add(scene, cv2.resize(np.clip(light, 0, 255).astype(np.uint8), (W, H), interpolation=cv2.INTER_LINEAR))
        scene = cv2.multiply(scene, self.vignette_soft, scale=1 / 255)
        if parts:
            blend(scene, parts["layer"], 0, 0)
        # live dot, logo, countdown in its ring, music bars
        pulse = 0.5 + 0.5 * math.sin(now * math.pi)
        cv2.circle(scene, (int(68 * u), int(58 * u)), int(4 * u + 3 * u * pulse), mix(RED, c["deep"], 0.55), -1, cv2.LINE_AA)
        cv2.circle(scene, (int(68 * u), int(58 * u)), int(4 * u), RED, -1, cv2.LINE_AA)
        self._breathing_logo(scene, 72 * u, W / 2, 140 * u, now)
        text, progress = self._countdown()
        if text and parts:
            lab = parts["label"]
            blend(scene, lab, (W - lab.shape[1]) / 2, 270 * u - lab.shape[0] / 2)
        self._arc(scene, W / 2, 392 * u, 106 * u, progress, 6 * u, c["accent"])
        digits = self._digits_sprite(text, 68 * u) if text else self._digits_sprite(self.opts["end_text"], 34 * u)
        blend(scene, digits, (W - digits.shape[1]) / 2, 392 * u - digits.shape[0] / 2)
        self._bars(scene, 64 * u, H - 57 * u, 4, 4 * u, 3 * u, 22 * u, now, c["accent"], centred=True)
        return scene

    def _render_editorial(self, frame, now, parts):
        u, W, H, c = self.u, self.W, self.H, self.colours
        if not parts:
            return self.deep.copy()
        scene = parts["bg"].copy()
        x0, y0, x1, y1 = parts["win"]
        ww, wh = x1 - x0, y1 - y0
        cam = self._blurred(frame, scale=24, sigma=1.0)
        fh, fw = cam.shape[:2]                       # cover the window with the blurred camera
        scale = max(ww / fw, wh / fh) * 1.15
        cw, ch = int(fw * scale), int(fh * scale)
        big = cv2.resize(cam, (cw, ch), interpolation=cv2.INTER_LINEAR)
        crop = np.ascontiguousarray(big[(ch - wh) // 2:(ch - wh) // 2 + wh, (cw - ww) // 2:(cw - ww) // 2 + ww])
        crop = cv2.add(cv2.multiply(crop, parts["win_fade8"], scale=1 / 255), parts["win_deep"])
        sprite = np.dstack([crop, parts["win_mask"]])
        blend(scene, sprite, x0, y0)
        blend(scene, parts["layer"], 0, 0)
        g = parts["geo"]
        self._breathing_logo(scene, 34 * u, g["logo_cx"], 83 * u, now)
        text, progress = self._countdown()
        x = g["x"]
        if text:
            lab = parts["label_img"]
            blend(scene, lab, x, g["label"] - lab.shape[0] / 2)
            digits = self._digits_sprite(text, 96 * u)
        else:
            digits = self._digits_sprite(self.opts["end_text"], 52 * u)
        pad = int(digits.shape[0] / 1.3 * 0.25)
        blend(scene, digits, x - pad, g["digits"] - digits.shape[0] / 2)
        cv2.rectangle(scene, (int(x), int(g["bar"])), (int(x + 520 * u * progress), int(g["bar"] + 4 * u)),
                      c["accent"], -1, cv2.LINE_AA)
        pulse = 0.5 + 0.5 * math.sin(now * math.pi * 1.1)
        cv2.circle(scene, (int(x0 + 34 * u), int(y1 - 36 * u)), int(4 * u), mix(c["deep"], GREEN, 0.35 + 0.65 * pulse), -1, cv2.LINE_AA)
        self._bars(scene, 56 * u, H - 48 * u, 3, 3 * u, 3 * u, 20 * u, now, c["accent"], centred=True)
        return scene

    def _render_ring(self, frame, now, parts):
        u, W, H, c = self.u, self.W, self.H, self.colours
        scene = cv2.addWeighted(self._blurred(frame, scale=36, sigma=1.4), 0.62, self.deep, 0.38, 0)
        scene = cv2.multiply(scene, self.vignette_strong, scale=1 / 255)
        # rising specks of light
        for sx, speed, delay, bright in self.specks:
            t = (now + delay) % speed
            y = H + 10 * u - (t / speed) * (H + 20 * u)
            fade = min(1.0, t / 2.0, (speed - t) / 2.0)
            blend(scene, self.glow_dot, sx + 12 * u * math.sin(now * 0.4 + delay), y, 0.75 * bright * fade)
        if parts:
            dx, dy, mask = parts["disc"]
            mh, mw = mask.shape
            region = scene[max(0, dy):dy + mh, max(0, dx):dx + mw]
            if region.shape[:2] == mask.shape:
                glass = cv2.addWeighted(cv2.GaussianBlur(region, (0, 0), 6), 0.86, np.full_like(region, 255), 0.07, 0)
                blend(scene, np.dstack([glass, mask]), dx, dy)
            blend(scene, parts["layer"], 0, 0)
        cx, cy = W / 2, 330 * u
        text, progress = self._countdown()
        self._arc(scene, cx, cy, 184 * u, progress, 3 * u, c["accent"])
        angle = now * 2 * math.pi / 6 - math.pi / 2               # a small spark circling the ring
        gd = self.glow_dot.shape[0]
        blend(scene, self.glow_dot, cx + 184 * u * math.cos(angle) - gd / 2, cy + 184 * u * math.sin(angle) - gd / 2)
        self._breathing_logo(scene, 44 * u, cx, 226 * u, now)
        if text and parts:
            lab = parts["label"]
            blend(scene, lab, (W - lab.shape[1]) / 2, 284 * u - lab.shape[0] / 2)
        digits = self._digits_sprite(text, 92 * u) if text else self._digits_sprite(self.opts["end_text"], 40 * u)
        blend(scene, digits, (W - digits.shape[1]) / 2, 345 * u - digits.shape[0] / 2)
        self._bars(scene, cx - 2.5 * 7 * u, 412 * u, 5, 3 * u, 4 * u, 18 * u, now, (235, 241, 248), centred=True)
        return scene
