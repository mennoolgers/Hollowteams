"""Timelines: one per presentation, each an ordered list of scenes.

Every timeline is a small JSON file in the  timelines  folder. You normally make and
change them in the SurplyLive window (Timeline > Edit), but the files are plain text.

A scene looks like:
  {"name": "First poll",
   "show": ["poll", "logo"],              # toggle effects that are visible; all others go off
   "fire": [],                            # effects that play once when the scene starts
   "slides": {"deck": "Talk.pdf", "slide": 3},
   "poll": {"question": "Is this your first time here?"},
   "countdown": {"minutes": 5},
   "question": "latest"}                  # chat question: "", "latest", "next" or "hide"
"""
import json
import re
import threading
from pathlib import Path

from settings import HERE, save_state

FOLDER = HERE / "timelines"


# How long a scene takes when you have not set it yourself (minutes), by what it shows.
DEFAULT_MINUTES = {"preshow": 5, "slides": 10, "brb": 5, "poll": 3, "choice": 3, "quiz": 4, "rating": 3, "map": 3,
                   "words": 3, "guess": 4, "wheel": 2, "countdown": 5, "sprint": 5}
OVERLAYS = ("logo", "people", "countdown")


def main_effect(scene: dict) -> str:
    """What a scene is about: its first effect that is not an overlay (logo, people count)."""
    show = list(scene.get("show") or [])
    for name in show:
        if name not in OVERLAYS:
            return name
    return show[0] if show else ""


def slug(name: str) -> str:
    text = re.sub(r"[^A-Za-z0-9 _-]+", "", name).strip()
    return re.sub(r"\s+", " ", text)[:60] or "Presentation"


