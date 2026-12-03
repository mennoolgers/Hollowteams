"""Sprints: the team's sprint progress, for the Road to success scene.

Everything is stored locally in sprints.json in the SurplyLive folder (no Jira connection, no
admin rights needed). Scoring is at team level only: no names of people are read or stored.

A sprint:
  {"id", "name", "goal", "start": "2026-12-01", "end": "2026-12-12", "committed": 40,
   "created": "2026-11-30T10:00:00", "status": "active" | "closed",
   "stories": {"SL-101": {"key", "title", "points", "status", "resolved": "2026-12-03" | ""}},
   "checkins": [{"date", "done", "remaining", "scope", "closed": ["SL-101", ...]}]}

The calculations (ideal line on working days, the team's current numbers, forecast, weather)
are plain functions, so they are easy to test (tests/test_sprints.py).
"""
import json
import math
import threading
import uuid
from datetime import date, datetime, timedelta

from settings import HERE

DATA_FILE = HERE / "sprints.json"
DEFAULT_SETTINGS = {
    "done_statuses": ["Done", "Closed", "Resolved"],
    "cloudy_behind": 0.0,      # behind the ideal line by more than this share of the commitment: cloudy
    "storm_behind": 0.15,      # behind by more than this share: storm
    "mode": "burndown",        # or "burnup"
    "mapping": {},             # remembered column mapping for paste / CSV import
}


# ---------------------------------------------------------------- dates and working days
def to_date(value):
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    return date.fromisoformat(str(value)[:10])


def working_days(start, end):
    """Monday to Friday from start to end (both included)."""
    start, end = to_date(start), to_date(end)
    days, d = [], start
    while d <= end:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days


def workdays_between(after, until):
    """Working days later than `after`, up to and including `until`."""
    after, until = to_date(after), to_date(until)
    return sum(1 for d in working_days(after + timedelta(days=1), until)) if until > after else 0


# ---------------------------------------------------------------- the ideal line
def ideal_remaining(sprint, day):
    """Points that should still be open on `day`: from the commitment on the start date to zero
    on the end date, going down on working days only (a weekend keeps Friday's value)."""
    committed = float(sprint.get("committed") or 0)
    days = working_days(sprint["start"], sprint["end"])
    day = to_date(day)
    if not days or day < days[0]:
        return committed
    if day >= days[-1]:
        return 0.0
    if len(days) == 1:
        return 0.0
    passed = sum(1 for d in days if d <= day) - 1           # working days since the first one
    return committed * (1 - passed / (len(days) - 1))


def ideal_line(sprint):
    """[(date, points remaining)] for every calendar day of the sprint."""
    start, end = to_date(sprint["start"]), to_date(sprint["end"])
    out, d = [], start
    while d <= end:
        out.append((d, ideal_remaining(sprint, d)))
        d += timedelta(days=1)
    return out


# ---------------------------------------------------------------- the team's numbers
def done_statuses(settings):
    return {s.strip().lower() for s in (settings or {}).get("done_statuses") or DEFAULT_SETTINGS["done_statuses"]}


def story_done(story, settings=None):
    """Done when it has a resolved date, or a status in the done list."""
    return bool(story.get("resolved")) or str(story.get("status") or "").strip().lower() in done_statuses(settings)


def from_stories(sprint, day=None, settings=None):
    """(done, scope, done keys) on `day` from the stories, or None when there are no stories."""
    stories = list((sprint.get("stories") or {}).values())
    if not stories:
        return None
    day = to_date(day) if day else None
    scope = sum(float(s.get("points") or 0) for s in stories)
    done, keys = 0.0, []
    for s in stories:
        if not story_done(s, settings):
            continue
        resolved = s.get("resolved")
        if day is not None and resolved and to_date(resolved) > day:
            continue                                          # resolved later than that day
        done += float(s.get("points") or 0)
        keys.append(s["key"])
    return done, scope, keys


