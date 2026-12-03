"""Tests for sprints.py: the ideal line on working days, the team's numbers, forecast, weather,
manual check-ins and storage. Run from the SurplyLive folder:  python -m unittest discover tests
"""
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sprints  # noqa: E402
from sprints import SprintStore, current, forecast, ideal_remaining, weather, working_days  # noqa: E402

# Monday 30 November to Friday 11 December 2026: 10 working days
SPRINT = {"start": "2026-11-30", "end": "2026-12-11", "committed": 45.0, "stories": {}, "checkins": []}


def sprint_with(done, day, committed=45.0, scope=None):
    s = dict(SPRINT, committed=committed)
    s["checkins"] = [{"date": day, "done": done, "remaining": (scope or committed) - done,
                      "scope": scope or committed, "closed": [], "source": "manual"}]
    return s


class IdealLine(unittest.TestCase):
    def test_working_days_skip_weekends(self):
        days = working_days("2026-11-30", "2026-12-11")
        self.assertEqual(len(days), 10)
        self.assertTrue(all(d.weekday() < 5 for d in days))

    def test_from_commitment_to_zero(self):
        self.assertEqual(ideal_remaining(SPRINT, "2026-11-30"), 45)          # start: everything
        self.assertEqual(ideal_remaining(SPRINT, "2026-12-01"), 40)          # 45 / 9 steps = 5 a day
        self.assertEqual(ideal_remaining(SPRINT, "2026-12-11"), 0)           # end: nothing
        self.assertEqual(ideal_remaining(SPRINT, "2026-11-20"), 45)          # before the start
        self.assertEqual(ideal_remaining(SPRINT, "2026-12-20"), 0)           # after the end

    def test_weekend_keeps_fridays_value(self):
        friday = ideal_remaining(SPRINT, "2026-12-04")
        self.assertAlmostEqual(friday, 25)
        self.assertEqual(ideal_remaining(SPRINT, "2026-12-05"), friday)     # Saturday
        self.assertEqual(ideal_remaining(SPRINT, "2026-12-06"), friday)     # Sunday
        self.assertAlmostEqual(ideal_remaining(SPRINT, "2026-12-07"), 20)   # Monday: one step on

    def test_start_on_a_weekend(self):
        s = dict(SPRINT, start="2026-11-28")                                 # a Saturday
        self.assertEqual(ideal_remaining(s, "2026-11-29"), 45)
        self.assertEqual(ideal_remaining(s, "2026-11-30"), 45)               # first working day
        self.assertEqual(ideal_remaining(s, "2026-12-11"), 0)


class Forecast(unittest.TestCase):
    def test_finish_early(self):
        # 3 working days in (Mon to Wed), 21 done: 7 a day; 24 left needs 3.4 of the 7 days left
        f = forecast(sprint_with(21, "2026-12-02"), "2026-12-02")
        self.assertEqual(f["message"], "At this pace we finish 4 days early")
        self.assertEqual(f["daysLeft"], 7)

    def test_on_time(self):
        # 5 working days, 22.5 done: 4.5 a day; 22.5 left in 5 days: exactly on time
        f = forecast(sprint_with(22.5, "2026-12-04"), "2026-12-04")
        self.assertEqual(f["message"], "At this pace we finish right on time")

    def test_need_more_per_week(self):
        # 5 working days, 10 done: 2 a day; 35 left in 5 days needs 7 a day: 5 more a day = 25 a week
        f = forecast(sprint_with(10, "2026-12-04"), "2026-12-04")
        self.assertEqual(f["message"], "We need 25 more points per week to make it")
        self.assertEqual(f["needPerWeek"], 25.0)

    def test_nothing_done_yet(self):
        f = forecast(sprint_with(0, "2026-12-01"), "2026-12-01")
        self.assertEqual(f["message"], "We need 29 points per week to make it")   # 45 in 8 days = 28.1 a week, rounded up

    def test_goal_reached(self):
        f = forecast(sprint_with(45, "2026-12-08"), "2026-12-08")
        self.assertEqual(f["message"], "Sprint goal reached!")

    def test_after_the_end(self):
        f = forecast(sprint_with(40, "2026-12-11"), "2026-12-14")
        self.assertIn("ended with 5 points to go", f["message"])


class Weather(unittest.TestCase):
    def test_sunny_on_or_ahead(self):
        self.assertEqual(weather(sprint_with(20, "2026-12-04"), "2026-12-04"), "sunny")   # ideal 25 left, 25 left
        self.assertEqual(weather(sprint_with(30, "2026-12-04"), "2026-12-04"), "sunny")   # ahead

    def test_cloudy_a_little_behind(self):
        # 15 done: 30 left against an ideal 25: 5 behind = 11% of 45
        self.assertEqual(weather(sprint_with(15, "2026-12-04"), "2026-12-04"), "cloudy")

    def test_storm_far_behind(self):
        # 10 done: 35 left: 10 behind = 22% of 45
        self.assertEqual(weather(sprint_with(10, "2026-12-04"), "2026-12-04"), "storm")

    def test_thresholds_are_configurable(self):
        s = sprint_with(10, "2026-12-04")
        self.assertEqual(weather(s, "2026-12-04", {"storm_behind": 0.3}), "cloudy")
        self.assertEqual(weather(sprint_with(19, "2026-12-04"), "2026-12-04", {"cloudy_behind": 0.05}), "sunny")


