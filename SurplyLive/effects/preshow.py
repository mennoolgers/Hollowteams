"""Pre-show: a full-screen waiting card before you start.

Your camera heavily blurred (people see you are there, but not yet who), your logo slowly
growing and shrinking, "We start in" with a big countdown, and music.

Countdown: minutes (default from config.yaml) or a start time:
  /effect/preshow?minutes=10      or     /effect/preshow?at=10:00
"""
import math
import time
from pathlib import Path
from datetime import datetime, timedelta

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from audio import MusicPlayer
from fx import HERE, Effect, blend, ease_in_out_sine, font, mix, scale_sprite, text_shadow_layer, to_array

PLACEHOLDER_MUSIC = HERE / "assets" / "preshow-loop.wav"
MUSIC_DIR = HERE / "music"
AUDIO_TYPES = (".mp3", ".wav", ".m4a", ".aac", ".aif", ".aiff", ".flac", ".ogg")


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


class PreShow(Effect):
    title = "Pre-show"
    kind = "toggle"
    layer = 92            # on top of everything, also above "Back in a moment"

    def __init__(self, ctx, cfg):
        super().__init__(ctx, cfg)
        self.fade.seconds_in = self.cfg.get("fade_in", 1.0)
        self.fade.seconds_out = self.cfg.get("fade_out", 1.2)
        self.minutes = float(self.cfg.get("minutes", 5))
        self.title_text = str(self.cfg.get("title", "We start in")).upper()
        self.subtitle = str(self.cfg.get("subtitle", ""))
        self.end_text = str(self.cfg.get("end_text", "We're starting!"))
        self.music_path, self.problem = find_music(str(self.cfg.get("music", "") or ""))
        print(f"Pre-show music: {self.music_path}", flush=True)
        self.outputs = self.cfg.get("outputs") or [{"device": "default", "volume": 0.4}]
        self.music_on = bool(self.cfg.get("play_music", True))
        self.player = MusicPlayer()
        if self.music_on and self.music_path.exists():
            self.player.preload(self.music_path)
        self.end_wall = None                   # wall-clock time the countdown reaches zero
        self.total = 1.0
        c = self.colours
        self.tint = np.empty((self.H, self.W, 3), np.uint8)
        self.tint[:] = mix(c["deep"], (0, 0, 0), 0.25)
        self._digits = {}
        self.logo = self._make_logo()
        self.title_sprite = self._make_static(title=True)      # hidden once the countdown ends
        self.sub_sprite = self._make_static(title=False)

    # ---- pieces made once -------------------------------------------------------
    def _make_logo(self):
        path = HERE / str(self.cfg.get("logo", "assets/logo.png"))
        if not path.exists():
            path = HERE / "assets" / "logo-placeholder.png"
        img = Image.open(path).convert("RGBA")
        height = int(self.H * 0.17)
        img = img.resize((max(1, round(img.width * height / img.height)), height), Image.LANCZOS)
        pad = int(height * 0.35)
        canvas = Image.new("RGBA", (img.width + 2 * pad, img.height + 2 * pad), (0, 0, 0, 0))
        glow = Image.new("L", canvas.size, 0)
        glow.paste(img.getchannel("A"), (pad, pad))
        glow = glow.filter(ImageFilter.GaussianBlur(pad // 2)).point(lambda v: int(v * 0.55))
        halo = Image.new("RGBA", canvas.size, (*self.colours["accent"], 0))
        halo.putalpha(glow)
        canvas = Image.alpha_composite(canvas, halo)
        canvas.alpha_composite(img, (pad, pad))
        return to_array(canvas)

    def _tracked(self, d, cx, y, text, fnt, fill, spacing):
        width = sum(fnt.getlength(ch) + spacing for ch in text) - spacing
        x = cx - width / 2
        for ch in text:
            d.text((x, y), ch, font=fnt, fill=fill, anchor="lm")
            x += fnt.getlength(ch) + spacing

    def _make_static(self, title):
        """The title ('We start in') or the subtitle: made once, they never change."""
        c = self.colours
        size = (self.W, self.H)
        title_font = font(int(self.H * 0.032), "bold")
        sub_font = font(int(self.H * 0.03), "medium")

        def draw(d, fill=255):
            if title:
                self._tracked(d, self.W / 2, self.H * 0.5, self.title_text, title_font, fill, self.H * 0.008)
            elif self.subtitle:
                d.text((self.W / 2, self.H * 0.83), self.subtitle, font=sub_font, fill=fill, anchor="mm")

        img = text_shadow_layer(size, draw, blur=10, opacity=0.45)
        d = ImageDraw.Draw(img)
        if title:
            self._tracked(d, self.W / 2, self.H * 0.5, self.title_text, title_font, (*c["accent"], 255),
                          self.H * 0.008)
        elif self.subtitle:
            d.text((self.W / 2, self.H * 0.83), self.subtitle, font=sub_font,
                   fill=(*mix(c["text"], c["accent"], 0.35), 235), anchor="mm")
        return to_array(img)

    def _digits_sprite(self, text):
        if text in self._digits:
            return self._digits[text]
        if len(self._digits) > 30:
            self._digits.clear()
        is_clock = any(ch.isdigit() for ch in text)
        fnt = font(int(self.H * (0.2 if is_clock else 0.1)), "bold")
        digit_w = max(fnt.getlength(str(n)) for n in range(10))
        widths = [digit_w if ch.isdigit() else fnt.getlength(ch) for ch in text]
        w, h = int(sum(widths) + self.H * 0.1), int(fnt.size * 1.4)
        img = text_shadow_layer((w, h), lambda d: self._draw_fixed(d, text, fnt, widths, w, h, 255),
                                blur=14, opacity=0.5)
        self._draw_fixed(ImageDraw.Draw(img), text, fnt, widths, w, h, (*self.colours["text"], 255))
        self._digits[text] = to_array(img)
        return self._digits[text]

    @staticmethod
    def _draw_fixed(d, text, fnt, widths, w, h, fill):
        x = (w - sum(widths)) / 2
        for ch, cw in zip(text, widths):       # fixed-width digits: the numbers don't wobble
            d.text((x + cw / 2, h / 2), ch, font=fnt, fill=fill, anchor="mm")
            x += cw

    # ---- controls --------------------------------------------------------------------
    def set(self, on, now, options=None):
        options = options or {}
        if on:
            seconds = parse_start(options["at"]) if options.get("at") else None
            if seconds is None:
                seconds = float(options.get("minutes") or self.minutes) * 60
            self.total = max(1.0, seconds)
            self.end_wall = time.time() + seconds
            if not self.fade.on and self.music_on and self.music_path.exists():
                self.player.play(self.music_path, self.outputs)
        elif self.fade.on:
            self.player.stop(self.fade.seconds_out + 0.8)
        self.fade.set(on, now)

    def press(self, now, options):
        self.set(not self.fade.on, now, options)

    def clear(self, now):
        self.set(False, now)

    # ---- each frame ------------------------------------------------------------------
    def render(self, frame, now):
        level = self.fade.value(now)
        if level <= 0.002:
            return frame
        # 1. Camera: blurred so much that people see you are there, but not who
        small = cv2.resize(frame, (max(8, self.W // 32), max(5, self.H // 32)), interpolation=cv2.INTER_AREA)
        small = cv2.GaussianBlur(small, (0, 0), 1.2)
        scene = cv2.resize(small, (self.W, self.H), interpolation=cv2.INTER_CUBIC)
        scene = cv2.addWeighted(scene, 0.42, self.tint, 0.58, 0)
        # 2. Logo, slowly growing and shrinking
        breath = ease_in_out_sine((math.sin(now * 2 * math.pi / 5.0) + 1) / 2)
        logo = scale_sprite(self.logo, 0.94 + 0.12 * breath)
        lh, lw = logo.shape[:2]
        blend(scene, logo, (self.W - lw) / 2, self.H * 0.27 - lh / 2)
        # 3. Title, countdown, subtitle
        blend(scene, self.sub_sprite, 0, 0)
        remaining = (self.end_wall or time.time()) - time.time()
        if remaining > 0:
            blend(scene, self.title_sprite, 0, 0)
            secs = math.ceil(remaining)
            text = f"{secs // 3600}:{secs % 3600 // 60:02d}:{secs % 60:02d}" if secs >= 3600 \
                else f"{secs // 60}:{secs % 60:02d}"
            digits = self._digits_sprite(text)
        else:
            pulse = 1 + 0.04 * math.sin(now * 2 * math.pi / 1.6)
            digits = scale_sprite(self._digits_sprite(self.end_text), pulse)
        dh, dw = digits.shape[:2]
        blend(scene, digits, (self.W - dw) / 2, self.H * 0.66 - dh / 2)
        if level >= 0.998:
            return scene
        return cv2.addWeighted(frame, 1 - level, scene, level, 0)