def current(sprint, today=None, settings=None):
    """The team's numbers now: done, remaining, scope, days left (working days after today)."""
    today = to_date(today or date.today())
    log = sprint.get("checkins") or []
    from_log = log[-1] if log else None
    calc = from_stories(sprint, today, settings)
    if calc is not None:
        done, scope, _keys = calc
        if from_log and from_log.get("source") == "manual" and to_date(from_log["date"]) >= today:
            done, scope = float(from_log["done"]), float(from_log["scope"])
    elif from_log:
        done, scope = float(from_log["done"]), float(from_log["scope"])
    else:
        done, scope = 0.0, float(sprint.get("committed") or 0)
    end = to_date(sprint["end"])
    return {"done": round(done, 2), "remaining": round(max(0.0, scope - done), 2), "scope": round(scope, 2),
            "daysLeft": workdays_between(today, end), "ideal": round(ideal_remaining(sprint, today), 2)}


def actual_line(sprint, today=None, settings=None):
    """[(date, done, remaining, scope)] for the chart: per day from the stories' resolved dates
    when there are any, otherwise the check-in log (manual entries)."""
    today = to_date(today or date.today())
    start, end = to_date(sprint["start"]), to_date(sprint["end"])
    stories = list((sprint.get("stories") or {}).values())
    if stories and any(s.get("resolved") for s in stories):
        out, d = [], start
        while d <= min(today, end):
            done, scope, _k = from_stories(sprint, d, settings)
            out.append((d, done, max(0.0, scope - done), scope))
            d += timedelta(days=1)
        return out
    out = [(start, 0.0, float(sprint.get("committed") or 0), float(sprint.get("committed") or 0))]
    for c in sprint.get("checkins") or []:
        d = to_date(c["date"])
        if d < start:
            continue
        if out and out[-1][0] == d:
            out.pop()
        out.append((d, float(c["done"]), float(c["remaining"]), float(c["scope"])))
    return out


# ---------------------------------------------------------------- forecast and weather
def forecast(sprint, today=None, settings=None):
    """Project the average pace so far to the end date; a plain message for the screen."""
    today = to_date(today or date.today())
    now = current(sprint, today, settings)
    start, end = to_date(sprint["start"]), to_date(sprint["end"])
    elapsed = max(1, len([d for d in working_days(start, min(today, end))]))
    left = now["daysLeft"]
    pace = now["done"] / elapsed                              # points per working day so far
    remaining = now["remaining"]
    out = {"pace": round(pace, 2), "perWeek": round(pace * 5, 1), "daysLeft": left, "finish": None,
           "daysEarly": None, "needPerWeek": None}
    if remaining <= 0:
        out["message"] = "Sprint goal reached!"
        out["daysEarly"] = left
        return out
    if left <= 0:
        out["message"] = f"The sprint has ended with {fmt(remaining)} points to go"
        return out
    needed_per_day = remaining / left
    if pace > 0:
        days_needed = remaining / pace
        out["finish"] = add_workdays(today, math.ceil(days_needed)).isoformat()
        early = left - days_needed
        out["daysEarly"] = round(early, 1)
        if early >= 0.5:
            n = int(early + 0.5)
            out["message"] = f"At this pace we finish {n} day{'s' if n != 1 else ''} early"
            return out
        if early > -0.5:
            out["message"] = "At this pace we finish right on time"
            return out
    extra = (needed_per_day - pace) * 5
    out["needPerWeek"] = round(extra, 1)
    n = math.ceil(extra - 1e-9)
    out["message"] = f"We need {n} more point{'s' if n != 1 else ''} per week to make it" if pace > 0 else \
        f"We need {math.ceil(needed_per_day * 5 - 1e-9)} points per week to make it"
    return out


