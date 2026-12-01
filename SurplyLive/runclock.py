"""The session clock: follows your timeline against the real time while you present.

It starts when you go live (or when the first scene starts) and notes when each scene begins.
For the window it works out: how long the current scene has run against its planned minutes (the
stage timer), how long each finished scene really took, when you will end at this pace, and
whether you are behind or ahead of your plan. Hold pauses the stage timer: time on hold does not
count against you. A scene set to "automatically" moves on by itself when its time is up.
"""
import time
from datetime import datetime


class RunClock:
    def __init__(self, controller):
        self.c = controller
        self.reset()

    def reset(self):
        self.started = None          # wall clock time the session started
        self.index = None            # the scene that is on now
        self.scene_started = None
        self.paused_scene = 0.0      # seconds on hold in this scene
        self.paused_total = 0.0      # seconds on hold in the whole session
        self.held_since = None
        self.actual = {}             # scene number -> seconds it really took

    # ---- called by the controller every half second ---------------------------------------------
    def tick(self, now=None):
        now = now or time.time()
        tl = self.c.timelines.summary()
        idx, scenes = tl["index"], tl["scenes"]
        live = bool(self.c.engine.want_output)
        if self.started is None and (live or idx >= 0):
            self.started = now
        if idx != self.index:
            if self.index is not None and self.index >= 0 and self.scene_started is not None:
                self.actual[self.index] = self.actual.get(self.index, 0.0) + self._stage(now)
            if self.held_since is not None:                # a new scene releases Hold
                self.paused_total += now - self.held_since
                self.held_since = None
            self.index, self.scene_started, self.paused_scene = idx, now, 0.0
        if self.held_since is None and self.started is not None and 0 <= idx < len(scenes) - 1:
            scene = scenes[idx]
            if scene.get("auto") and self._stage(now) >= float(scene.get("minutes") or 0) * 60:
                self.c.timelines.next()                     # its time is up: on to the next scene

    def hold(self, on=None):
        now = time.time()
        held = self.held_since is not None
        if on is None:
            on = not held
        if on and not held:
            self.held_since = now
        elif not on and held:
            pause = now - self.held_since
            self.paused_scene += pause
            self.paused_total += pause
            self.held_since = None
        return self.held_since is not None

    def _stage(self, now):
        if self.scene_started is None:
            return 0.0
        hold = (now - self.held_since) if self.held_since is not None else 0.0
        return max(0.0, now - self.scene_started - self.paused_scene - hold)

    # ---- for the window ----------------------------------------------------------------------------
    def info(self) -> dict:
        now = time.time()
        tl = self.c.timelines.summary()
        scenes, idx = tl["scenes"], tl["index"]
        planned = [float(s.get("minutes") or 0) * 60 for s in scenes]
        plan_total = sum(planned)
        length = float(tl.get("length") or 0) * 60 or plan_total
        start_clock = self._start_clock(tl.get("start"), now)
        out = {"now": now, "running": self.started is not None, "held": self.held_since is not None,
               "planned": planned, "planTotal": plan_total, "length": length, "startClock": start_clock,
               "actual": {str(k): round(v) for k, v in self.actual.items()}, "index": idx}
        if self.started is None:
            return out
        hold_now = (now - self.held_since) if self.held_since is not None else 0.0
        stage = self._stage(now)
        cur = planned[idx] if 0 <= idx < len(planned) else 0.0
        remaining = (max(cur - stage, 0.0) + sum(planned[idx + 1:])) if idx >= 0 else plan_total
        base = self.started
        if start_clock and abs(start_clock - self.started) < 3 * 3600:
            base = start_clock                               # measured against the planned start time
        plan_end = base + plan_total + self.paused_total + hold_now     # where your cues say you would be
        session_end = base + length + self.paused_total + hold_now     # the session's own end
        projected = now + remaining
        out.update({"started": self.started, "elapsed": now - self.started, "stage": stage, "stagePlanned": cur,
                    "projectedEnd": projected, "planEnd": plan_end, "sessionEnd": session_end if length != plan_total else None,
                    "delta": projected - plan_end, "paused": self.paused_total + hold_now})
        return out

    @staticmethod
    def _start_clock(text, now):
        """'14:00' today as a time stamp (or None)."""
        if not text:
            return None
        try:
            h, m = (int(x) for x in str(text).split(":"))
            day = datetime.fromtimestamp(now)
            return day.replace(hour=h, minute=m, second=0, microsecond=0).timestamp()
        except (ValueError, TypeError):
            return None