class Stories(unittest.TestCase):
    def setUp(self):
        self.s = dict(SPRINT, stories={
            "A-1": {"key": "A-1", "title": "One", "points": 5, "status": "Done", "resolved": "2026-12-01"},
            "A-2": {"key": "A-2", "title": "Two", "points": 8, "status": "Closed", "resolved": ""},
            "A-3": {"key": "A-3", "title": "Three", "points": 3, "status": "In Progress", "resolved": ""},
            "A-4": {"key": "A-4", "title": "Four", "points": 2, "status": "To Do", "resolved": "2026-12-03"}})

    def test_done_by_resolved_date_or_status(self):
        now = current(self.s, "2026-12-04")
        self.assertEqual(now["done"], 15)          # A-1 (resolved), A-2 (Closed), A-4 (resolved date)
        self.assertEqual(now["scope"], 18)
        self.assertEqual(now["remaining"], 3)

    def test_resolved_later_does_not_count_yet(self):
        self.assertEqual(current(self.s, "2026-12-02")["done"], 13)      # A-4 resolved on the 3rd

    def test_custom_done_list(self):
        now = current(self.s, "2026-12-04", {"done_statuses": ["Done"]})
        self.assertEqual(now["done"], 7)           # A-2 'Closed' no longer counts; A-1 and A-4 by date


class Store(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "sprints.json"

    def tearDown(self):
        self.dir.cleanup()

    def store(self, day="2026-12-04"):
        return SprintStore(self.path, today=day)

    def test_demo_sprint_on_first_start(self):
        st = self.store()
        self.assertEqual(len([s for s in st.sprints() if s["status"] == "active"]), 1)
        self.assertEqual(len(st.sprints()), 4)                             # with three finished demo sprints
        demo = st.active()
        self.assertEqual(demo["id"], "demo")
        self.assertTrue(demo["stories"])
        self.assertTrue(self.path.exists())
        self.assertIsNotNone(st.summary()["forecast"]["message"])

    def test_one_active_sprint_and_history(self):
        st = self.store()
        a = st.create("Sprint 1", "Ship it", "2026-11-30", "2026-12-11", 40)
        b = st.create("Sprint 2", "Ship more", "2026-12-14", "2026-12-25", 42)
        actives = [s for s in st.sprints() if s["status"] == "active"]
        self.assertEqual([s["id"] for s in actives], [b["id"]])
        self.assertEqual(st.get(a["id"])["status"], "closed")
        st.activate(a["id"])
        self.assertEqual(st.active()["id"], a["id"])
        self.assertEqual(st.get(b["id"])["status"], "closed")

    def test_end_before_start_is_refused(self):
        with self.assertRaises(ValueError):
            self.store().create("Bad", "", "2026-12-11", "2026-11-30", 10)

    def test_manual_checkin_on_its_own(self):
        st = self.store()
        s = st.create("Sprint 1", "Goal", "2026-11-30", "2026-12-11", 45)
        snap = st.save_checkin(done=12)
        self.assertEqual((snap["done"], snap["remaining"], snap["scope"]), (12, 33, 45))
        self.assertEqual(current(st.get(s["id"]), "2026-12-04")["done"], 12)

    def test_manual_remaining_and_scope_change(self):
        st = self.store()
        st.create("Sprint 1", "Goal", "2026-11-30", "2026-12-11", 45)
        snap = st.save_checkin(remaining=30, scope=50)                     # scope grew to 50 mid-sprint
        self.assertEqual((snap["done"], snap["remaining"], snap["scope"]), (20, 30, 50))
        st2 = SprintStore(self.path, today="2026-12-07")
        snap2 = st2.save_checkin(done=28)                                   # scope carries over
        self.assertEqual((snap2["done"], snap2["scope"]), (28, 50))

    def test_one_checkin_per_day(self):
        st = self.store()
        st.create("Sprint 1", "Goal", "2026-11-30", "2026-12-11", 45)
        st.save_checkin(done=10)
        st.save_checkin(done=12)
        self.assertEqual([c["done"] for c in st.active()["checkins"]], [12])

    def test_survives_a_restart(self):
        st = self.store()
        s = st.create("Sprint 1", "Goal", "2026-11-30", "2026-12-11", 45)
        st.save_checkin(done=9)
        again = SprintStore(self.path, today="2026-12-04")
        self.assertEqual(again.active()["id"], s["id"])
        self.assertEqual(again.active()["checkins"][0]["done"], 9)
        json.loads(self.path.read_text(encoding="utf-8"))                  # a valid file

    def test_closed_since_last_checkin(self):
        st = self.store("2026-12-02")
        s = st.create("Sprint 1", "Goal", "2026-11-30", "2026-12-11", 20)
        s["stories"] = {"A-1": {"key": "A-1", "title": "One", "points": 5, "status": "Done", "resolved": "2026-12-01"},
                        "A-2": {"key": "A-2", "title": "Two", "points": 8, "status": "In Progress", "resolved": ""}}
        first = st.save_checkin()
        self.assertEqual(first["closed"], ["A-1"])
        s["stories"]["A-2"].update(status="Done", resolved="2026-12-07")
        st2 = SprintStore(self.path, today="2026-12-08")
        st2.get(s["id"])["stories"] = s["stories"]
        second = st2.save_checkin()
        self.assertEqual(second["closed"], ["A-2"])                        # only the newly closed one
        self.assertEqual(second["done"], 13)

    def test_no_names_are_stored(self):
        st = self.store()
        text = self.path.read_text(encoding="utf-8").lower()
        self.assertNotIn("assignee", text)


if __name__ == "__main__":
    unittest.main()