def add_workdays(day, n):
    d = to_date(day)
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def weather(sprint, today=None, settings=None):
    """'sunny' on or ahead of the ideal line, 'cloudy' a little behind, 'storm' far behind.
    'Behind' is measured in points, as a share of the commitment."""
    settings = {**DEFAULT_SETTINGS, **(settings or {})}
    now = current(sprint, today, settings)
    base = float(sprint.get("committed") or 0) or now["scope"] or 1.0
    behind = (now["remaining"] - now["ideal"]) / base
    if behind <= float(settings["cloudy_behind"]) + 1e-9:
        return "sunny"
    if behind <= float(settings["storm_behind"]) + 1e-9:
        return "cloudy"
    return "storm"


def fmt(n):
    n = float(n)
    return str(int(n)) if n == int(n) else f"{n:.1f}"


# ---------------------------------------------------------------- storage
# ---------------------------------------------------------------- what the Road to success scene draws
def workday_index(sprint, day):
    """The position of `day` on the road: 0 on the first working day, a weekend counts as Friday."""
    days = working_days(sprint["start"], sprint["end"])
    if not days:
        return 0
    n = sum(1 for d in days if d <= to_date(day)) - 1
    return max(0, min(len(days) - 1, n))


def _point(sprint, day, done, remaining, scope):
    return {"i": workday_index(sprint, day), "date": to_date(day).isoformat(), "done": round(float(done), 2),
            "remaining": round(float(remaining), 2), "scope": round(float(scope), 2),
            "ideal": round(ideal_remaining(sprint, day), 2)}


def checkin_moment(sprint, today, settings=None):
    """The check-in moment: from the last check-in before today (or the sprint start) to now, with
    the stories closed in between as cards, and whether to celebrate at the end."""
    today = to_date(today)
    now = current(sprint, today, settings)
    earlier = [c for c in sprint.get("checkins") or [] if to_date(c["date"]) < today]
    committed = float(sprint.get("committed") or 0)
    if earlier:
        c = earlier[-1]
        frm = _point(sprint, c["date"], c["done"], c["remaining"], c["scope"])
    else:
        frm = _point(sprint, sprint["start"], 0, committed, committed)
    to = _point(sprint, min(today, to_date(sprint["end"])), now["done"], now["remaining"], now["scope"])
    counted = set()
    for c in earlier:
        counted.update(c.get("closed") or [])
    calc = from_stories(sprint, today, settings)
    stories = sprint.get("stories") or {}
    keys = [k for k in (calc[2] if calc else []) if k not in counted]
    keys.sort(key=lambda k: (stories[k].get("resolved") or "9999", k))
    cards = [{"key": k, "title": stories[k].get("title") or k, "points": float(stories[k].get("points") or 0)}
             for k in keys]
    behind_before = frm["remaining"] > frm["ideal"] + 1e-6
    ahead_now = to["remaining"] <= to["ideal"] + 1e-6
    reached = to["remaining"] <= 0 < frm["remaining"]
    return {"from": frm, "to": to, "cards": cards, "celebrate": bool(reached or (behind_before and ahead_now)),
            "reached": bool(to["remaining"] <= 0 and to["scope"] > 0)}


def sprint_result(sprint, settings=None):
    """How a (closed) sprint ended: points done, how many working days early it finished, and how
    close it stayed to the ideal line (for the gallery's team records)."""
    end = to_date(sprint["end"])
    line = actual_line(sprint, end, settings)
    final = current(sprint, end, settings)
    committed = float(sprint.get("committed") or 0) or final["scope"] or 1.0
    finished = next((to_date(d) for d, _done, rem, _sc in line if rem <= 0), None)
    early = workdays_between(finished, end) if finished else None
    gaps = [abs(rem - ideal_remaining(sprint, d)) / committed for d, _done, rem, _sc in line]
    return {"done": round(final["done"], 2), "scope": round(final["scope"], 2), "remaining": round(final["remaining"], 2),
            "early": early, "steadiness": round(sum(gaps) / len(gaps), 4) if gaps else None}


def mini_road(sprint, settings=None):
    """A small road for the gallery: the ideal line and the actual points, as (workday index, remaining)."""
    days = working_days(sprint["start"], sprint["end"])
    pts = {}
    for d, _done, rem, _sc in actual_line(sprint, to_date(sprint["end"]), settings):
        pts[workday_index(sprint, d)] = rem
    return {"n": len(days), "committed": float(sprint.get("committed") or 0),
            "actual": sorted(pts.items())}


