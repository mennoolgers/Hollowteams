"""Tests for version 5.4: say/do ratio, scope change, cycle time, the goal's "why it matters", the
team's goal confidence vote (counts only, never names) and the value cards."""
import base64
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sprints  # noqa: E402
from sprint_import import parse  # noqa: E402
from sprints import SprintStore, cycle_time, say_do, scene_data, scope_change, sprint_result  # noqa: E402

SPRINT = {"id": "s", "name": "Sprint 8", "goal": "Ship search", "start": "2026-11-30", "end": "2026-12-11",
          "committed": 20.0, "status": "active", "checkins": [],
          "stories": {"A-1": {"key": "A-1", "title": "One", "points": 5, "status": "Done", "resolved": "2026-12-01", "created": "2026-11-27"},
                      "A-2": {"key": "A-2", "title": "Two", "points": 3, "status": "Done", "resolved": "2026-12-03", "created": "2026-12-01"},
                      "A-3": {"key": "A-3", "title": "Three", "points": 8, "status": "Done", "resolved": "2026-12-02", "created": ""},
                      "A-4": {"key": "A-4", "title": "Four", "points": 8, "status": "To Do", "resolved": "", "created": "2026-12-02"}}}


def closed(name, committed, done, end):
    return {"id": name, "name": name, "start": "2026-11-02", "end": end, "committed": committed, "status": "closed",
            "stories": {}, "checkins": [{"date": end, "done": done, "remaining": committed - done, "scope": committed,
                                         "closed": [], "source": "manual"}]}


class SayDo(unittest.TestCase):
    def test_earlier_sprints_and_heading(self):
        hist = [closed("A", 40, 30, "2026-10-09"), closed("B", 40, 36, "2026-10-23"), closed("C", 40, 40, "2026-11-06")]
        sd = say_do(SPRINT, "2026-12-03", None, hist, [sprint_result(x) for x in hist])
        self.assertEqual([r["pct"] for r in sd["earlier"]], [75, 90, 100])
        self.assertEqual(sd["avg"], 88)                                    # the last three
        self.assertEqual(sd["health"], "healthy")
        self.assertEqual(sd["soFar"], 80)                                  # 16 of 20 committed
        self.assertEqual(sd["heading"], 120)                               # the pace reaches all 24 points

    def test_health(self):
        low = [closed(n, 40, 24, e) for n, e in (("A", "2026-10-09"), ("B", "2026-10-23"), ("C", "2026-11-06"))]
        self.assertEqual(say_do(SPRINT, "2026-12-03", None, low, [sprint_result(x) for x in low])["health"], "over")
        high = [closed(n, 30, 36, e) for n, e in (("A", "2026-10-09"), ("B", "2026-10-23"), ("C", "2026-11-06"))]
        for x in high:
            x["checkins"][0].update(scope=36, remaining=0)
        self.assertEqual(say_do(SPRINT, "2026-12-03", None, high, [sprint_result(x) for x in high])["health"], "under")


class ScopeAndCycle(unittest.TestCase):
    def test_scope_change(self):
        sc = scope_change(SPRINT, sprints.current(SPRINT, "2026-12-03"))
        self.assertEqual((sc["committed"], sc["scope"], sc["change"], sc["pct"]), (20, 24, 4, 20))

    def test_cycle_time_from_created_to_done(self):
        cy = cycle_time(SPRINT, "2026-12-03")
        self.assertEqual(cy["n"], 2)                                       # A-3 has no created date
        self.assertEqual(cy["avg"], 3.0)                                   # 4 days and 2 days
        self.assertIsNone(cy["earlier"])
        self.assertIsNone(cycle_time(SPRINT, "2026-11-30")["avg"])         # nothing done yet

    def test_created_column_is_read(self):
        r = parse("Issue key,Summary,Status,Story Points,Created,Resolved\nA-1,One,Done,5,27/Nov/26 9:00 AM,01/Dec/26 2:00 PM\n"
                  "A-2,Two,To Do,3,someday,\n")
        self.assertEqual(r["stories"]["A-1"]["created"], "2026-11-27")
        self.assertEqual(r["stories"]["A-2"]["created"], "")               # an odd created date never drops a story
        self.assertEqual(r["errors"], [])

    def test_stats_carry_the_new_numbers(self):
        st = scene_data(SPRINT, "2026-12-03")["stats"]
        for key in ("sayDo", "scopeChange", "cycle", "confidence"):
            self.assertIn(key, st)


