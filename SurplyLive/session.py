"""Session summary: what happened during a session, as one page to share afterwards.

While SurplyLive runs, every few seconds it notes the results of the activities on screen (poll,
quiz, rating, word cloud, map), together with a picture of what the audience saw, the chat
messages you put on screen, the questions asked in the chat and how many people joined.
summary_html() turns that into a self-contained HTML page (pictures inside), easy to e-mail,
open in any browser or print as PDF.
"""
import base64
import html
import threading
import time
from datetime import datetime

import cv2

from settings import HERE

ACTIVITIES = ("poll", "choice", "quiz", "rating", "words", "map", "guess")


class SessionLog:
    def __init__(self, controller):
        self.c = controller
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        with self.lock:
            self.started = time.time()
            self.items = {}                 # key -> {"kind", "data", "image", "first", "last"}
            self.shown_messages = []        # chat messages you put on screen
            self.people_max = None
            self.on_air = 0.0               # seconds on air
            self.recordings = []
            self._last_tick = None

    # ---- collecting (called by the controller) ------------------------------------------------
    def shown(self, message):
        with self.lock:
            if not self.shown_messages or self.shown_messages[-1]["id"] != message["id"]:
                self.shown_messages.append({"id": message["id"], "name": message["name"], "text": message["text"],
                                            "time": message.get("time", "")})

    def recorded(self, name):
        with self.lock:
            if name and name not in self.recordings:
                self.recordings.append(name)

    def tick(self):
        now = time.time()
        fx = self.c.effects.effects
        engine = self.c.engine
        with self.lock:
            if self._last_tick is not None and engine.output_on:
                self.on_air += min(now - self._last_tick, 10)
            self._last_tick = now
            people = fx.get("people")
            if people is not None and people.count is not None:
                self.people_max = max(self.people_max or 0, people.count)
        for name in ACTIVITIES:
            effect = fx.get(name)
            if effect is None or not effect.is_on():
                continue
            try:
                data = effect.summary()
            except Exception:  # noqa: BLE001
                continue
            if not self._has_answers(name, data):
                continue
            key = (name, data.get("question") or data.get("area") or "", data.get("round", 1))
            covered = bool(fx.get("highlight") and fx["highlight"].is_on())   # a chat card on top of it
            with self.lock:
                item = self.items.get(key) or {"kind": name, "first": now}
                item.update({"data": data, "last": now})
                if not covered or not item.get("image") or item.get("covered"):
                    image = self._picture(engine.preview)
                    if image is not None:
                        item["image"], item["covered"] = image, covered
                self.items[key] = item

    @staticmethod
    def _has_answers(name, data):
        if name == "poll":
            return data.get("yes", 0) + data.get("no", 0) > 0
        if name == "quiz":
            return data.get("votes", 0) > 0
        if name == "rating":
            return data.get("answers", 0) > 0
        if name == "words":
            return data.get("words", 0) > 0
        if name == "map":
            return data.get("people", 0) > 0
        if name == "guess":
            return data.get("count", 0) > 0
        if name == "choice":
            return data.get("voters", 0) > 0
        return False

    @staticmethod
    def _picture(frame):
        if frame is None:
            return None
        small = cv2.resize(frame, (960, 540), interpolation=cv2.INTER_AREA)
        ok, jpg = cv2.imencode(".jpg", cv2.cvtColor(small, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 82])
        return jpg.tobytes() if ok else None

    def info(self) -> dict:
        with self.lock:
            return {"activities": len(self.items), "shown": len(self.shown_messages),
                    "since": datetime.fromtimestamp(self.started).strftime("%H:%M"),
                    "questions": len(self._questions())}

    def _questions(self):
        return [m for m in list(self.c.feed) if not m.get("history") and "?" in m["text"]]

    # ---- the page -----------------------------------------------------------------------------------
    def summary_html(self) -> str:
        with self.lock:
            items = sorted(self.items.values(), key=lambda it: it["first"])
            shown = list(self.shown_messages)
            people_max, on_air, recordings = self.people_max, self.on_air, list(self.recordings)
            started = self.started
        feed = [m for m in list(self.c.feed) if not m.get("history")]
        questions = [m for m in feed if "?" in m["text"]]
        chatters = len({m["name"] for m in feed})
        tl = self.c.timelines.summary()
        title = tl.get("name") or "Session"
        colours = self.c.config["colours"]
        e = html.escape
        date = datetime.fromtimestamp(started).strftime("%A %d %B %Y")
        span = f"{datetime.fromtimestamp(started).strftime('%H:%M')} to {datetime.now().strftime('%H:%M')}"

        logo = ""
        logo_path = HERE / str(self.c.config.get("effects", {}).get("logo", {}).get("file", "assets/logo.png"))
        if logo_path.is_file():
            logo = f'<img class="logo" src="data:image/png;base64,{base64.b64encode(logo_path.read_bytes()).decode()}" alt="">'

        stats = [("Participants", str(people_max) if people_max else "–"),
                 ("Time on air", f"{int(on_air // 60)} min" if on_air else "–"),
                 ("Chat messages", str(len(feed))), ("People in the chat", str(chatters)),
                 ("Activities", str(len(items)))]
        parts = [f'<div class="stat"><b>{e(v)}</b><span>{e(k)}</span></div>' for k, v in stats]

        sections = []
        for it in items:
            d = it["data"]
            img = (f'<img class="shot" src="data:image/jpeg;base64,{base64.b64encode(it["image"]).decode()}" alt="">'
                   if it.get("image") else "")
            body = self._section(it["kind"], d, e)
            sections.append(f'<section class="act">{img}<div class="res">{body}</div></section>')

        q_html = "".join(f'<li><b>{e(m["name"])}</b> {e(m["text"])}</li>' for m in questions) or "<li>No questions in the chat.</li>"
        s_html = "".join(f'<li><b>{e(m["name"])}</b> {e(m["text"])}</li>' for m in shown) or "<li>No chat messages were put on screen.</li>"
        rec_html = "".join(f"<li>{e(r)}</li>" for r in recordings)
        t_html = ""
        clock = getattr(self.c, "clock", None)
        if clock is not None and clock.started is not None:
            info = clock.info()
            actual = dict(clock.actual)
            if 0 <= info["index"] < len(tl.get("scenes") or []) and clock.scene_started is not None:
                actual[info["index"]] = actual.get(info["index"], 0) + clock._stage(time.time())
            rows = []
            for i, sc in enumerate(tl.get("scenes") or []):
                planned = float(sc.get("minutes") or 0) * 60
                took = actual.get(i)
                if took is None:
                    continue
                diff = took - planned
                note = "on time" if abs(diff) < 30 else (f"{round(diff / 60, 1)} min longer" if diff > 0 else f"{round(-diff / 60, 1)} min shorter")
                rows.append(f"<li><b>{i + 1}. {e(sc.get('name') or '')}</b> planned {int(planned // 60)}:{int(planned % 60):02d}, "
                            f"took {int(took // 60)}:{int(took % 60):02d} · {note}</li>")
            if rows:
                t_html = "".join(rows)
        wheel = self.c.effects.effects.get("wheel")
        winners = list(getattr(wheel, "winners", []) or [])
        w_html = "".join(f"<li><b>Spin {i}</b> {e(n)}</li>" for i, n in enumerate(winners, 1))

        return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(title)} · session summary</title>