def gallery(sprints_list, settings=None, limit=4):
    """The latest closed sprints (oldest first) with their results and the team records:
    most points, earliest finish, steadiest road."""
    closed = sorted((s for s in sprints_list if s.get("status") == "closed"), key=lambda s: s["end"])[-limit:]
    tiles = []
    for s in closed:
        r = sprint_result(s, settings)
        tiles.append({"id": s["id"], "name": s["name"], "goal": s.get("goal") or "",
                      "committed": float(s.get("committed") or 0), **r, "road": mini_road(s, settings), "badges": []})
    if tiles:
        best = max(tiles, key=lambda t: t["done"])
        if best["done"] > 0:
            best["badges"].append("Most points")
        early = [t for t in tiles if t["early"] is not None]
        if early:
            max(early, key=lambda t: (t["early"], t["done"]))["badges"].append("Fastest finish")
        steady = [t for t in tiles if t["steadiness"] is not None]
        if len(steady) > 1:
            min(steady, key=lambda t: t["steadiness"])["badges"].append("Steadiest road")
    return tiles


# ---------------------------------------------------------------- team statistics (never per person)
def _done_on(line, day):
    """Points done by the end of `day`, from an actual line [(date, done, rem, scope)]."""
    value = 0.0
    for d, done, _rem, _sc in line:
        if to_date(d) <= day:
            value = done
        else:
            break
    return value


def team_stats(sprint, today, settings=None, sprints_list=()):
    """How the whole team is doing: this week against last week, points per working day, the best
    day, a streak, the biggest story, and this sprint against earlier ones. No names of people."""
    today = to_date(today)
    start, end = to_date(sprint["start"]), to_date(sprint["end"])
    until = min(today, end)
    line = actual_line(sprint, today, settings)
    days = working_days(start, end)
    # points per working day (a weekend's progress counts on the Friday before it)
    per_day, prev = [], 0.0
    for d in days:
        if d > until:
            per_day.append(None)                        # still to come
            continue
        nxt = d + timedelta(days=1)
        while nxt.weekday() >= 5 and nxt <= until:
            nxt += timedelta(days=1)
        total = _done_on(line, nxt - timedelta(days=1))
        per_day.append(round(max(0.0, total - prev), 2))
        prev = max(prev, total)
    week_now = _done_on(line, today) - _done_on(line, today - timedelta(days=7))
    week_before = _done_on(line, today - timedelta(days=7)) - _done_on(line, today - timedelta(days=14))
    if today - timedelta(days=7) < start:              # the sprint is younger than a week
        week_now = _done_on(line, today)
        week_before = None
    elif today - timedelta(days=14) < start:
        week_before = _done_on(line, today - timedelta(days=7))
    stories = sprint.get("stories") or {}
    done_stories = [x for x in stories.values() if story_done(x, settings) and
                    (not x.get("resolved") or to_date(x["resolved"]) <= today)]
    week_ago = today - timedelta(days=7)
    closed_week = [x for x in done_stories if x.get("resolved") and to_date(x["resolved"]) > week_ago]
    biggest = max(done_stories, key=lambda x: float(x.get("points") or 0), default=None)
    filled = [(i, v) for i, v in enumerate(per_day) if v is not None]
    best = max(filled, key=lambda iv: (iv[1], iv[0]), default=None)
    streak = 0
    for _i, v in reversed(filled):
        if v > 0:
            streak += 1
        elif streak or _i < len(filled) - 1:
            break
    now = current(sprint, today, settings)
    elapsed = max(1, len([d for d in days if d <= until]))
    earlier = [sprint_result(x, settings) for x in sprints_list if x.get("status") == "closed" and x["id"] != sprint["id"]]
    sizes = {"small": 0, "medium": 0, "large": 0}
    for x in done_stories:
        pts = float(x.get("points") or 0)
        sizes["small" if pts <= 3 else "medium" if pts <= 5 else "large"] += 1
    return {
        "week": round(week_now, 2), "weekBefore": None if week_before is None else round(week_before, 2),
        "weekStories": len(closed_week) if stories else None,
        "perDay": per_day, "days": [d.isoformat() for d in days], "todayIndex": workday_index(sprint, until),
        "best": None if best is None or best[1] <= 0 else {"date": days[best[0]].isoformat(), "points": best[1]},
        "streak": streak, "avgPerDay": round(now["done"] / elapsed, 2),
        "done": now["done"], "scope": now["scope"], "committed": float(sprint.get("committed") or 0),
        "pct": round(100 * now["done"] / now["scope"]) if now["scope"] else 0,
        "storiesDone": len(done_stories) if stories else None,
        "biggest": None if biggest is None else {"key": biggest["key"], "title": biggest.get("title") or biggest["key"],
                                                  "points": float(biggest.get("points") or 0)},
        "sizes": sizes if stories else None,
        "earlierAvg": round(sum(e["done"] for e in earlier) / len(earlier), 1) if earlier else None,
        "earlierBest": max((e["done"] for e in earlier), default=None),
        "earlierCount": len(earlier),
    }