class Timelines:
    def __init__(self, manager, state: dict):
        self.manager = manager
        self.state = state
        self.lock = threading.Lock()
        FOLDER.mkdir(exist_ok=True)
        if not self._files():
            self._write(self._example())
        self.current = None
        self.index = -1                  # -1: not started yet; Next shows scene 1
        self.on_question = None          # set by the controller: shows/hides chat questions
        names = self.names()
        self.select(self.state.get("timeline") if self.state.get("timeline") in names else names[0])

    # ---- files ---------------------------------------------------------------
    def _files(self):
        return sorted(FOLDER.glob("*.json"), key=lambda p: p.name.lower())

    def _read(self, path: Path):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("name", path.stem)
                data["scenes"] = [self.clean_scene(s) for s in data.get("scenes") or []]
                data.update(self.clean_meta(data))
                return data
        except (OSError, ValueError):
            pass
        return None

    def _write(self, timeline: dict):
        path = FOLDER / f"{slug(timeline['name'])}.json"
        path.write_text(json.dumps(timeline, indent=2, ensure_ascii=False), encoding="utf-8")
        return path

    def _path_of(self, name: str):
        for path in self._files():
            data = self._read(path)
            if data and data["name"] == name:
                return path
        return None

    def names(self) -> list:
        found = []
        for path in self._files():
            data = self._read(path)
            if data:
                found.append(data["name"])
        return found

    # ---- checking what the window sends ----------------------------------------
    def clean_scene(self, scene) -> dict:
        scene = scene if isinstance(scene, dict) else {}
        fx = self.manager.effects
        toggles = {n for n, e in fx.items() if e.kind == "toggle"}
        triggers = {n for n, e in fx.items() if e.kind == "trigger"}
        out = {
            "name": str(scene.get("name") or "Scene").strip()[:60] or "Scene",
            "show": [n for n in dict.fromkeys(scene.get("show") or []) if n in toggles],
            "fire": [n for n in dict.fromkeys(scene.get("fire") or []) if n in triggers],
        }
        slides = scene.get("slides") or {}
        try:
            slide = max(1, min(9999, int(slides.get("slide") or 1)))
        except (TypeError, ValueError):
            slide = 1
        out["slides"] = {"deck": str(slides.get("deck") or "")[:200], "slide": slide}
        area = str((scene.get("map") or {}).get("area") or "").lower()
        quiz = scene.get("quiz") or {}
        try:
            quiz_n = max(0, min(99, int(quiz.get("n") or 0)))
        except (TypeError, ValueError):
            quiz_n = 0
        out["quiz"] = {"n": quiz_n}
        try:
            guess_n = max(0, min(99, int((scene.get("guess") or {}).get("n") or 0)))
        except (TypeError, ValueError):
            guess_n = 0
        out["guess"] = {"n": guess_n}
        rating = scene.get("rating") or {}
        out["rating"] = {"question": str(rating.get("question") or "").strip()[:120], "again": bool(rating.get("again"))}
        out["words"] = {"question": str((scene.get("words") or {}).get("question") or "").strip()[:120]}
        out["wheel"] = {"question": str((scene.get("wheel") or {}).get("question") or "").strip()[:120]}
        out["map"] = {"area": area if area in ("europe", "world", "netherlands") else ""}
        poll = scene.get("poll") or {}
        style = str(poll.get("style") or "").strip().lower()
        out["poll"] = {"question": str(poll.get("question") or "").strip()[:200],
                       "style": style if style in ("tug", "gauge", "jars", "score", "swipe") else ""}
        try:
            minutes = float((scene.get("countdown") or {}).get("minutes") or 5)
        except (TypeError, ValueError):
            minutes = 5.0
        out["countdown"] = {"minutes": max(0.5, min(180.0, minutes))}
        pre = scene.get("preshow") or {}
        try:
            pre_minutes = max(0.5, min(600.0, float(pre.get("minutes") or 5)))
        except (TypeError, ValueError):
            pre_minutes = 5.0
        at = str(pre.get("at") or "").strip()[:5]
        style = str(pre.get("style") or "").lower()
        agenda = pre.get("agenda") or ""
        agenda = "\n".join(agenda) if isinstance(agenda, list) else str(agenda)
        out["preshow"] = {"minutes": pre_minutes, "at": at if re.fullmatch(r"\d{1,2}[:.]\d{2}", at) else "",
                          "style": style if style in ("aurora", "editorial", "ring") else "",
                          "blur": "" if pre.get("blur") is None or not str(pre.get("blur")).isdigit()
                                  else str(min(100, int(pre.get("blur")))),
                          "event": str(pre.get("event") or "").strip()[:60],
                          "tagline": str(pre.get("tagline") or "").strip()[:90],
                          "details": str(pre.get("details") or "").strip()[:60],
                          "presenter": str(pre.get("presenter") or "").strip()[:50],
                          "time_slot": str(pre.get("time_slot") or "").strip()[:30],
                          "agenda": "\n".join(line.strip()[:44] for line in agenda.splitlines() if line.strip())[:4 * 46]}
        question = str(scene.get("question") or "")
        out["question"] = question if question in ("latest", "next", "hide") else ""
        out["notes"] = str(scene.get("notes") or "").strip()[:1200]     # speaker notes: only in the window
        choice = scene.get("choice") or {}
        options = [str(o).strip()[:60] for o in (choice.get("options") or []) if str(o).strip()][:8]
        out["choice"] = {"question": str(choice.get("question") or "").strip()[:200], "options": options,
                         "multi": bool(choice.get("multi"))}
        sprint = scene.get("sprint") or {}
        moment = str(sprint.get("moment") or "")
        out["sprint"] = {"full": bool(sprint.get("full")), "moment": moment if moment in ("checkin", "gallery", "stats", "confidence", "value") else ""}
        # timing: planned minutes, and whether the scene moves on by itself when its time is up
        main = main_effect(out)
        default = out["countdown"]["minutes"] if main == "countdown" else DEFAULT_MINUTES.get(main, 3)
        try:
            minutes = float(scene.get("minutes")) if scene.get("minutes") not in (None, "") else float(default)
        except (TypeError, ValueError):
            minutes = float(default)
        out["minutes"] = round(max(0.25, min(240.0, minutes)) * 4) / 4      # quarter minutes
        out["auto"] = bool(scene.get("auto"))
        return out

    @staticmethod
    def clean_meta(timeline: dict) -> dict:
        """The session's length (minutes) and start time ('14:00' or '')."""
        try:
            length = max(0.0, min(600.0, float(timeline.get("length") or 0)))
        except (TypeError, ValueError):
            length = 0.0
        start = str(timeline.get("start") or "").strip().replace(".", ":")[:5]
        return {"length": length, "start": start if re.fullmatch(r"\d{1,2}:\d{2}", start) else ""}

    # ---- choosing and moving ---------------------------------------------------
    def select(self, name: str) -> bool:
        path = self._path_of(name)
        data = self._read(path) if path else None
        if data is None:
            return False
        with self.lock:
            self.current, self.index = data, -1
        self.state["timeline"] = data["name"]
        save_state(self.state)
        return True

    def switch_next(self):
        names = self.names()
        if not names:
            return False
        pos = names.index(self.current["name"]) if self.current and self.current["name"] in names else -1
        return self.select(names[(pos + 1) % len(names)])

    def go(self, index: int) -> bool:
        with self.lock:
            scenes = (self.current or {}).get("scenes") or []
            if not scenes:
                return False
            self.index = max(0, min(len(scenes) - 1, index))
            scene = scenes[self.index]
        self.apply(scene)
        return True

    def next(self):
        return self.go(self.index + 1)

    def prev(self):
        return self.go(max(0, self.index - 1))

    def apply(self, scene: dict):
        """Show a scene now (also used for 'Try it now' in the editor)."""
        scene = self.clean_scene(scene)
        self.manager.command("scene", "apply", {"scene": scene})
        if scene["question"] and self.on_question is not None:
            self.on_question(scene["question"])

    # ---- editing -----------------------------------------------------------------
    def save(self, timeline: dict, old_name: str = None):
        """Create or update a timeline. Returns (ok, message)."""
        name = str(timeline.get("name") or "").strip()[:60]
        if not name:
            return False, "Give the presentation a name."
        clean = {"name": name, "scenes": [self.clean_scene(s) for s in timeline.get("scenes") or []][:200],
                 **self.clean_meta(timeline)}
        existing = self._path_of(name)
        old_path = self._path_of(old_name) if old_name else None
        if existing is not None and existing != old_path:
            return False, f"There is already a presentation called '{name}'."
        new_path = FOLDER / f"{slug(name)}.json"
        if new_path.exists() and new_path != old_path and new_path != existing:
            return False, "That name is too close to another presentation's name. Try a different one."
        self._write(clean)
        if old_path is not None and old_path != new_path:
            old_path.unlink(missing_ok=True)
        with self.lock:
            is_current = self.current is None or self.current["name"] in (old_name, name)
            if is_current:
                keep = self.index
                self.current = clean
                self.index = min(keep, len(clean["scenes"]) - 1)
        if is_current:
            self.state["timeline"] = name
            save_state(self.state)
        return True, "Saved"

    def delete(self, name: str):
        if len(self.names()) <= 1:
            return False, "Keep at least one presentation."
        path = self._path_of(name)
        if path is None:
            return False, "No such presentation."
        path.unlink(missing_ok=True)
        if self.current and self.current["name"] == name:
            self.select(self.names()[0])
        return True, "Deleted"

    def summary(self) -> dict:
        with self.lock:
            current = self.current or {"name": "", "scenes": []}
            return {"names": self.names(), "name": current["name"], "index": self.index,
                    "scenes": current["scenes"], "length": current.get("length", 0),
                    "start": current.get("start", "")}

    def _example(self) -> dict:
        return {"name": "My first presentation", "length": 30, "start": "", "scenes": [
            {"name": "Welcome", "show": ["brb", "logo"]},
            {"name": "Just me", "show": ["logo"]},
            {"name": "First poll", "show": ["poll"], "poll": {"question": "Is this your first time here?"}},
            {"name": "Slides", "show": ["slides", "logo"], "slides": {"deck": "", "slide": 1}},
            {"name": "Exercise", "show": ["countdown", "logo"], "countdown": {"minutes": 5}},
            {"name": "Where are you from?", "show": ["map"]},
            {"name": "Thank you", "show": ["logo"]},
        ]}