class Store(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "sprints.json"
        self.images = mock.patch.object(sprints, "IMAGES", Path(self.dir.name) / "sprint_images")
        self.images.start()
        self.st = SprintStore(self.path, today="2026-12-03")
        self.sprint = self.st.create("Sprint 9", "Checkout", "2026-11-30", "2026-12-11", 20, why="So customers pay in one click")

    def tearDown(self):
        self.images.stop()
        self.dir.cleanup()

    def test_why_it_matters(self):
        self.assertEqual(self.st.summary()["why"], "So customers pay in one click")
        self.st.update(self.sprint["id"], why="  So fewer people give up at checkout  ")
        self.assertEqual(self.st.scene()["why"], "So fewer people give up at checkout")

    def test_confidence_votes_counts_only(self):
        self.st.confidence_vote(4, voter="teams:Ann")
        self.st.confidence_vote(5, voter="teams:Bo")
        r = self.st.confidence_vote(5, voter="teams:Ann")                  # Ann changes her vote
        self.assertEqual(r["counts"], [0, 0, 0, 0, 2])
        r = self.st.confidence_vote(2)                                     # typed in the panel: just adds up
        self.assertEqual((r["n"], r["avg"]), (3, 4.0))
        text = self.path.read_text(encoding="utf-8")
        self.assertNotIn("Ann", text)
        self.assertNotIn("teams:", text)
        with self.assertRaises(ValueError):
            self.st.confidence_vote(6)

    def test_one_round_per_day_and_clearing(self):
        self.st.confidence_vote(3)
        later = SprintStore(self.path, today="2026-12-07")
        later.confidence_vote(4)
        self.assertEqual([r["date"] for r in later.active()["confidence"]], ["2026-12-03", "2026-12-07"])
        later.confidence_set([0, 0, 0, 0, 0])
        self.assertEqual([r["date"] for r in later.active()["confidence"]], ["2026-12-03"])
        r = later.confidence_set([0, 1, 2, 3, 0])
        self.assertEqual((r["n"], r["avg"]), (6, 3.33))

    def test_chat_messages(self):
        for text, want in (("4", 4), (" 3/5 ", 3), ("5!", 5), ("2 out of 5", 2), ("4 people", None), ("6", None), ("", None)):
            self.assertEqual(SprintStore.chat_vote(text), want, text)

    def test_value_cards(self):
        a = self.st.value_save("Customers can pay with iDEAL", "In one click")
        b = self.st.value_save("Prices in Dutch")
        self.st.value_move(b["id"], -1)
        self.assertEqual([v["text"] for v in self.st.active()["values"]], ["Prices in Dutch", "Customers can pay with iDEAL"])
        self.st.value_save("Customers can pay with iDEAL and cards", value_id=a["id"])
        self.assertEqual(len(self.st.active()["values"]), 2)
        with self.assertRaises(ValueError):
            self.st.value_save("   ")
        for i in range(4):
            self.st.value_save(f"Card {i}")
        with self.assertRaises(ValueError):
            self.st.value_save("A seventh card")
        self.st.value_delete(b["id"])
        self.assertEqual(len(self.st.active()["values"]), 5)

    def test_value_picture(self):
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (40, 30), (200, 100, 50)).save(buf, "PNG")
        card = self.st.value_save("With a picture")
        card = self.st.value_image(card["id"], "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode())
        pic = sprints.IMAGES / card["image"]
        self.assertTrue(pic.exists())
        self.assertTrue(self.st.scene()["values"][0]["image"].endswith(card["image"]))
        with self.assertRaises(ValueError):
            self.st.value_image(card["id"], "data:text/html;base64,PGI+")
        self.st.value_image(card["id"], "")
        self.assertFalse(pic.exists())


if __name__ == "__main__":
    unittest.main()