def scene_data(sprint, today, settings=None, sprints_list=()):
    """Everything the Road to success scene needs, in one small package (no names of people)."""
    settings = settings or {}
    today = to_date(today)
    days = working_days(sprint["start"], sprint["end"])
    n = len(days)
    committed = float(sprint.get("committed") or 0)
    actual = {}
    for d, done, rem, sc in actual_line(sprint, today, settings):
        actual[workday_index(sprint, d)] = (round(done, 2), round(rem, 2), round(sc, 2))
    fc = forecast(sprint, today, settings)
    return {"id": sprint["id"], "name": sprint["name"], "goal": sprint.get("goal") or "",
            "start": sprint["start"], "end": sprint["end"], "committed": committed,
            "mode": settings.get("mode", "burndown"), "days": [d.isoformat() for d in days],
            "ideal": [round(committed * (1 - i / (n - 1)), 2) if n > 1 else 0.0 for i in range(n)],
            "actual": [[i, *v] for i, v in sorted(actual.items())],
            "now": current(sprint, today, settings), "today_i": workday_index(sprint, today),
            "ended": today >= to_date(sprint["end"]), "started": today >= to_date(sprint["start"]),
            "weather": weather(sprint, today, settings), "forecast": fc,
            "pace": fc.get("pace") or 0.0,
            "checkin": checkin_moment(sprint, today, settings),
            "gallery": gallery(list(sprints_list), settings),
            "stats": team_stats(sprint, today, settings, list(sprints_list))}


