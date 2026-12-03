"""The tiny local web server (only reachable from this Mac, 127.0.0.1).

It serves the SurplyLive control window (the ui/ folder) and the addresses your
Stream Deck uses:

  /effect/<name>          press the effect (toggle or trigger)
  /effect/<name>/on       switch on      /effect/<name>/off   switch off
  /effect/<name>/<extra>  extra actions, e.g. /effect/slides/next
  /clear                  remove every effect
  /status                 which effects are on (JSON)
  /timeline/next          next scene of the current presentation
  /timeline/prev          previous scene      /timeline/first   back to scene 1
  /timeline/go?n=3        jump to scene 3
  /timeline/switch        next presentation   /timeline/switch?name=Workshop   a named one
  /chat/next              next selected question (hides and deselects the one on screen)
  /chat/hide              hide the question on screen (and deselect it)
  /chat/latest            show the newest chat message on screen
  /chat/question          show the newest chat message with a question mark
  /sprint/<action>        Road to success: toggle, show, hide, checkin, next, celebrate, mode,
                          fullscreen, gallery, stats, confidence, value, vote, save, jira (save today's check-in from the stories)

The control window also uses /api/... addresses. The ones that change your camera
or output only answer the window itself (they need a special header that other
web pages cannot send).

Remote control (iPad / phone on the same Wi-Fi): when switched on, a second server listens on
the network (port + 1). It only answers devices that bring the secret key from the QR code;
it never opens folders on this Mac and cannot change the remote control settings.
"""
import hmac
import json
import mimetypes
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlparse

import cv2

HERE = Path(__file__).resolve().parent
STATIC = {"ui": HERE / "ui", "fonts": HERE / "fonts", "assets": HERE / "assets"}
PREVIEW_SIZE = (960, 540)
PREVIEW_FPS = 15


NOT_PAIRED = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>SurplyLive</title></head>
<body style="background:#0D1926;color:#EAF1F8;font:16px -apple-system,system-ui,sans-serif;display:grid;
place-items:center;height:100vh;margin:0;text-align:center;padding:24px">
<div><h1 style="font-size:22px">SurplyLive remote control</h1>
<p>This device is not connected (yet).<br>On your Mac, open SurplyLive, menu &gt; Remote control,
and scan the QR code with this device's camera.</p></div></body></html>"""


