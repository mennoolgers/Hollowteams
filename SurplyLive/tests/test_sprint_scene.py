"""Tests for what the Road to success scene gets: positions on the road, the check-in moment,
the gallery's team records, a damaged sprints file, and (when OpenCV is there) the drawing itself."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sprints  # noqa: E402
from sprints import SprintStore, checkin_moment, gallery, scene_data, team_stats, workday_index  # noqa: E402

SPRINT = {"id": "s", "name": "Sprint 8", "goal": "Ship search", "start": "2026-11-30", "end": "2026-12-11",
          "committed": 20.0, "status": "active", "stories": {}, "checkins": []}


def with_stories(**extra):
    s = dict(SPRINT, **extra)
    s["stories"] = {
        "A-1": {"key": "A-1", "title": "One", "points": 5, "status": "Done", "resolved": "2026-12-01"},
        "A-2": {"key": "A-2", "title": "Two", "points": 3, "status": "Done", "resolved": "2026-12-03"},
        "A-3": {"key": "A-3", "title": "Three", "points": 8, "status": "Done", "resolved": "2026-12-02"},
        "A-4": {"key": "A-4", "title": "Four", "points": 4, "status": "To Do", "resolved": ""}}
    return s


class Road(unittest.TestCase):
    def test_workday_index(self):
        self.assertEqual(workday_index(SPRINT, "2026-11-30"), 0)
        self.assertEqual(workday_index(SPRINT, "2026-12-04"), 4)
        self.assertEqual(workday_index(SPRINT, "2026-12-05"), 4)          # Saturday counts as Friday
        self.assertEqual(workday_index(SPRINT, "2026-12-07"), 5)
        self.assertEqual(workday_index(SPRINT, "2026-11-01"), 0)          # before the start
        self.assertEqual(workday_index(SPRINT, "2026-12-31"), 9)          # after the end

    def test_scene_data(self):
        d = scene_data(with_stories(), "2026-12-03")
        self.assertEqual(len(d["days"]), 10)
        self.assertEqual(d["ideal"][0], 20)
        self.assertEqual(d["ideal"][-1], 0)
        self.assertEqual(d["today_i"], 3)
        self.assertEqual(d["now"]["done"], 16)
        self.assertEqual([a[0] for a in d["actual"]], [0, 1, 2, 3])      # one point per working day
        self.assertNotIn("assignee", str(d).lower())


class Checkin(unittest.TestCase):
    def test_cards_since_last_checkin(self):
        s = with_stories()
        s["checkins"] = [{"date": "2026-12-01", "done": 5, "remaining": 15, "scope": 20, "closed": ["A-1"], "source": "stories"}]
        ck = checkin_moment(s, "2026-12-03")
        self.assertEqual([c["key"] for c in ck["cards"]], ["A-3", "A-2"])  # in the order they were resolved
        self.assertEqual(ck["from"]["done"], 5)
        self.assertEqual(ck["to"]["done"], 16)
        self.assertEqual(ck["from"]["i"], 1)
        self.assertEqual(ck["to"]["i"], 3)

    def test_first_checkin_starts_at_the_start(self):
        ck = checkin_moment(with_stories(), "2026-12-03")
        self.assertEqual(ck["from"]["i"], 0)
        self.assertEqual(ck["from"]["remaining"], 20)
        self.assertEqual(len(ck["cards"]), 3)

    def test_celebrate_when_behind_turns_ahead(self):
        s = dict(SPRINT)
        s["checkins"] = [{"date": "2026-12-02", "done": 2, "remaining": 18, "scope": 20, "closed": [], "source": "manual"},
                         {"date": "2026-12-04", "done": 12, "remaining": 8, "scope": 20, "closed": [], "source": "manual"}]
        ck = checkin_moment(s, "2026-12-04")
        self.assertTrue(ck["celebrate"])                                   # 18 left vs 15.6 ideal, then 8 vs 11.1
        s["checkins"][-1].update(done=6, remaining=14)
        self.assertFalse(checkin_moment(s, "2026-12-04")["celebrate"])     # still behind

    def test_celebrate_when_the_goal_is_reached(self):
        s = dict(SPRINT)
        s["checkins"] = [{"date": "2026-12-08", "done": 20, "remaining": 0, "scope": 20, "closed": [], "source": "manual"}]
        ck = checkin_moment(s, "2026-12-08")
        self.assertTrue(ck["celebrate"])
        self.assertTrue(ck["reached"])


class Gallery(unittest.TestCase):
    def test_team_records(self):
        tiles = gallery(sprints.demo_history(sprints.to_date("2026-12-03")))
        self.assertEqual([t["name"] for t in tiles], ["Demo sprint A", "Demo sprint B", "Demo sprint C"])
        badges = {b: t["name"] for t in tiles for b in t["badges"]}
        self.assertEqual(badges["Most points"], "Demo sprint C")
        self.assertEqual(badges["Steadiest road"], "Demo sprint B")
        self.assertIn("Fastest finish", badges)
        self.assertIsNone(tiles[0]["early"])                               # A did not finish
        self.assertEqual(tiles[0]["remaining"], 2)

    def test_only_closed_sprints_and_at_most_four(self):
        many = [dict(SPRINT, id=str(i), name=f"S{i}", status="closed", start=f"2026-0{i}-02", end=f"2026-0{i}-13")
                for i in range(1, 7)]
        many.append(dict(SPRINT, id="now"))
        tiles = gallery(many)
        self.assertEqual([t["name"] for t in tiles], ["S3", "S4", "S5", "S6"])


class TeamStats(unittest.TestCase):
    def test_points_per_working_day_and_best_day(self):
        st = team_stats(with_stories(), "2026-12-03")
        self.assertEqual(st["perDay"][:4], [0, 5, 8, 3])                   # Mon to Thu
        self.assertEqual(st["perDay"][4:], [None] * 6)                     # still to come
        self.assertEqual(st["best"], {"date": "2026-12-02", "points": 8})
        self.assertEqual(st["streak"], 3)
        self.assertEqual(st["avgPerDay"], 4)
        self.assertEqual(st["biggest"]["key"], "A-3")
        self.assertEqual(st["pct"], 80)                                    # 16 of 20

    def test_week_against_the_week_before(self):
        s = with_stories(end="2026-12-18")
        s["stories"]["A-4"].update(status="Done", resolved="2026-12-09")
        st = team_stats(s, "2026-12-10")
        self.assertEqual(st["week"], 4)                                    # only A-4 in the last 7 days
        self.assertEqual(st["weekBefore"], 16)
        self.assertEqual(st["weekStories"], 1)
        first = team_stats(with_stories(), "2026-12-03")
        self.assertIsNone(first["weekBefore"])                             # the sprint is younger than a week
        self.assertEqual(first["week"], 16)

    def test_weekend_progress_counts_on_friday(self):
        s = with_stories()
        s["stories"]["A-4"].update(status="Done", resolved="2026-12-05")   # a Saturday
        st = team_stats(s, "2026-12-08")
        self.assertEqual(st["perDay"][4], 4)                               # Friday
        self.assertEqual(st["perDay"][5], 0)                               # Monday

    def test_manual_checkins_without_stories(self):
        s = dict(SPRINT)
        s["checkins"] = [{"date": "2026-12-02", "done": 6, "remaining": 14, "scope": 20, "closed": [], "source": "manual"}]
        st = team_stats(s, "2026-12-02")
        self.assertEqual(sum(v for v in st["perDay"] if v), 6)
        self.assertIsNone(st["weekStories"])
        self.assertIsNone(st["biggest"])

    def test_earlier_sprints_and_no_people(self):
        hist = sprints.demo_history(sprints.to_date("2026-12-03"))
        st = team_stats(with_stories(), "2026-12-03", None, hist + [with_stories()])
        self.assertEqual(st["earlierCount"], 3)
        self.assertIsNotNone(st["earlierAvg"])
        s = with_stories()
        s["stories"]["A-1"]["assignee"] = "Anna"                            # even if a name slipped in
        self.assertNotIn("Anna", str(team_stats(s, "2026-12-03")))
        self.assertIn("stats", scene_data(with_stories(), "2026-12-03"))


class Damaged(unittest.TestCase):
    def test_a_damaged_file_is_kept_aside(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sprints.json"
            path.write_text("{ this is not json", encoding="utf-8")
            st = SprintStore(path, today="2026-12-03")
            self.assertTrue((Path(tmp) / "sprints.broken.json").exists())
            self.assertEqual(st.active()["id"], "demo")


try:
    import cv2  # noqa: F401
    import numpy as np
    HAVE_CV = True
except ImportError:
    HAVE_CV = False


@unittest.skipUnless(HAVE_CV, "OpenCV is not installed here (it is in the app's .venv)")
class Drawing(unittest.TestCase):
    def test_all_moments_draw_at_30_fps(self):
        from effects.sprint import Sprint
        ctx = {"width": 1280, "height": 720, "fps": 30,
               "colours": {"primary": "#0A3A66", "deep": "#061E36", "accent": "#6FA8DC", "text": "#FFFFFF"}}
        with tempfile.TemporaryDirectory() as tmp:
            st = SprintStore(Path(tmp) / "sprints.json", today="2026-12-03")
            fx = Sprint(ctx, {})
            st.confidence_vote(4, voter="a")
            st.confidence_vote(2, voter="b")
            fx.handle("data", 0, {"payload": st.scene()})
            frame = np.full((720, 1280, 3), 90, np.uint8)
            t, slow = 100.0, []
            steps = [("on", 4.0), ("checkin", 6.5), ("next", 1.0), ("next", 1.0), ("celebrate", 2.0),
                     ("gallery", 1.5), ("fullscreen", 1.0), ("gallery", 3.5),
                     ("stats", 2.5), ("fullscreen", 2.0), ("stats", 1.0),
                     ("confidence", 2.5), ("value", 3.5), ("next", 1.0), ("fullscreen", 2.0), ("value", 1.0)]
            for action, seconds in steps:
                if action == "on":
                    fx.set(True, t, {})
                else:
                    fx.handle(action, t, {})
                for _ in range(int(seconds * 30)):
                    while fx._busy:
                        time.sleep(0.01)
                    t0 = time.perf_counter()
                    out = fx.render(frame.copy(), t)
                    slow.append(time.perf_counter() - t0)
                    t += 1 / 30
                self.assertEqual(out.shape, frame.shape)
            slow.sort()
            self.assertLess(slow[int(len(slow) * 0.95)], 0.025)          # 95% of frames well within 1/30 s
            self.assertNotEqual(int(out.mean()), 90)                       # something was drawn


if __name__ == "__main__":
    unittest.main()