class SprintStore:
    """Sprints in sprints.json: exactly one active sprint, closed sprints kept for history."""

    def __init__(self, path=DATA_FILE, today=None):
        self.path = path
        self.lock = threading.Lock()
        self._today = today                                   # tests set a fixed day
        self.data = self._load()

    def today(self):
        return to_date(self._today) if self._today else date.today()

    # ---- file
    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("sprints"), list):
                data["settings"] = {**DEFAULT_SETTINGS, **(data.get("settings") or {})}
                return data
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            try:                                              # damaged: keep a copy, never lose the team's history
                self.path.replace(self.path.with_name("sprints.broken.json"))
            except OSError:
                pass
        data = {"sprints": demo_history(self.today()) + [demo_sprint(self.today())],
                "settings": dict(DEFAULT_SETTINGS)}
        self._write(data)
        return data

    def _write(self, data=None):
        data = data if data is not None else self.data
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)                                # never a half-written file

    def save(self):
        with self.lock:
            self._write()

    # ---- sprints
    @property
    def settings(self):
        return self.data["settings"]

    def sprints(self):
        return self.data["sprints"]

    def get(self, sprint_id):
        return next((s for s in self.data["sprints"] if s["id"] == sprint_id), None)

    def active(self):
        return next((s for s in self.data["sprints"] if s.get("status") == "active"), None)

    def create(self, name, goal, start, end, committed, activate=True):
        start, end = to_date(start), to_date(end)
        if end < start:
            raise ValueError("The end date is before the start date.")
        sprint = {"id": uuid.uuid4().hex[:10], "name": str(name).strip()[:60] or "Sprint",
                  "goal": str(goal or "").strip()[:120], "start": start.isoformat(), "end": end.isoformat(),
                  "committed": max(0.0, float(committed or 0)), "created": datetime.now().isoformat(timespec="seconds"),
                  "status": "closed", "stories": {}, "checkins": []}
        with self.lock:
            self.data["sprints"].append(sprint)
            if activate:
                self._activate(sprint["id"])
            self._write()
        return sprint

    def update(self, sprint_id, **fields):
        sprint = self.get(sprint_id)
        if sprint is None:
            raise KeyError(sprint_id)
        with self.lock:
            for key in ("name", "goal"):
                if key in fields:
                    sprint[key] = str(fields[key] or "").strip()[:60 if key == "name" else 120]
            for key in ("start", "end"):
                if fields.get(key):
                    sprint[key] = to_date(fields[key]).isoformat()
            if to_date(sprint["end"]) < to_date(sprint["start"]):
                raise ValueError("The end date is before the start date.")
            if "committed" in fields:
                sprint["committed"] = max(0.0, float(fields["committed"] or 0))
            self._write()
        return sprint

    def _activate(self, sprint_id):
        for s in self.data["sprints"]:
            s["status"] = "active" if s["id"] == sprint_id else "closed"

    def activate(self, sprint_id):
        if self.get(sprint_id) is None:
            raise KeyError(sprint_id)
        with self.lock:
            self._activate(sprint_id)
            self._write()

    def close(self, sprint_id):
        sprint = self.get(sprint_id)
        if sprint is None:
            raise KeyError(sprint_id)
        with self.lock:
            sprint["status"] = "closed"
            self._write()

    def delete(self, sprint_id):
        with self.lock:
            self.data["sprints"] = [s for s in self.data["sprints"] if s["id"] != sprint_id]
            self._write()

    def update_settings(self, **fields):
        with self.lock:
            s = self.data["settings"]
            if "done_statuses" in fields:
                s["done_statuses"] = [str(x).strip() for x in fields["done_statuses"] if str(x).strip()] or \
                    list(DEFAULT_SETTINGS["done_statuses"])
            for key in ("cloudy_behind", "storm_behind"):
                if key in fields:
                    s[key] = max(0.0, min(1.0, float(fields[key])))
            if fields.get("mode") in ("burndown", "burnup"):
                s["mode"] = fields["mode"]
            if isinstance(fields.get("mapping"), dict):
                s["mapping"] = {str(k): str(v) for k, v in fields["mapping"].items()}
            self._write()

    # ---- check-ins
    def save_checkin(self, sprint_id=None, done=None, remaining=None, scope=None, day=None):
        """Store today's snapshot. With `done` or `remaining` typed in (manual), those numbers count;
        otherwise they come from the stories. One snapshot per day: saving again replaces it."""
        sprint = self.get(sprint_id) if sprint_id else self.active()
        if sprint is None:
            raise KeyError("no active sprint")
        day = to_date(day or self.today())
        with self.lock:
            log = sprint.setdefault("checkins", [])
            earlier = [c for c in log if to_date(c["date"]) < day]
            last_scope = float(earlier[-1]["scope"]) if earlier else float(sprint.get("committed") or 0)
            calc = from_stories(sprint, day, self.settings)
            manual = done is not None or remaining is not None
            if manual:
                sc = float(scope) if scope not in (None, "") else (calc[1] if calc else last_scope)
                if done is not None and done != "":
                    d = float(done)
                else:
                    d = sc - float(remaining)
                d = max(0.0, min(d, sc)) if sc else max(0.0, d)
                keys_now = calc[2] if calc else []
                source = "manual"
            elif calc is not None:
                d, sc, keys_now = calc
                source = "stories"
            else:
                raise ValueError("Type the points done (or remaining) for today, or import stories first.")
            before = set()
            for c in earlier:
                before.update(c.get("closed") or [])
            closed = [k for k in keys_now if k not in before]
            snap = {"date": day.isoformat(), "done": round(d, 2), "remaining": round(max(0.0, sc - d), 2),
                    "scope": round(sc, 2), "closed": closed, "source": source}
            sprint["checkins"] = earlier + [snap] + [c for c in log if to_date(c["date"]) > day]
            self._write()
        return snap

    # ---- importing stories (paste or CSV)
    def import_stories(self, text, sprint_id=None, mapping=None, sprint_name=None, replace=False, dry_run=False):
        """Read a Jira paste or CSV into the sprint's stories, matched by issue key (re-importing never
        duplicates). With `mapping` ({field: header}) the chosen columns are used and remembered.
        `sprint_name` keeps only rows of that sprint; `replace` removes stories that are not in the
        import (a full sprint list). `dry_run` shows what would happen without saving."""
        import sprint_import
        sprint = self.get(sprint_id) if sprint_id else self.active()
        if sprint is None:
            raise KeyError("no active sprint")
        remembered = dict(self.settings.get("mapping") or {})
        use = {**remembered, **(mapping or {})}
        result = sprint_import.parse(text, use)
        if not result["ok"]:
            return result
        stories = result["stories"]
        if sprint_name:
            stories = {k: v for k, v in stories.items() if v.get("sprint") == sprint_name}
        old = sprint.get("stories") or {}
        added = [k for k in stories if k not in old]
        changed = [k for k in stories if k in old and any(old[k].get(f) != stories[k][f]
                                                         for f in ("title", "points", "status", "resolved"))]
        removed = [k for k in old if k not in stories] if replace else []
        merged = {} if replace else dict(old)
        for k, v in stories.items():
            merged[k] = {f: v[f] for f in ("key", "title", "points", "status", "resolved")}
        # stories done now that no earlier check-in has counted yet
        trial = dict(sprint, stories=merged)
        calc = from_stories(trial, self.today(), self.settings)
        counted = set()
        for c in sprint.get("checkins") or []:
            if to_date(c["date"]) < self.today():
                counted.update(c.get("closed") or [])
        newly = [k for k in (calc[2] if calc else []) if k not in counted]
        result.update(imported=len(stories), added=added, changed=changed, removed=removed,
                      newly_closed=newly, scope=calc[1] if calc else 0, done=calc[0] if calc else 0,
                      saved=False)
        if sprint_name:
            result["message"] += f", {len(stories)} in {sprint_name}"
        if dry_run:
            return result
        with self.lock:
            sprint["stories"] = merged
            if not float(sprint.get("committed") or 0) and calc:
                sprint["committed"] = calc[1]                 # no commitment typed yet: the imported total
            if mapping:
                self.data["settings"]["mapping"] = {**remembered, **{f: h for f, h in mapping.items() if h}}
            self._write()
        result["saved"] = True
        return result

    # ---- for the window and the scene
    def summary(self, sprint=None):
        sprint = sprint or self.active()
        if sprint is None:
            return None
        today = self.today()
        now = current(sprint, today, self.settings)
        return {**{k: sprint[k] for k in ("id", "name", "goal", "start", "end", "committed", "status")},
                "now": now, "weather": weather(sprint, today, self.settings),
                "forecast": forecast(sprint, today, self.settings),
                "ideal": [(d.isoformat(), round(v, 2)) for d, v in ideal_line(sprint)],
                "actual": [(d.isoformat(), done, rem, sc) for d, done, rem, sc in actual_line(sprint, today, self.settings)],
                "checkins": sprint.get("checkins") or [], "stories": len(sprint.get("stories") or {}),
                "stats": team_stats(sprint, today, self.settings, self.data["sprints"]),
                "workdays": len(working_days(sprint["start"], sprint["end"]))}

    def scene(self):
        sprint = self.active()
        return scene_data(sprint, self.today(), self.settings, self.data["sprints"]) if sprint else \
            {"none": True, "gallery": gallery(self.data["sprints"], self.settings)}

    def overview(self):
        return {"active": self.summary(), "settings": {k: v for k, v in self.settings.items()},
                "sprints": [{k: s[k] for k in ("id", "name", "goal", "start", "end", "committed", "status", "created")}
                            for s in sorted(self.data["sprints"], key=lambda s: s["start"], reverse=True)]}