<style>
:root {{ --marine:{colours['primary']}; --deep:{colours['deep']}; --accent:{colours['accent']}; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:#F3F6FA; color:#14243A; font:15px/1.5 -apple-system, "Segoe UI", Inter, Helvetica, Arial, sans-serif; }}
header {{ background:var(--deep); color:#fff; padding:44px 24px 36px; }}
.wrap {{ max-width:920px; margin:0 auto; }}
header .logo {{ height:44px; margin-bottom:18px; }}
header small {{ letter-spacing:.14em; text-transform:uppercase; font-weight:700; color:var(--accent); font-size:12px; }}
header h1 {{ margin:6px 0 4px; font-size:34px; line-height:1.15; }}
header p {{ margin:0; color:#C9D6E3; }}
.stats {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px; margin:-26px auto 0; padding:0 24px; max-width:968px; }}
.stat {{ background:#fff; border-radius:14px; padding:16px 18px; box-shadow:0 4px 18px rgba(6,30,54,.08); }}
.stat b {{ display:block; font-size:28px; color:var(--marine); }}
.stat span {{ color:#5A6B80; font-size:13px; }}
main {{ padding:28px 24px 50px; }}
h2 {{ font-size:20px; margin:34px 0 12px; color:var(--deep); }}
.act {{ background:#fff; border-radius:16px; overflow:hidden; box-shadow:0 4px 18px rgba(6,30,54,.07); margin-bottom:18px; }}
.shot {{ display:block; width:100%; }}
.res {{ padding:18px 22px 22px; }}
.res h3 {{ margin:0 0 2px; font-size:18px; }}
.kind {{ font-size:12px; letter-spacing:.12em; text-transform:uppercase; font-weight:700; color:var(--accent); }}
.bar {{ display:flex; align-items:center; gap:10px; margin:7px 0; font-size:14px; }}
.bar .t {{ width:190px; flex:none; }}
.bar .b {{ flex:1; height:12px; border-radius:6px; background:#E6ECF3; overflow:hidden; }}
.bar .b i {{ display:block; height:100%; background:var(--accent); border-radius:6px; }}
.bar.right .b i {{ background:#3EC878; }}
.bar .n {{ width:70px; text-align:right; color:#5A6B80; font-variant-numeric:tabular-nums; }}
.big {{ font-size:44px; font-weight:800; color:var(--marine); line-height:1.1; }}
.chips {{ display:flex; flex-wrap:wrap; gap:6px; margin-top:8px; }}
.chips span {{ background:#EAF1F8; border-radius:14px; padding:4px 11px; font-size:13px; }}
.chips span b {{ color:var(--marine); }}
ul.msgs {{ list-style:none; padding:0; margin:0; display:grid; gap:8px; }}
ul.msgs li {{ background:#fff; border-radius:12px; padding:12px 16px; box-shadow:0 2px 10px rgba(6,30,54,.05); }}
ul.msgs b {{ display:block; font-size:12.5px; color:var(--marine); }}
footer {{ color:#8496AB; font-size:12px; text-align:center; padding:0 24px 40px; }}
@media print {{ body {{ background:#fff; }} .act, .stat, ul.msgs li {{ box-shadow:none; border:1px solid #E1E8F0; break-inside:avoid; }} }}
</style></head><body>
<header><div class="wrap">{logo}<small>Session summary</small><h1>{e(title)}</h1><p>{e(date)} · {e(span)}</p></div></header>
<div class="stats">{''.join(parts)}</div>
<main class="wrap">
{('<h2>What we did together</h2>' + ''.join(sections)) if sections else ''}
<h2>Messages on screen</h2><ul class="msgs">{s_html}</ul>
<h2>Questions from the chat</h2><ul class="msgs">{q_html}</ul>
{('<h2>Timing</h2><ul class="msgs">' + t_html + '</ul>') if t_html else ''}
{('<h2>Picked by the wheel</h2><ul class="msgs">' + w_html + '</ul>') if w_html else ''}
{('<h2>Recording</h2><ul class="msgs">' + rec_html + '</ul>') if rec_html else ''}
</main>
<footer>Made with SurplyLive</footer>
</body></html>"""

    @staticmethod
    def _bars(rows, right_index=None):
        total = max(1, sum(n for _t, n in rows))
        out = []
        for i, (text, n) in enumerate(rows):
            pct = round(100 * n / total)
            cls = "bar right" if i == right_index else "bar"
            out.append(f'<div class="{cls}"><span class="t">{text}</span><span class="b"><i style="width:{pct}%"></i></span>'
                       f'<span class="n">{n} · {pct}%</span></div>')
        return "".join(out)

    def _section(self, kind, d, e):
        if kind == "poll":
            return (f'<span class="kind">Poll</span><h3>{e(d["question"])}</h3>'
                    + self._bars([("Yes", d["yes"]), ("No", d["no"])]))
        if kind == "quiz":
            rows = [(e(f"{'ABCDEF'[i]}. {a}" + (" ✓" if i == d.get("correct") else "")), d["counts"][i])
                    for i, a in enumerate(d["answers"])]
            right = ""
            if d.get("correct") is not None:
                names = ", ".join(e(n) for n in d.get("right", [])[:12])
                more = d.get("rightCount", 0) - min(12, len(d.get("right", [])))
                right = (f'<p><b>{d.get("rightCount", 0)} of {d.get("votes", 0)} right</b>'
                         + (f" · fastest: {names}" + (f" and {more} more" if more > 0 else "") if names else "") + "</p>")
            return f'<span class="kind">Quiz</span><h3>{e(d["question"])}</h3>' + self._bars(rows, d.get("correct")) + right
        if kind == "rating":
            before = d.get("before")
            change = ""
            if before:
                delta = d["average"] - before["avg"]
                change = f'<p>Before: <b>{before["avg"]:.1f}</b> ({before["n"]} answers) · change <b>{"+" if delta >= 0 else ""}{delta:.1f}</b></p>'
            spread = " ".join(f'<span>{d["min"] + i}: <b>{n}</b></span>' for i, n in enumerate(d.get("spread", [])) if n)
            return (f'<span class="kind">Rating · round {d.get("round", 1)}</span><h3>{e(d["question"])}</h3>'
                    f'<div class="big">{d["average"]:.1f}</div><p>average of {d["answers"]} answers, from {d["min"]} to {d["max"]}</p>'
                    f'{change}<div class="chips">{spread}</div>')
        if kind == "words":
            chips = "".join(f'<span>{e(t["word"])} <b>{t["count"]}</b></span>' for t in d.get("top", []))
            return (f'<span class="kind">Word cloud</span><h3>{e(d["question"])}</h3>'
                    f'<p>{d.get("people", 0)} answers · {d.get("words", 0)} different words</p><div class="chips">{chips}</div>')
        if kind == "map":
            chips = "".join(f'<span>{e(t["name"])} <b>{t["count"]}</b></span>' for t in d.get("top", []))
            area = {"europe": "Europe", "world": "the world", "netherlands": "the Netherlands"}.get(d.get("area"), "")
            return (f'<span class="kind">Live map · {e(area)}</span><h3>Where everyone joined from</h3>'
                    f'<p>{d.get("people", 0)} people from {d.get("places", 0)} places</p><div class="chips">{chips}</div>')
        if kind == "choice":
            rows = [(e(o["text"]), o["count"]) for o in d.get("options", [])]
            return (f'<span class="kind">Poll</span><h3>{e(d["question"])}</h3>' + self._bars(rows)
                    + f'<p>{d.get("voters", 0)} people answered{" (more than one answer allowed)" if d.get("multi") else ""}</p>')
        if kind == "guess":
            won = d.get("winner")
            lines = (f'<p><b>Closest: {e(won["name"])}</b>, {e(won["guess"])} ({e(won["off"])})</p>' if won else "")
            lines += "".join(f'<p>{i}. {e(r["name"])}, {e(r["guess"])} ({e(r["off"])})</p>'
                             for i, r in enumerate(d.get("runners") or [], 2))
            return (f'<span class="kind">Guess the number</span><h3>{e(d["question"] or "Guess the number")}</h3>'
                    f'<p>The answer: <b>{e(d["answer"])}</b> · {d.get("count", 0)} guesses</p>' + lines)
        return ""
