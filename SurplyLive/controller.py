"""The brain behind the control window: camera choice, going live, remembered choices.

The window itself is a web page (ui/), shown by app.py. It talks to this controller
through the small local web server in web.py.
"""
import threading
import re
import time
from collections import deque

import cameras
from chat_reader import ChatReaders
from engine import Engine
from settings import CONFIG_FILE, HERE, load_config, load_state, save_state
from recorder import Recorder
from runclock import RunClock
from session import SessionLog
from sprints import SprintStore
from jira import JiraClient, JiraConfig
from timeline import Timelines
from web import start_server

VERSION = "5.8.1"


def local_ip() -> str:
    """This Mac's address on the Wi-Fi (no data is sent anywhere to find it)."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    except OSError:
        ip = ""
    finally:
        s.close()
    return "" if ip.startswith("127.") else ip


def qr_available() -> bool:
    try:
        import segno  # noqa: F401
        return True
    except ImportError:
        return False


class Controller:
    def __init__(self):
        self.config = load_config()
        self.state = load_state()
        self.engine = Engine(self.config)
        self.effects = self.engine.effects
        for err in self.effects.load_errors:
            print(err)

        self.feed = deque(maxlen=300)       # chat messages for the Chat panel
        self._feed_keys = set()
        self._feed_next = 0
        self.highlighted = None             # id of the message shown on screen
        self._highlighted_at = 0.0
        self.queue = []                     # selected message ids, in the order you chose them
        self.suggested = {}                 # message id -> "co-host" (from the iPad) or "you"
        self._chat_lock = threading.Lock()
        self.webview = None                 # set by app.py when a native window is used
        self.session = SessionLog(self)     # results of this session, for the summary page
        self._map_seen = None               # last map (Europe / World / Netherlands) seen
        self.camera_list = []
        self.camera_name = None
        self.permission = cameras.camera_permission()
        self.waiting_for_permission = False
        self.timer_minutes = self.state.get("timer_minutes") or \
            self.config.get("effects", {}).get("countdown", {}).get("minutes", 5)

        out = self.config["output"]
        self.recorder = Recorder(out["width"], out["height"], out["fps"], self.config.get("recording"))
        self.engine.recorder = self.recorder
        self.last_recording = None
        self._live_since = None             # when the output went on air (for the session clock)
        self._apply_saved_slide_choices()
        if "map" in self.effects.effects and self.state.get("map_area"):
            self.effects.command("map", "choose", {"name": self.state["map_area"]})
        self.sprints = SprintStore()        # the team's sprints (sprints.json), for the Road to success
        self.jira = JiraConfig()            # the optional Jira connection (jira.json), read-only
        self._sprint_day = None
        self.push_sprint()
        self.timelines = Timelines(self.effects, self.state)
        self.clock = RunClock(self)          # the session clock: plan against the real time
        self.answered = set()               # chat questions you marked as answered
        self._people_hist = []              # (time, people in the call), for the trend line
        self.timelines.on_question = self.scene_question
        self.refresh_cameras(select=self.state.get("camera_name"))

        self.port = self.config["server"]["port"]
        self.server, self.server_error = start_server(self, self.port)
        self.remote_server, self.remote_error = None, None
        remote = self.state.get("remote") or {}
        self.remote_key = remote.get("key") or ""
        if remote.get("on"):
            self.set_remote(True)

        self.chat = None
        chat_cfg = self.config["chat"]
        if any(n in self.effects.effects for n in ("poll", "map", "words", "people", "quiz", "rating", "wheel", "guess", "choice")) and (chat_cfg.get("zoom", True) or chat_cfg.get("teams", True)):
            self.chat = ChatReaders(self._chat_message,
                                    zoom=chat_cfg.get("zoom", True), teams=chat_cfg.get("teams", True))
            self.chat.start()

        self._running = True
        threading.Thread(target=self._watch, daemon=True).start()

    def _chat_message(self, name, text, voter=None, history=False, key=None):
        """A chat message from Zoom or Teams: listed in the Chat panel; new ones may be poll answers."""
        key = key or f"{voter or name}|{text}|{self._feed_next}"
        if key in self._feed_keys:
            return                          # seen before (e.g. the chat was reopened)
        self._feed_keys.add(key)
        self._feed_next += 1
        source = (voter or "").split(":", 1)[0]
        self.feed.append({"id": self._feed_next, "name": name, "text": text, "source": source,
                          "time": time.strftime("%H:%M"), "history": history})
        if history:
            return                          # was already in the chat: never a poll answer
        if "wheel" in self.effects.effects:   # whoever writes in the chat during the session is on the wheel
            self.effects.command("wheel", "chat", {"name": name})
        print(f"chat: {voter or name!r} wrote {text[:60]!r}", flush=True)   # visible in surplylive.log
        fx = self.effects.effects.get("sprint")
        if fx is not None and fx.is_on() and fx.view == "confidence":   # the team's goal confidence vote
            vote = self.sprints.chat_vote(text)
            if vote:
                try:
                    self.sprints.confidence_vote(vote, voter=voter or name)
                    self.push_sprint()
                except (KeyError, ValueError):
                    pass
        for listener in ("poll", "choice", "map", "words", "quiz", "rating", "guess"):   # answers for each chat activity
            self.effects.command(listener, "chat", {"name": name, "text": text, "voter": voter or name})

    # ---- chat questions on screen -------------------------------------------------
    # You select messages in the Chat panel; they wait in a queue in that order.
    # "Next question" hides the one on screen (and drops it from the queue), then shows
    # the new number 1. "Hide question" hides it and drops it from the queue.
    def mark_answered(self, message_id: int) -> bool:
        """A question from the chat you dealt with: marked (or unmarked) in the window."""
        if not any(m["id"] == message_id for m in self.feed):
            return False
        self.answered.symmetric_difference_update({message_id})
        return True

    def participants(self) -> dict:
        """The Call participants card: now, change, trend, peak, joined, took part."""
        now = time.time()
        n = self.chat.people[0] if self.chat is not None else None
        hist = [(t, k) for t, k in self._people_hist if now - t <= 10 * 60]
        before = next((k for t, k in self._people_hist if now - t <= 5 * 60), None)
        peak = max([k for _t, k in self._people_hist] + [n or 0, self.session.people_max or 0]) or None
        live = [m for m in list(self.feed) if not m.get("history")]
        took_part = {m["name"] for m in live}
        names = set(self.chat.names) if self.chat is not None else set()
        joined = len(names | took_part) if (names or took_part) else None
        exact = bool(names) and peak is not None and len(names) >= peak
        return {"now": n, "change": (n - before) if (n is not None and before is not None) else None,
                "trend": [k for _t, k in hist], "peak": peak, "joined": joined, "joinedExact": exact,
                "tookPart": len(took_part), "pct": round(100 * len(took_part) / peak) if peak else None}

    def end_session(self) -> dict:
        """End Session: off air, recording saved, summary saved, session clock back to zero."""
        self.set_live(False)
        recording = None
        if self.recorder.recording:
            recording = self.record(False).get("last")
        summary = None
        try:
            summary = self.save_summary()
        except Exception as exc:  # noqa: BLE001
            print("summary:", exc, flush=True)
        self.clock.reset()
        return {"summary": summary, "recording": recording}

    def suggest(self, message_id: int, by: str) -> bool:
        """A co-host (on the iPad) marks a message for the presenter; again: unmark."""
        if not any(m["id"] == message_id for m in self.feed):
            return False
        if message_id in self.suggested:
            del self.suggested[message_id]
        else:
            self.suggested[message_id] = by
        return True

    def highlight(self, message_id: int) -> bool:
        message = next((m for m in self.feed if m["id"] == message_id), None)
        if message is None or "highlight" not in self.effects.effects:
            return False
        self.suggested.pop(message_id, None)          # it is on screen now: the suggestion is done
        self.session.shown(message)
        self.highlighted, self._highlighted_at = message_id, time.time()
        self.effects.command("highlight", "show", {"name": message["name"], "text": message["text"]})
        return True

    def highlight_latest(self, question_only=False) -> bool:
        for message in reversed(self.feed):
            if not question_only or "?" in message["text"]:
                return self.highlight(message["id"])
        return False

    def toggle_select(self, message_id: int) -> bool:
        """Click in the Chat panel: put a message in the queue, or take it out again."""
        if not any(m["id"] == message_id for m in self.feed):
            return False
        with self._chat_lock:
            if message_id in self.queue:
                self.queue.remove(message_id)
                if message_id == self.highlighted:
                    self._hide()
            else:
                self.queue.append(message_id)
        return True

    def next_question(self) -> bool:
        with self._chat_lock:
            if self.highlighted is not None:
                if self.highlighted in self.queue:
                    self.queue.remove(self.highlighted)
                self._hide()
            self.queue = [i for i in self.queue if any(m["id"] == i for m in self.feed)]
            if not self.queue:
                return False                 # nothing selected: nothing is shown
            return self.highlight(self.queue[0])

    def hide_highlight(self):
        with self._chat_lock:
            if self.highlighted in self.queue:
                self.queue.remove(self.highlighted)
            self._hide()

    def _hide(self):
        self.highlighted = None
        self.effects.command("highlight", "off")

    def scene_question(self, what: str):
        """A timeline scene can show the latest or next question, or hide it."""
        if what == "latest":
            self.highlight_latest(question_only=True)
        elif what == "next":
            self.next_question()
        elif what == "hide":
            self.hide_highlight()

    def open_chat_window(self) -> bool:
        """The Chat panel in its own small window (stays on top, so it can sit next to Teams)."""
        if self.webview is None:
            return False
        self.webview.create_window("SurplyLive Chat", self.url + "?view=chat", width=420, height=700,
                                   min_size=(320, 360), background_color="#0D1926", on_top=True,
                                   text_select=False)
        return True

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
        last_people = (None, None)
        last_names = 0
        last_log = 0.0
        while self._running:
            if time.time() - last_log > 2:      # note the results of what is on screen
                last_log = time.time()
                try:
                    self.session.tick()
                except Exception as exc:  # noqa: BLE001 - the summary must never stop the show
                    print("session summary:", exc, flush=True)
            try:
                self.clock.tick()
            except Exception as exc:  # noqa: BLE001 - the clock must never stop the show
                print("session clock:", exc, flush=True)
            if self.chat is not None:
                n = self.chat.people[0]
                if n is not None and (not self._people_hist or time.time() - self._people_hist[-1][0] >= 15):
                    self._people_hist.append((time.time(), n))
                    self._people_hist = [p for p in self._people_hist if time.time() - p[0] < 20 * 60]
            wheel = self.effects.effects.get("wheel")
            if wheel is not None and getattr(wheel, "want_names", False):
                wheel.want_names = False
                if self.chat is not None:
                    self.chat.grab_names()
                    if hasattr(self, "_auto"):
                        self._auto["last"] = time.time()     # counts for the automatic rhythm too
            if self.chat is not None and "wheel" in self.effects.effects:
                names = self.chat.names                # names seen in the Participants / People panel
                if len(names) != last_names:
                    last_names = len(names)
                    self.effects.command("wheel", "people", {"names": sorted(names)})
            if self.chat is not None:
                try:
                    self._auto_names()
                except Exception as exc:  # noqa: BLE001 - a bonus, never in the way
                    print("auto names:", exc, flush=True)
            if self.chat is not None and "people" in self.effects.effects:
                people = self.chat.people              # (number, "Zoom" / "Teams") read by the chat reader
                if people != last_people:
                    last_people = people
                    self.effects.command("people", "count", {"n": people[0], "source": people[1]})
            if self._sprint_day != self.sprints.today():     # a new day: days left, weather and forecast change
                self.push_sprint()
            if self.waiting_for_permission:
                self.permission = cameras.camera_permission()
                if self.permission == "granted" and self.camera_name:
                    self.waiting_for_permission = False
                    name, self.camera_name = self.camera_name, None
                    self.choose_camera(name)
            time.sleep(0.5)

    def _auto_names(self):
        """Teams only shows names in its People panel, so getting them opens that panel for a
        moment on your screen (never in the picture). Done by itself only when it helps: when
        people joined (after they settled for 20 s), when you go live, or every few minutes if you
        chose that; at most once every 2 minutes, and not when every name is known already."""
        mode = str((self.config.get("chat") or {}).get("auto_names", "when_people_join")).strip().lower()
        if mode in ("off", "false", "no", "0", ""):
            return
        a = self.__dict__.setdefault("_auto", {"last": 0.0, "prev": None, "rise": None, "live": False, "go": None})
        now = time.time()
        n, _where = self.chat.people
        teams = any(name == "Teams" and r.status == "reading the chat" for name, r in self.chat.readers)
        if not teams:
            return                                   # Zoom reads the names while its panel is open
        live = bool(self.engine.want_output)
        if live and not a["live"]:
            a["go"] = now + 3                        # just went live
        a["live"] = live
        if n is not None:
            if a["prev"] is not None and n > a["prev"]:
                a["rise"] = now                      # someone joined: wait until it settles
            a["prev"] = n
        due = False
        if a["go"] is not None and now >= a["go"]:
            due, a["go"] = True, None
        if a["rise"] is not None and now - a["rise"] > 20:
            due, a["rise"] = True, None
        if n is None and live and now - a["last"] > 300:
            due = True                               # the number is not on the People button: refresh it
        minutes = re.match(r"(?:every\s*)?(\d+)", mode)
        if minutes and now - a["last"] > int(minutes.group(1)) * 60:
            due = True
        if not due or now - a["last"] < 120:
            if due and a["rise"] is None:
                a["rise"] = now - 20 + max(1.0, 120 - (now - a["last"]))   # try again once allowed
            return
        if n is not None and len(self.chat.names) >= n:
            return                                   # every name is known already
        a["last"] = now
        self.chat.grab_names()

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

    # ---- Remote control: the window on an iPad or phone on the same Wi-Fi --------------
    @property
    def remote_port(self):
        return int(self.config["server"].get("remote_port") or self.port + 1)

    def set_remote(self, on: bool, new_key: bool = False) -> dict:
        import secrets
        if new_key or not self.remote_key:
            self.remote_key = secrets.token_urlsafe(9)   # devices with the old key are out
        if on and self.remote_server is None:
            self.remote_server, self.remote_error = start_server(self, self.remote_port, remote=True)
        elif not on and self.remote_server is not None:
            self.remote_server.shutdown()
            self.remote_server.server_close()
            self.remote_server, self.remote_error = None, None
        self.state["remote"] = {"on": self.remote_server is not None, "key": self.remote_key}
        save_state(self.state)
        return self.remote_info()

    def remote_info(self) -> dict:
        ip = local_ip()
        on = self.remote_server is not None
        url = f"http://{ip}:{self.remote_port}/?key={self.remote_key}" if ip else ""
        return {"on": on, "url": url if on else "", "ip": ip, "port": self.remote_port,
                "error": self.remote_error, "qr": on and qr_available()}

    def remote_qr_svg(self):
        info = self.remote_info()
        if not info["on"] or not info["url"]:
            return None
        try:
            import io
            import segno
            out = io.BytesIO()
            segno.make(info["url"], error="m").save(out, kind="svg", scale=7, dark="#061E36",
                                                     light="#FFFFFF", border=2)
            return out.getvalue()
        except ImportError:
            return None

    # ---- Session summary --------------------------------------------------------------
    def save_summary(self) -> str:
        """Write the summary page to the summaries folder; returns the file name."""
        from datetime import datetime
        folder = HERE / "summaries"
        folder.mkdir(exist_ok=True)
        name = (self.timelines.summary().get("name") or "Session").replace("/", "-")
        path = folder / f"{name} · summary {datetime.now().strftime('%Y-%m-%d %H.%M')}.html"
        path.write_text(self.session.summary_html(), encoding="utf-8")
        self.last_summary = path
        return path.name

    def open_summary(self, saved=False) -> bool:
        """Show the summary in the browser on this Mac (saved file, or the live page)."""
        import subprocess
        import sys
        if sys.platform != "darwin":
            return False
        target = str(self.last_summary) if saved and getattr(self, "last_summary", None) else self.url + "summary"
        subprocess.Popen(["open", target])
        return True

    # ---- Recording ------------------------------------------------------------------
    def record(self, on=None) -> dict:
        """Start or stop recording (on=None: switch)."""
        rec = self.recorder
        if on is None:
            on = not rec.recording
        if on and not rec.recording:
            rec.start()
        elif not on and rec.recording:
            path = rec.stop()
            if path is not None and path.exists():
                self.last_recording = path.name
                self.session.recorded(path.name)
        return self.recording_info()

    def _live_seconds(self):
        if self.engine.output_on:
            if self._live_since is None:
                self._live_since = time.time()
            return int(time.time() - self._live_since)
        self._live_since = None
        return None

    def mic_status(self) -> dict:
        """For the checklist: can recordings get sound? (looked up at most every 5 seconds)"""
        from recorder import mic_allowed_in_app, mic_name, mic_permission
        cached = getattr(self, "_mic_cache", None)
        if cached and time.time() - cached[0] < 5:
            return cached[1]
        cfg = self.config.get("recording") or {}
        info = {"sound": cfg.get("sound", True) is not False, "app_ok": mic_allowed_in_app(),
                "permission": mic_permission(), "name": mic_name(cfg.get("microphone") or None)}
        self._mic_cache = (time.time(), info)
        return info

    def recording_info(self) -> dict:
        rec = self.recorder
        rec.check_sound()
        return {"on": rec.recording, "seconds": int(rec.elapsed()), "error": rec.error, "notice": rec.notice,
                "level": round(rec.level, 2), "mic": rec.mic, "micStatus": self.mic_status(),
                "last": self.last_recording, "file": rec.path.name if rec.recording and rec.path else None}

    # ---- Settings page --------------------------------------------------------------
    # ---- sprints (Road to success) ---------------------------------------------------------------
    def push_sprint(self):
        """Hand the latest sprint numbers to the scene."""
        self._sprint_day = self.sprints.today()
        if "standup" in self.effects.effects:                # the stand-up wheel: the active sprint's team
            active = self.sprints.active()
            self.effects.command("standup", "team", {"people": (active or {}).get("team") or []})
        if "sprint" in self.effects.effects:
            try:
                self.effects.command("sprint", "data", {"payload": self.sprints.scene()})
            except Exception as exc:  # noqa: BLE001 - a broken sprints file must never stop the show
                print("sprints:", exc, flush=True)

    SPRINT_ACTIONS = ("toggle", "show", "hide", "checkin", "next", "celebrate", "mode", "fullscreen", "gallery", "stats", "confidence",
                      "value", "vote", "save", "jira")

    def sprint_action(self, action: str, options=None) -> dict:
        """The Stream Deck keys and the buttons in the window. Short answers, for the Stream Deck."""
        options = options or {}
        if action in ("standup", "draw", "everyone"):      # the stand-up deck: /sprint/standup, /sprint/draw, /sprint/everyone
            if "standup" not in self.effects.effects:
                return {"ok": False, "error": "the stand-up deck is missing"}
            self.push_sprint()                              # the newest team first
            self.effects.command("standup", {"standup": "press", "draw": "spin", "everyone": "reset"}[action])
            return {"ok": True, "standup": action}
        if "sprint" not in self.effects.effects:
            return {"ok": False, "error": "the Road to success effect is missing"}
        if action == "mode":
            mode = "burnup" if self.sprints.settings.get("mode") == "burndown" else "burndown"
            self.sprints.update_settings(mode=mode)
            self.push_sprint()
            return {"ok": True, "mode": mode}
        if action == "save":
            try:
                snap = self.sprints.save_checkin()
            except (KeyError, ValueError) as exc:
                return {"ok": False, "error": str(exc).strip("'")}
            self.push_sprint()
            return {"ok": True, "saved": snap["date"], "done": snap["done"], "remaining": snap["remaining"],
                    "closed": len(snap["closed"])}
        if action == "jira":                               # fetch the stories from Jira: /sprint/jira (?checkin=1)
            try:
                r = self.fetch_jira(checkin=str(options.get("checkin", "")).lower() in ("1", "true", "yes"))
            except (KeyError, ValueError) as exc:
                return {"ok": False, "error": str(exc).strip("'")}
            return {"ok": True, "stories": r.get("imported", 0), "closed": len(r.get("newly_closed") or []),
                    "checkin": bool(r.get("checkin"))}
        if action == "vote":                               # a goal confidence vote by hand: /sprint/vote?n=4
            try:
                r = self.sprints.confidence_vote(int(float(options.get("n") or 0)))
            except (KeyError, ValueError) as exc:
                return {"ok": False, "error": str(exc).strip("'")}
            self.push_sprint()
            return {"ok": True, "votes": r["n"], "average": r["avg"]}
        if action not in self.SPRINT_ACTIONS:
            return {"ok": False, "error": "unknown sprint action", "actions": list(self.SPRINT_ACTIONS)}
        self.push_sprint()                                  # the newest numbers first
        if action == "toggle":
            self.effects.command("sprint", "press")
        elif action == "hide":
            self.effects.command("sprint", "off")
        else:
            self.effects.command("sprint", action, options)
        return {"ok": True, "sprint": action}

    def sprint_api(self, what: str, body: dict) -> dict:
        """Changes from the Sprints panel. Raises ValueError / KeyError with a plain message."""
        st = self.sprints
        num = lambda v: None if v in (None, "") else float(v)        # noqa: E731
        if what == "create":
            sprint = st.create(body.get("name") or "Sprint", body.get("goal") or "", body["start"], body["end"],
                               num(body.get("committed")) or 0, why=body.get("why") or "")
            result = {"id": sprint["id"]}
        elif what == "update":
            fields = {k: body[k] for k in ("name", "goal", "why", "start", "end", "committed") if k in body}
            st.update(str(body.get("id")), **fields)
            result = {}
        elif what == "activate":
            st.activate(str(body.get("id")))
            result = {}
        elif what == "close":
            st.close(str(body.get("id")))
            result = {}
        elif what == "delete":
            st.delete(str(body.get("id")))
            result = {}
        elif what == "settings":
            fields = {}
            if "doneStatuses" in body:
                fields["done_statuses"] = [x for x in str(body["doneStatuses"]).split(",")]
            for key, name in (("cloudy", "cloudy_behind"), ("storm", "storm_behind")):
                if body.get(key) not in (None, ""):
                    fields[name] = float(body[key]) / 100
            if body.get("mode"):
                fields["mode"] = body["mode"]
            st.update_settings(**fields)
            result = {}
        elif what == "import":
            mapping = {k: v for k, v in (body.get("mapping") or {}).items() if v}
            result = st.import_stories(str(body.get("text") or ""), mapping=mapping or None,
                                       sprint_name=body.get("sprintName") or None, replace=bool(body.get("replace")),
                                       dry_run=bool(body.get("dryRun")))
            result = {k: v for k, v in result.items() if k not in ("stories", "ok")}   # "ok" is about the reply
            result["count"] = result.get("imported", 0)
        elif what == "checkin":
            manual = body.get("done") not in (None, "") or body.get("remaining") not in (None, "")
            snap = st.save_checkin(done=num(body.get("done")) if manual else None,
                                   remaining=num(body.get("remaining")) if manual and body.get("done") in (None, "") else None,
                                   scope=num(body.get("scope")))
            result = {"checkin": snap}
        elif what == "jira":                                # the Jira connection
            op = body.get("op")
            if op == "save":                                # address, email, token: tested, then saved
                fields = {"url": body.get("url"), "email": body.get("email"), "token": body.get("token") or None}
                trial = self.jira.trial(**fields)
                JiraClient(trial).test()
                self.jira.update(**fields)
                if trial.data.get("api_base"):              # a token with scopes: through api.atlassian.com
                    self.jira.data["api_base"] = trial.data["api_base"]
                    self.jira.data["api_auth"] = trial.data.get("api_auth") or "basic"
                    self.jira.save()
                result = {"tested": True}
            elif op == "diagnose":                          # each step of the connection, for when it fails
                fields = {"url": body.get("url"), "email": body.get("email"), "token": body.get("token") or None}
                steps = JiraClient(self.jira.trial(**fields)).diagnose()
                for st in steps:
                    print(f"jira check: {'ok ' if st['ok'] else 'NO '} {st['step']}: {st['detail']}", flush=True)
                result = {"steps": steps}
            elif op == "boards":
                result = {"boards": JiraClient(self.jira).boards(body.get("name") or "")}
            elif op == "board":
                self.jira.update(board={"id": int(body["id"]), "name": str(body.get("name") or "")[:80]})
                result = {}
            elif op == "label":                             # boards without sprints: only stories with this label
                self.jira.update(label=body.get("label") or "")
                result = {}
            elif op == "fetch":
                result = self.fetch_jira(checkin=bool(body.get("checkin")))
                return {k: v for k, v in result.items() if k != "ok"}
            elif op == "forget":
                self.jira.forget()
                result = {}
            else:
                raise KeyError("unknown Jira action")
        elif what == "confidence":                          # {"vote": 4} or {"counts": [0, 1, 3, 2, 0]}
            if body.get("vote") not in (None, ""):
                result = {"round": st.confidence_vote(int(body["vote"]))}
            else:
                result = {"round": st.confidence_set(body.get("counts") or [])}
        elif what == "value":                               # the value cards
            op, vid = body.get("op"), body.get("id") or None
            if op == "save":
                result = {"card": st.value_save(body.get("text"), body.get("detail"), vid)}
            elif op == "delete":
                st.value_delete(vid)
                result = {}
            elif op == "move":
                st.value_move(vid, int(body.get("step") or 0))
                result = {}
            elif op == "image":
                result = {"card": st.value_image(vid, body.get("image") or "")}
            else:
                raise KeyError("unknown value card action")
        elif what == "team":                                # the stand-up wheel: people and their cards
            op, pid = body.get("op"), body.get("id") or None
            if op == "save":
                result = {"person": st.team_save(body.get("name"), body.get("items") or [], body.get("note") or "", pid)}
            elif op == "delete":
                st.team_delete(pid)
                result = {}
            elif op == "copy":
                result = {"count": st.team_copy(str(body.get("from") or ""))}
            else:
                raise KeyError("unknown team action")
        else:
            raise KeyError("unknown sprint action")
        self.push_sprint()
        return result

    def fetch_jira(self, checkin=False):
        """The active sprint of the chosen Jira board into SurplyLive (and today's check-in if asked)."""
        active = self.sprints.active()
        fetched = JiraClient(self.jira).fetch(since=active["start"] if active else None)
        result = self.sprints.import_jira(fetched)
        if checkin:
            snap = self.sprints.save_checkin()
            result["checkin"] = {"date": snap["date"], "done": snap["done"], "closed": len(snap["closed"])}
        self.push_sprint()
        print(f"jira: {result.get('imported', 0)} stories into {result.get('sprint')}", flush=True)
        return result

    def apply_settings(self, changed: list) -> list:
        """After the Settings page saved config.yaml: use the new settings. Returns the parts
        that only take effect after a restart (video size, camera, port, chat)."""
        self.config = load_config()
        restart = [c for c in changed if c in ("output", "camera", "server", "chat")]
        if "recording" in changed and not self.recorder.recording:     # new folder / microphone
            out = self.config["output"]
            self.recorder = Recorder(out["width"], out["height"], out["fps"], self.config.get("recording"))
            self.engine.recorder = self.recorder
        names = {c.split(".", 1)[1] for c in changed if c.startswith("effects.")}
        options = {}
        if "colours" in changed:
            self.engine.colours = self.config["colours"]
            self.engine._cards = {}
            options["colours"] = self.config["colours"]
            names |= set(self.effects.effects)          # every effect uses the colours
        if names:
            options["effects"] = {n: self.config.get("effects", {}).get(n, {}) for n in names}
            self.effects.command("reload", "apply", options)
            if "slides" in names:
                # what you just set on the Settings page wins over earlier choices in the window
                saved = self.state.get("slides", {})
                for key in ("orientation", "animation", "frame", "tilt", "blur", "tint"):
                    saved.pop(key, None)
                save_state(self.state)
                self._apply_saved_slide_choices()
            if "map" in names and self.state.get("map_area"):
                self.effects.command("map", "choose", {"name": self.state["map_area"]})
        return restart

    def map_area(self, area: str) -> bool:
        """Europe, world or the Netherlands: remembered for next time."""
        if "map" not in self.effects.effects or area not in ("europe", "world", "netherlands"):
            return False
        self.state["map_area"] = area
        save_state(self.state)
        self.effects.command("map", "choose", {"name": area})
        return True

    def slide_option(self, key, value):
        if "slides" not in self.effects.effects:
            return False
        saved = self.state.setdefault("slides", {})
        if key == "deck":
            saved["deck"] = value
            self.effects.command("slides", "deck", {"name": value})
        elif key in ("orientation", "animation", "frame", "tilt", "blur", "tint"):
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
        options = {k: v for k, v in saved.items() if k in ("orientation", "animation", "frame", "tilt", "blur", "tint")}
        if options:
            self.effects.command("slides", "configure", {k: str(v) for k, v in options.items()})

    # ---- what the window shows --------------------------------------------
    def problems(self):
        e = self.engine
        found = [p for p in (e.output_error, getattr(e.source, "error", None), self.server_error) if p]
        found += [err.splitlines()[0] + " (details in surplylive.log)" for err in self.effects.load_errors]
        for fx in self.effects.effects.values():          # e.g. pre-show music that was not found
            for problem in (getattr(fx, "problem", None), getattr(getattr(fx, "player", None), "status", None)):
                if problem and problem not in found:
                    found.append(problem)
        if self.chat is not None and self.chat.status.startswith("allow"):
            found.append("SurplyLive cannot read the chat: macOS does not allow it. " + self.chat.status[0].upper()
                         + self.chat.status[1:] + ".")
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
            "chatDetails": self.chat.details() if self.chat is not None else [],
            "port": self.port,
            "problems": self.problems(),
            "recording": self.recording_info(),
            "liveSeconds": self._live_seconds(),
            "session": self.session.info(),
        }
        if "slides" in fx:
            data["slides"] = fx["slides"].summary()
        if "poll" in fx:
            data["poll"] = fx["poll"].summary()
        if "words" in fx:
            data["words"] = fx["words"].summary()
        if "quiz" in fx:
            data["quiz"] = fx["quiz"].summary()
        if "rating" in fx:
            data["rating"] = fx["rating"].summary()
        if "people" in fx:
            data["people"] = fx["people"].summary()
        if "guess" in fx:
            data["guess"] = fx["guess"].summary()
        if "choice" in fx:
            data["choice"] = fx["choice"].summary()
        if "standup" in fx:
            data["standup"] = fx["standup"].summary()
        if "wheel" in fx:
            data["wheel"] = fx["wheel"].summary()
            data["wheel"]["namesNote"] = self.chat.names_note if self.chat is not None else ""
        if "map" in fx:
            data["map"] = fx["map"].summary()
            area = data["map"]["area"]                 # changed by a Stream Deck key or a scene: remember it
            if area != self._map_seen:
                if self._map_seen is not None and area != self.state.get("map_area"):
                    self.state["map_area"] = area
                    save_state(self.state)
                self._map_seen = area
        if "sprint" in fx:
            data["sprint"] = {**fx["sprint"].summary(), **self.sprints.overview(), "jira": self.jira.public()}
        data["timeline"] = self.timelines.summary()
        fx_highlight = fx.get("highlight")
        if fx_highlight is not None and not fx_highlight.is_on() and self.highlighted is not None \
                and time.time() - self._highlighted_at > 1.0:
            with self._chat_lock:            # hidden by Clear all or the Me key: also deselect it
                if self.highlighted in self.queue:
                    self.queue.remove(self.highlighted)
                self.highlighted = None
        data["chatFeed"] = list(self.feed)[-120:]
        data["highlighted"] = self.highlighted
        data["queue"] = list(self.queue)
        data["suggested"] = {str(k): v for k, v in self.suggested.items()}
        data["answered"] = sorted(self.answered)
        data["run"] = self.clock.info()
        data["participants"] = self.participants()
        data["nativeWindow"] = self.webview is not None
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
        if "map" in fx:
            scene["map"] = {"area": fx["map"].area}
        if "words" in fx:
            scene["words"] = {"question": fx["words"].question}
        if "quiz" in fx:
            scene["quiz"] = {"n": fx["quiz"].index + 1}
        if "rating" in fx:
            scene["rating"] = {"question": fx["rating"].question, "again": False}
        if "sprint" in fx:
            scene["sprint"] = {"full": fx["sprint"].full, "moment": fx["sprint"].view if fx["sprint"].view in ("gallery", "stats", "confidence", "value") else ""}
        return self.timelines.clean_scene(scene)

    def open_path(self, what):
        """Open the settings file, slides folder, app folder or log in Finder/TextEdit."""
        import subprocess
        import sys
        targets = {"config": CONFIG_FILE, "slides": HERE / "slides", "folder": HERE,
                   "timelines": HERE / "timelines", "log": HERE / "surplylive.log",
                   "recordings": HERE / "recordings", "summaries": HERE / "summaries"}
        path = targets.get(what)
        if path is None or sys.platform != "darwin":
            return False
        if what in ("slides", "recordings", "summaries"):
            path.mkdir(exist_ok=True)
        if not path.exists():
            return False
        args = ["open", "-e", str(path)] if what in ("config", "log") else ["open", str(path)]
        subprocess.Popen(args)
        return True

    def shutdown(self):
        self._running = False
        if self.recorder.recording:           # never lose a recording when the app closes
            self.record(False)
        if self.chat is not None:
            self.chat.stop()
        if self.server is not None:
            self.server.shutdown()
        if self.remote_server is not None:
            self.remote_server.shutdown()
        self.engine.shutdown()