# ---------------------------------------------------------------- a demo sprint to try it without Jira
def demo_sprint(today):
    """A two-week demo sprint that started last Monday (or the Monday before), with stories."""
    today = to_date(today)
    start = today - timedelta(days=today.weekday()) - timedelta(days=7 if today.weekday() < 2 else 0)
    end = start + timedelta(days=11)                          # Friday of the second week
    stories = [("DEMO-101", "Welcome email for new customers", 5), ("DEMO-102", "Price page in Dutch", 3),
               ("DEMO-103", "Webinar landing page", 8), ("DEMO-104", "Newsletter template", 3),
               ("DEMO-105", "Customer survey", 5), ("DEMO-106", "LinkedIn campaign", 8),
               ("DEMO-107", "Case study: logistics", 5), ("DEMO-108", "Onboarding video", 3)]
    worked = [d for d in working_days(start, today)]
    sprint = {"id": "demo", "name": "Demo sprint", "goal": "Launch the spring campaign",
              "start": start.isoformat(), "end": end.isoformat(), "committed": 40.0,
              "created": datetime.now().isoformat(timespec="seconds"), "status": "active", "stories": {}, "checkins": []}
    for i, (key, title, pts) in enumerate(stories):
        resolved = ""
        if i < max(0, len(worked) - 1) and i < 5:            # the first stories are done, one per working day
            resolved = worked[min(i + 1, len(worked) - 1)].isoformat()
        sprint["stories"][key] = {"key": key, "title": title, "points": float(pts),
                                  "status": "Done" if resolved else "In Progress", "resolved": resolved}
    first_week_end = start + timedelta(days=4)
    if first_week_end < today:                                # a check-in at the end of week one
        done, scope, keys = from_stories(sprint, first_week_end)
        sprint["checkins"].append({"date": first_week_end.isoformat(), "done": done, "remaining": scope - done,
                                   "scope": scope, "closed": keys, "source": "stories"})
    return sprint