def start_server(controller, port: int, remote: bool = False):
    """Start in the background. Returns (server, None) or (None, error message).
    remote=True: the Wi-Fi server for an iPad or phone (needs the secret key)."""
    manager = controller.effects
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _key_ok(self, options):
            """Remote: the key from the QR code, in the address or (after the first visit) a cookie."""
            key = controller.remote_key or ""
            given = options.get("key") or ""
            for part in (self.headers.get("Cookie") or "").split(";"):
                name, _, value = part.strip().partition("=")
                if name == "surplylive_key" and not given:
                    given = value
            return bool(key) and hmac.compare_digest(given.encode(), key.encode())

        # ---- replies -------------------------------------------------------
        def _reply(self, code, body, kind="application/json"):
            data = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", kind if kind.startswith("image") else f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            if remote and getattr(self, "_set_cookie", False):
                self.send_header("Set-Cookie", f"surplylive_key={controller.remote_key}; Path=/; "
                                               "Max-Age=31536000; HttpOnly; SameSite=Strict")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def _json(self, code, obj):
            self._reply(code, json.dumps(obj))

        def _file(self, folder, name):
            base = STATIC[folder]
            path = (base / name).resolve()
            if base.resolve() not in path.parents or not path.is_file():
                return self._json(404, {"ok": False, "error": "not found"})
            kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if path.suffix == ".woff2":
                kind = "font/woff2"
            self._reply(200, path.read_bytes(), kind)

        def _preview_stream(self):
            """Motion-JPEG: a steady stream of small pictures for the preview."""
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                while controller.engine is not None:
                    frame = controller.engine.preview
                    if frame is not None:                # smaller over Wi-Fi
                        small = cv2.resize(frame, (640, 360) if remote else PREVIEW_SIZE, interpolation=cv2.INTER_AREA)
                        ok, jpg = cv2.imencode(".jpg", cv2.cvtColor(small, cv2.COLOR_RGB2BGR),
                                               [cv2.IMWRITE_JPEG_QUALITY, 70 if remote else 82])
                        if ok:
                            data = jpg.tobytes()
                            self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                                             + str(len(data)).encode() + b"\r\n\r\n" + data + b"\r\n")
                            self.wfile.flush()
                    time.sleep(1 / (10 if remote else PREVIEW_FPS))
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        def _body(self, limit=65536):
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            if length > limit:
                self.rfile.read(length)                       # too big: read it away, and refuse it
                return {"_too_big": True}
            try:
                return json.loads(self.rfile.read(length) or b"{}")
            except ValueError:
                return {}

        # ---- routes --------------------------------------------------------
        def _handle(self):
            url = urlparse(self.path)
            parts = [p for p in url.path.split("/") if p]
            options = dict(parse_qsl(url.query))
            if remote:
                if not self._key_ok(options):
                    return self._reply(403, NOT_PAIRED, "text/html") if not parts else \
                        self._json(403, {"ok": False, "error": "not connected: scan the QR code again"})
                self._set_cookie = "key" in options
                if parts[:2] in (["api", "open"], ["api", "remote"]) or parts[:1] == ["remote"]:
                    return self._json(403, {"ok": False, "error": "only on the Mac itself"})
            elif self.headers.get("Host", "") not in allowed_hosts:
                return self._json(403, {"ok": False, "error": "use http://127.0.0.1"})

            if not parts:
                return self._file("ui", "studio.html")
            if parts == ["classic"]:                       # the previous window, as a fallback
                return self._file("ui", "index.html")
            if parts[0] in STATIC and len(parts) == 2:
                return self._file(parts[0], parts[1])
            if parts == ["summary"]:                       # the session summary page (live)
                return self._reply(200, controller.session.summary_html(), "text/html")
            if parts == ["status"]:
                return self._json(200, {"effects": manager.status()})
            if parts == ["clear"]:
                manager.command("clear")
                return self._json(200, {"ok": True, "done": "clear"})
            if parts[0] == "effect" and len(parts) in (2, 3):
                action = parts[2].lower() if len(parts) == 3 else "press"
                if not action.isalpha():
                    return self._json(400, {"ok": False, "error": "unknown action"})
                if manager.command(parts[1], "press" if action == "toggle" else action, options):
                    return self._json(200, {"ok": True, "effect": parts[1], "action": action})
                return self._json(404, {"ok": False, "error": f"no effect '{parts[1]}'",
                                        "effects": list(manager.effects)})
            if parts[0] == "record" and len(parts) in (1, 2):      # Stream Deck: /record, /record/start, /record/stop
                on = None if len(parts) == 1 else {"start": True, "on": True, "stop": False, "off": False}.get(parts[1])
                if len(parts) == 2 and on is None:
                    return self._json(404, {"ok": False, "error": "use /record, /record/start or /record/stop"})
                return self._json(200, {"ok": True, **controller.record(on)})
            if parts[0] == "chat" and len(parts) == 2:
                if parts[1] == "next":
                    ok = controller.next_question()
                    return self._json(200, {"ok": ok, "shown": ok})
                if parts[1] == "latest":
                    ok = controller.highlight_latest()
                elif parts[1] == "question":
                    ok = controller.highlight_latest(question_only=True)
                elif parts[1] == "hide":
                    controller.hide_highlight()
                    ok = True
                else:
                    return self._json(404, {"ok": False, "error": "unknown chat action"})
                return self._json(200 if ok else 409, {"ok": ok})
            if parts[0] == "timeline" and len(parts) == 2:
                return self._timeline(parts[1], options)
            if parts[0] == "sprint" and len(parts) == 2:          # Stream Deck: /sprint/checkin and the like
                result = controller.sprint_action(parts[1].lower(), options)
                return self._json(200 if result.get("ok") else 409, result)
            if parts[0] == "api":
                return self._api(parts[1:], options)
            return self._json(404, {"ok": False, "error": "unknown address"})

        def _timeline(self, action, options):
            tl = controller.timelines
            if action == "hold":                          # Stream Deck: pause / continue the stage timer
                held = controller.clock.hold()
                return self._json(200, {"ok": True, "held": held})
            if action == "next":
                ok = tl.next()
            elif action in ("prev", "previous", "back"):
                ok = tl.prev()
            elif action in ("first", "restart"):
                ok = tl.go(0)
            elif action == "go":
                try:
                    ok = tl.go(int(options.get("n", 1)) - 1)
                except ValueError:
                    ok = False
            elif action == "switch":
                ok = tl.select(options["name"]) if options.get("name") else tl.switch_next()
            else:
                return self._json(404, {"ok": False, "error": "unknown timeline action"})
            info = tl.summary()
            scene = info["scenes"][info["index"]]["name"] if 0 <= info["index"] < len(info["scenes"]) else None
            return self._json(200 if ok else 409, {"ok": ok, "presentation": info["name"],
                                                   "scene": scene, "number": info["index"] + 1})

        def _api(self, parts, options):
            if parts == ["state"]:
                data = controller.snapshot()
                data["remoteView"] = remote
                return self._json(200, data)
            if parts == ["remote"] and not remote and self.command == "GET":
                return self._json(200, controller.remote_info())
            if parts == ["remote", "qr.svg"] and not remote:
                svg = controller.remote_qr_svg()
                return self._reply(200, svg, "image/svg+xml") if svg else self._json(404, {"ok": False})
            if parts == ["preview.mjpg"]:
                return self._preview_stream()
            if parts == ["slides", "thumb"]:
                slides = manager.effects.get("slides")
                try:
                    jpg = slides.thumbnail(int(options.get("i", -1))) if slides else None
                except ValueError:
                    jpg = None
                return self._reply(200, jpg, "image/jpeg") if jpg else self._json(404, {"ok": False})
            if parts == ["timeline", "capture"]:
                return self._json(200, controller.capture_scene())
            if parts == ["settings"] and self.command == "GET":
                import settings_page
                try:
                    return self._json(200, {"ok": True, **settings_page.describe()})
                except settings_page.SettingsError as exc:
                    return self._json(200, {"ok": False, "error": str(exc)})
            # Everything below changes things: only for the SurplyLive window itself.
            if self.command != "POST" or self.headers.get("X-SurplyLive") != "1":
                return self._json(403, {"ok": False, "error": "only the SurplyLive window can do this"})
            body = self._body(8 * 1024 * 1024 if parts in (["sprints", "import"], ["sprints", "value"]) else 65536)
            if body.get("_too_big"):
                return self._json(413, {"ok": False, "error": "That is too big to read (over 8 MB)."})
            if parts[:1] == ["sprints"] and len(parts) == 2:
                if parts[1] == "action":
                    result = controller.sprint_action(str(body.get("action", "")), body.get("options") or {})
                    return self._json(200 if result.get("ok") else 409, result)
                try:
                    result = controller.sprint_api(parts[1], body)
                except (KeyError, ValueError, TypeError) as exc:
                    return self._json(400, {"ok": False, "error": str(exc).strip("'") or "That did not work."})
                return self._json(200, {"ok": True, **result})
            if parts == ["live"]:
                controller.set_live(bool(body.get("on")))
            elif parts == ["camera"]:
                if not controller.choose_camera(str(body.get("name", ""))):
                    return self._json(404, {"ok": False, "error": "no such camera"})
            elif parts == ["cameras", "refresh"]:
                controller.refresh_cameras(select=controller.camera_name)
                manager.command("slides", "rescan") if "slides" in manager.effects else None
            elif parts == ["timer"]:
                controller.set_timer(body.get("minutes", 5))
            elif parts == ["settings"]:
                import settings_page
                try:
                    result = settings_page.save(body.get("changes") or [])
                except settings_page.SettingsError as exc:
                    return self._json(400, {"ok": False, "error": str(exc)})
                restart = controller.apply_settings(result["changed"])
                return self._json(200, {"ok": True, "changed": result["changed"], "restart": restart})
            elif parts == ["summary", "save"]:
                name = controller.save_summary()
                opened = controller.open_summary(saved=True) if not remote else False
                return self._json(200, {"ok": True, "file": name, "opened": opened})
            elif parts == ["summary", "open"]:
                return self._json(200, {"ok": True, "opened": controller.open_summary() if not remote else False})
            elif parts == ["summary", "new"]:
                controller.session.reset()
            elif parts == ["record"]:
                return self._json(200, {"ok": True, **controller.record(body.get("on"))})
            elif parts == ["remote"]:
                return self._json(200, controller.set_remote(bool(body.get("on")), bool(body.get("newKey"))))
            elif parts == ["map", "area"]:
                if not controller.map_area(str(body.get("area"))):
                    return self._json(400, {"ok": False, "error": "unknown map"})
            elif parts == ["slides", "option"]:
                if not controller.slide_option(str(body.get("key")), body.get("value")):
                    return self._json(400, {"ok": False, "error": "unknown option"})
            elif parts == ["timeline", "save"]:
                ok, message = controller.timelines.save(body.get("timeline") or {}, body.get("oldName"))
                if not ok:
                    return self._json(400, {"ok": False, "error": message})
            elif parts == ["timeline", "delete"]:
                ok, message = controller.timelines.delete(str(body.get("name", "")))
                if not ok:
                    return self._json(400, {"ok": False, "error": message})
            elif parts == ["timeline", "select"]:
                if not controller.timelines.select(str(body.get("name", ""))):
                    return self._json(404, {"ok": False, "error": "no such presentation"})
            elif parts == ["chat", "highlight"]:
                try:
                    ok = controller.highlight(int(body.get("id", -1)))
                except (TypeError, ValueError):
                    ok = False
                if not ok:
                    return self._json(404, {"ok": False, "error": "no such message"})
            elif parts == ["chat", "suggest"]:
                try:
                    ok = controller.suggest(int(body.get("id", -1)), "co-host" if remote else "you")
                except (TypeError, ValueError):
                    ok = False
                if not ok:
                    return self._json(404, {"ok": False, "error": "no such message"})
            elif parts == ["chat", "select"]:
                try:
                    ok = controller.toggle_select(int(body.get("id", -1)))
                except (TypeError, ValueError):
                    ok = False
                if not ok:
                    return self._json(404, {"ok": False, "error": "no such message"})
            elif parts == ["chat", "answered"]:
                try:
                    ok = controller.mark_answered(int(body.get("id", -1)))
                except (TypeError, ValueError):
                    ok = False
                if not ok:
                    return self._json(404, {"ok": False, "error": "no such message"})
            elif parts == ["run", "hold"]:
                return self._json(200, {"ok": True, "held": controller.clock.hold(body.get("on"))})
            elif parts == ["session", "end"]:
                return self._json(200, {"ok": True, **controller.end_session()})
            elif parts == ["chat", "next"]:
                controller.next_question()
            elif parts == ["chat", "hide"]:
                controller.hide_highlight()
            elif parts == ["window", "chat"]:
                if not controller.open_chat_window():
                    return self._json(409, {"ok": False, "error": "no native window"})
            elif parts == ["timeline", "try"]:
                controller.timelines.apply(body.get("scene") or {})
            elif parts == ["open"]:
                if not controller.open_path(str(body.get("what"))):
                    return self._json(404, {"ok": False, "error": "could not open that"})
            else:
                return self._json(404, {"ok": False, "error": "unknown address"})
            return self._json(200, {"ok": True})

        do_GET = do_POST = do_HEAD = _handle

        def log_message(self, *_args):
            pass  # keep quiet

    try:
        server = ThreadingHTTPServer(("0.0.0.0" if remote else "127.0.0.1", port), Handler)
    except OSError as exc:
        if remote:
            return None, f"Remote control: port {port} is busy ({exc.strerror})."
        return None, f"Web address port {port} is busy ({exc.strerror}). Is SurplyLive already open?"
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, None
