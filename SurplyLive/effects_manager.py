"""Finds every effect in the effects/ folder and runs the commands sent to them.

Commands can come from the control window, the local web address (Stream Deck)
or keyboard shortcuts. They are queued and carried out by the video thread at
the start of the next frame, so nothing ever collides.
"""
import importlib
import inspect
import pkgutil
import queue
import time
import traceback

import effects as effects_package
from fx import Effect

# Effects that were removed from SurplyLive. An update copies new files over the old folder,
# so their old files may still be there: they are skipped (and deleted by app.py).
RETIRED = {"glow", "keyword", "confetti"}


class EffectsManager:
    def __init__(self, ctx: dict, effect_settings: dict):
        self.effects = {}           # name -> effect object, e.g. "logo" -> Logo(...)
        ctx = {**ctx, "effects": self.effects}   # effects can look at each other (chat card during the pre-show)
        self.ctx = ctx
        self.load_errors = []
        self._commands = queue.Queue()
        for info in pkgutil.iter_modules(effects_package.__path__):
            if info.name.startswith("_") or info.name in RETIRED:
                continue            # files starting with _ are templates / helpers
            try:
                module = importlib.import_module(f"effects.{info.name}")
                classes = [c for _n, c in inspect.getmembers(module, inspect.isclass)
                           if issubclass(c, Effect) and c is not Effect and c.__module__ == module.__name__]
                if classes:
                    self.effects[info.name] = classes[0](ctx, (effect_settings or {}).get(info.name, {}))
            except Exception:  # noqa: BLE001 - one broken effect must not stop the app
                self.load_errors.append(f"Effect '{info.name}' could not load:\n{traceback.format_exc()}")
        self.order = sorted(self.effects, key=lambda n: (self.effects[n].layer, n))

    # ---- called from any thread -----------------------------------------
    def command(self, name: str, action: str = "press", options: dict = None) -> bool:
        """action: 'press', 'on' or 'off'. name 'clear' clears everything;
        name 'scene' (action 'apply', options {"scene": {...}}) sets a whole scene at once."""
        if name not in ("clear", "scene", "reload") and name not in self.effects:
            return False
        self._commands.put((name, action, options or {}))
        return True

    def status(self) -> list:
        return [{"name": n, "title": self.effects[n].title, "kind": self.effects[n].kind,
                 "on": bool(self.effects[n].is_on()),
                 "scene": bool(getattr(self.effects[n], "scene_option", True))} for n in self.button_order()]

    def button_order(self) -> list:
        preferred = ["slides", "choice", "poll", "quiz", "rating", "map", "words", "guess", "wheel", "sprint", "countdown", "logo", "people", "brb", "preshow"]
        return [n for n in preferred if n in self.effects] + \
               sorted(n for n in self.effects if n not in preferred)

    # ---- called by the video thread ------------------------------------
    def apply_commands(self, now: float):
        while True:
            try:
                name, action, options = self._commands.get_nowait()
            except queue.Empty:
                return
            if name == "scene":
                try:
                    self.apply_scene(options.get("scene") or {}, now)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
                continue
            if name == "reload":
                self._reload(options, now)
                continue
            targets = self.effects.values() if name == "clear" else [self.effects[name]]
            for effect in targets:
                try:
                    if name == "clear" or action == "off":
                        effect.clear(now)
                    elif action == "on":
                        effect.set(True, now, options)
                    elif action == "press":
                        effect.press(now, options)
                    elif hasattr(effect, "handle"):      # extra actions, e.g. slides/next
                        effect.handle(action, now, options)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()

    def _reload(self, options, now):
        """New settings from the Settings page: rebuild these effects with them. What they were
        doing (on or off, map pins, quiz votes, ...) carries over where the effect allows it."""
        if options.get("colours"):
            self.ctx = {**self.ctx, "colours": options["colours"]}
        for name, cfg in (options.get("effects") or {}).items():
            old = self.effects.get(name)
            if old is None:
                continue
            try:
                was_on = old.is_on()
                fresh = type(old)(self.ctx, cfg or {})
                for attr in getattr(fresh, "keep_on_reload", ()):
                    if hasattr(old, attr):
                        setattr(fresh, attr, getattr(old, attr))
                old.clear(now)
                if hasattr(fresh, "after_reload"):
                    fresh.after_reload(now)
                if was_on and hasattr(old, "fade"):
                    fresh.fade = old.fade             # stays on, without fading in again
                self.effects[name] = fresh
                if was_on and fresh.kind == "toggle" and not fresh.is_on():
                    fresh.set(True, now, {})
            except Exception:  # noqa: BLE001 - keep the old one if the new settings do not work
                traceback.print_exc()

    def apply_scene(self, scene: dict, now: float):
        """Make the picture look exactly like a timeline scene.

        Toggle effects listed in scene["show"] are switched on (with the scene's deck and
        slide, poll question or timer length); every other toggle effect is switched off.
        Effects in scene["fire"] (kind "trigger") play once as the scene starts.
        Effects that are already showing correctly are left alone, so nothing flickers.
        """
        show = set(scene.get("show") or [])
        for name, fx in self.effects.items():
            if fx.kind != "toggle" or not getattr(fx, "scene_option", True):
                continue                         # e.g. a highlighted chat question stays put
            want = name in show
            try:
                if not want:
                    if fx.is_on():
                        fx.clear(now)
                elif name == "slides":
                    cfg = scene.get("slides") or {}
                    deck = cfg.get("deck")
                    n = max(1, int(cfg.get("slide") or 1))
                    if deck and (fx.deck is None or fx.deck.name != deck):
                        fx.handle("deck", now, {"name": deck, "n": n})
                    else:
                        fx.handle("go", now, {"n": n})
                    if not fx.is_on():
                        fx.set(True, now, {})
                elif name == "poll":
                    question = str((scene.get("poll") or {}).get("question") or "").strip()
                    style = str((scene.get("poll") or {}).get("style") or "").strip()
                    if style and style != fx.style:
                        fx.handle("style", now, {"style": style})
                    if not fx.is_on():
                        fx.set(True, now, {"text": question} if question else {})
                    elif question and question != fx.question:
                        fx.handle("next", now, {"text": question})
                elif name == "quiz":
                    n = int((scene.get("quiz") or {}).get("n") or 0)
                    if n and n - 1 != fx.index % len(fx.questions):
                        fx.handle("go", now, {"n": n})
                    if not fx.is_on():
                        fx.set(True, now, {})
                elif name == "rating":
                    cfg = scene.get("rating") or {}
                    if cfg.get("question"):
                        fx.handle("question", now, {"text": cfg["question"]})
                    if cfg.get("again"):
                        fx.handle("again", now, {})
                    if not fx.is_on():
                        fx.set(True, now, {})
                elif name == "words":
                    question = str((scene.get("words") or {}).get("question") or "").strip()
                    if question:
                        fx.handle("question", now, {"text": question})
                    if not fx.is_on():
                        fx.set(True, now, {})
                elif name == "choice":
                    cfg = scene.get("choice") or {}
                    if len(cfg.get("options") or []) >= 2:
                        fx.setup(cfg.get("question") or fx.question, cfg["options"], cfg.get("multi", False))
                    if not fx.is_on():
                        fx.set(True, now, {})
                elif name == "guess":
                    n = int((scene.get("guess") or {}).get("n") or 0)
                    if n:
                        fx.handle("go", now, {"n": n})
                    if not fx.is_on():
                        fx.set(True, now, {})
                elif name == "wheel":
                    question = str((scene.get("wheel") or {}).get("question") or "").strip()
                    if question:
                        fx.handle("question", now, {"text": question})
                    if not fx.is_on():
                        fx.set(True, now, {})
                elif name == "sprint":
                    cfg = scene.get("sprint") or {}
                    fx.full = bool(cfg.get("full"))
                    view = cfg.get("moment") if cfg.get("moment") in ("gallery", "stats", "confidence", "value") else "road"
                    if not fx.is_on():
                        fx.set(True, now, {"view": view})
                    elif fx.view != view:
                        fx.handle(view if view != "road" else fx.view, now, {})
                    if cfg.get("moment") == "checkin":
                        fx.handle("checkin", now, {})
                elif name == "map":
                    area = (scene.get("map") or {}).get("area")
                    if area:
                        fx.handle("choose", now, {"name": area})
                    if not fx.is_on():
                        fx.set(True, now, {})
                elif name == "preshow":
                    if not fx.is_on():
                        fx.set(True, now, dict(scene.get("preshow") or {}))
                    else:                              # already showing: new style/texts, same countdown
                        fx.change(now, dict(scene.get("preshow") or {}))
                elif name == "countdown":
                    minutes = (scene.get("countdown") or {}).get("minutes")
                    if not fx.is_on():                 # a running timer keeps running
                        fx.set(True, now, {"minutes": minutes} if minutes else {})
                elif not fx.is_on():
                    fx.set(True, now, {})
            except Exception:  # noqa: BLE001 - one effect must not spoil the scene
                traceback.print_exc()
        fire = set(scene.get("fire") or [])
        for name, fx in self.effects.items():       # a new scene starts clean...
            if fx.kind == "trigger" and name not in fire and not getattr(fx, "linger", False):
                try:
                    fx.clear(now)                       # ...unless it may finish by itself (linger)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
        for name in scene.get("fire") or []:
            fx = self.effects.get(name)
            if fx is None or fx.kind != "trigger":
                continue
            try:
                fx.press(now, {})
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    def any_active(self, now: float) -> bool:
        return any(e.active(now) for e in self.effects.values())

    def render(self, frame, now: float):
        # Cards beside you (the poll card, poll gauge / jars) move only the camera picture aside:
        # first, before the logo and other overlays are drawn, so those stay where they are.
        shift = 0
        for effect in self.effects.values():
            if hasattr(effect, "shift_px") and effect.active(now):
                try:
                    shift = max(shift, int(effect.shift_px(now)))
                except Exception:  # noqa: BLE001
                    pass
        if 0 < shift < frame.shape[1]:
            moved = frame.copy()
            moved[:, :-shift] = frame[:, shift:]
            moved[:, -shift:] = frame[:, -1:]
            frame = moved
        for name in self.order:
            effect = self.effects[name]
            if effect.active(now):
                try:
                    frame = effect.render(frame, now)
                except Exception:  # noqa: BLE001 - a buggy effect switches itself off
                    traceback.print_exc()
                    effect.clear(now)
        return frame


def clock() -> float:
    return time.perf_counter()