def demo_history(today):
    """Three finished demo sprints before the demo sprint, so the gallery has something to show."""
    today = to_date(today)
    start = today - timedelta(days=today.weekday()) - timedelta(days=7 if today.weekday() < 2 else 0)
    plans = [("Demo sprint A", "New website live", 36, [4, 9, 13, 17, 20, 24, 27, 30, 33, 34]),
             ("Demo sprint B", "First customer webinar", 38, [3, 8, 12, 16, 21, 25, 30, 34, 38, 38]),
             ("Demo sprint C", "Partner programme", 42, [5, 10, 15, 21, 26, 31, 36, 40, 42, 42])]
    out = []
    for k, (name, goal, committed, done_by_day) in enumerate(plans):
        s = start - timedelta(days=14 * (len(plans) - k))
        days = working_days(s, s + timedelta(days=11))
        checkins = [{"date": d.isoformat(), "done": float(v), "remaining": float(committed - v), "scope": float(committed),
                     "closed": [], "source": "manual"} for d, v in zip(days, done_by_day)]
        out.append({"id": f"demo-{k + 1}", "name": name, "goal": goal, "start": s.isoformat(),
                    "end": (s + timedelta(days=11)).isoformat(), "committed": float(committed),
                    "created": datetime.now().isoformat(timespec="seconds"), "status": "closed",
                    "stories": {}, "checkins": checkins})
    return out
