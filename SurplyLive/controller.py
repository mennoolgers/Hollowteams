"""The brain behind the control window: camera choice, going live, remembered choices.

The window itself is a web page (ui/), shown by app.py. It talks to this controller
through the small local web server in web.py.
"""
import threading
import time

import cameras
from chat_reader import ChatReaders
from engine import Engine
from settings import CONFIG_FILE, HERE, load_config, load_state, save_state
from timeline import Timelines
from web import start_server

VERSION = "2.3"


class Controller:
    def __init__(self):
        self.config = load_config()
        self.state = load_state()
        self.engine = Engine(self.config)
        self.effects = self.engine.effects
        for err in self.effects.load_errors:
            print(err)

        self.camera_list = []
        self.camera_name = None
        self.permission = cameras.camera_permission()
        self.waiting_for_permission = False
        self.timer_minutes = self.state.get("timer_minutes") or \
            self.config.get("effects", {}).get("countdown", {}).get("minutes", 5)

        self._apply_saved_slide_choices()
        self.timelines = Timelines(self.effects, self.state)
        self.refresh_cameras(select=self.state.get("camera_name"))

        self.port = self.config["server"]["port"]
        self.server, self.server_error = start_server(self, self.port)

        self.chat = None
        chat_cfg = self.config["chat"]
        if "poll" in self.effects.effects and (chat_cfg.get("zoom", True) or chat_cfg.get("teams", True)):
            self.chat = ChatReaders(self._chat_message,
                                    zoom=chat_cfg.get("zoom", True), teams=chat_cfg.get("teams", True))
            self.chat.start()

        self._running = True
        threading.Thread(target=self._watch, daemon=True).start()

    def _chat_message(self, name, text, voter=None):
        """A new chat message (from Zoom or Teams): the poll decides whether it is an answer."""
        print(f"chat: {voter or name!r} wrote {text[:60]!r}", flush=True)   # visible in surplylive.log
        self.effects.command("poll", "chat", {"name": name, "text": text, "voter": voter or name})

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}/"

    # ---- camera ----------------------------------------------------------
    def ask_camera_permission(self):
        """Must be called from the main thread (macOS shows its question from there)."""
        if self.permission == "ask":
            cameras.request_camera_permission()

    def refresh_cameras(self, select=None):
        self.camera_list = cameras.list_cameras()
        names = [name for _i, name in self.camera_list]
        if select is None:
            select = self.camera_name or next((n for n in names if "elgato" in n.lower()), None)
        if select in names:
            self.choose_camera(select)

    def choose_camera(self, name):
        match = next(((i, n) for i, n in self.camera_list if n == name), None)
        if match is None:
            return False
        index, name = match
        if name == self.camera_name and self.engine.source is not None and not self.waiting_for_permission:
            return True                      # already showing this camera
        self.camera_name = name
        self.state["camera_name"] = name
        save_state(self.state)
        if index != cameras.TEST_PATTERN:
            self.permission = cameras.camera_permission()
            if self.permission != "granted":
                self.waiting_for_permission = True     # _watch opens it once allowed
                self.engine.set_source(None)
                return True
        self.waiting_for_permission = False
        self.engine.set_source(cameras.open_source(index, name, self.config["camera"],
                                                   self.config["output"]))
        return True

    def _watch(self):
        while self._running:
            if self.waiting_for_permission:
                self.permission = cameras.camera_permission()
                if self.permission == "granted" and self.camera_name:
                    self.waiting_for_permission = False
                    name, self.camera_name = self.camera_name, None
                    self.choose_camera(name)
            time.sleep(0.5)

    # ---- output, timer, slide choices -------------------------------------
    def set_live(self, on: bool):
        self.engine.want_output = bool(on)

    def set_timer(self, minutes: float):
        self.timer_minutes = max(0.5, min(180.0, float(minutes)))
        self.state["timer_minutes"] = self.timer_minutes
        save_state(self.state)
        countdown = self.effects.effects.get("countdown")
        if countdown is not None and countdown.is_on():       # running: restart with the new time
            self.effects.command("countdown", "on", {"minutes": self.timer_minutes})

    def slide_option(self, key, value):
        if "slides" not in self.effects.effects:
            return False
        saved = self.state.setdefault("slides", {})
        if key == "deck":
            saved["deck"] = value
            self.effects.command("slides", "deck", {"name": value})
        elif key in ("orientation", "animation", "frame", "blur", "tint"):
            saved[key] = value
            self.effects.command("slides", "configure", {key: value})
        else:
            return False
        save_state(self.state)
        return True

    def _apply_saved_slide_choices(self):
        slides = self.effects.effects.get("slides")
        saved = self.state.get("slides", {})
        if slides is None or not saved:
            return
        if saved.get("deck") and saved["deck"] in [d.name for d in slides.decks] \
                and (slides.deck is None or slides.deck.name != saved["deck"]):
            self.effects.command("slides", "deck", {"name": saved["deck"]})
        options = {k: v for k, v in saved.items() if k in ("orientation", "animation", "frame", "blur", "tint")}
        if options:
            self.effects.command("slides", "configure", {k: str(v) for k, v in options.items()})

    # ---- what the window shows --------------------------------------------
    def problems(self):
        e = self.engine
        found = [p for p in (e.output_error, getattr(e.source, "error", None), self.server_error) if p]
        found += [err.splitlines()[0] + " (details in surplylive.log)" for err in self.effects.load_errors]
        if self.waiting_for_permission and self.permission == "ask":
            found.append("Waiting for camera permission: click Allow in the macOS question.")
        elif self.waiting_for_permission:
            found.append("Camera access is off. System Settings > Privacy & Security > Camera: switch on "
                         "SurplyLive (or Terminal), then restart the app.")
        return found

    def snapshot(self) -> dict:
        e, fx = self.engine, self.effects.effects
        raw = e.source.latest() if e.source is not None else None
        camera_size = f"{raw.shape[1]} × {raw.shape[0]}" if raw is not None else None
        out = self.config["output"]
        data = {
            "app": "SurplyLive", "version": VERSION,
            "live": e.output_on, "wantLive": e.want_output,
            "fps": round(e.actual_fps, 1), "ms": round(e.frame_ms, 1),
            "output": {"width": out["width"], "height": out["height"], "fps": out["fps"]},
            "colours": self.config["colours"],
            "cameras": [name for _i, name in self.camera_list],
            "camera": self.camera_name, "cameraSize": camera_size,
            "effects": self.effects.status(),
            "timerMinutes": self.timer_minutes,
            "chat": self.chat.status if self.chat is not None else None,
            "port": self.port,
            "problems": self.problems(),
        }
        if "slides" in fx:
            data["slides"] = fx["slides"].summary()
        if "poll" in fx:
            data["poll"] = fx["poll"].summary()
        data["timeline"] = self.timelines.summary()
        return data

    def capture_scene(self) -> dict:
        """The current look as a timeline scene ('Use current look' in the editor)."""
        fx = self.effects.effects
        scene = {"name": "Scene",
                 "show": [s["name"] for s in self.effects.status() if s["on"] and s["kind"] == "toggle"],
                 "countdown": {"minutes": self.timer_minutes}}
        slides = fx.get("slides")
        if slides is not None and slides.deck is not None:
            scene["slides"] = {"deck": slides.deck.name, "slide": slides.index + 1}
        if "poll" in fx:
            scene["poll"] = {"question": fx["poll"].question}
        return self.timelines.clean_scene(scene)

    def open_path(self, what):
        """Open the settings file, slides folder, app folder or log in Finder/TextEdit."""
        import subprocess
        import sys
        targets = {"config": CONFIG_FILE, "slides": HERE / "slides", "folder": HERE,
                   "timelines": HERE / "timelines", "log": HERE / "surplylive.log"}
        path = targets.get(what)
        if path is None or sys.platform != "darwin":
            return False
        if what == "slides":
            path.mkdir(exist_ok=True)
        if not path.exists():
            return False
        args = ["open", "-e", str(path)] if what in ("config", "log") else ["open", str(path)]
        subprocess.Popen(args)
        return True

    def shutdown(self):
        self._running = False
        if self.chat is not None:
            self.chat.stop()
        if self.server is not None:
            self.server.shutdown()
        self.engine.shutdown()
