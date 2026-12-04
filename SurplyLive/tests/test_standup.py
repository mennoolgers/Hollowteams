"""The stand-up wheel: the sprint's team with a card each, and the wheel that shows the card."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sprints import SprintStore  # noqa: E402

try:
    import numpy as np  # noqa: F401
    import cv2  # noqa: F401
    HAVE_CV = True
except ImportError:
    HAVE_CV = False


class Team(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.st = SprintStore(Path(self.dir.name) / "sprints.json", today="2026-12-03")

    def tearDown(self):
        self.dir.cleanup()

    def test_cards(self):
        a = self.st.team_save("  Anna ", ["SL-12 Login", "", "Review", "a fourth line"], "Test access")
        self.assertEqual((a["name"], a["items"], a["note"]), ("Anna", ["SL-12 Login", "Review", "a fourth line"], "Test access"))
        self.st.team_save("Bo")
        with self.assertRaises(ValueError):
            self.st.team_save("anna")                                   # already in the team
        with self.assertRaises(ValueError):
            self.st.team_save("  ")
        self.st.team_save("Anne", ["Export"], "", a["id"])               # a rename keeps the card
        team = self.st.summary()["team"]
        self.assertEqual([p["name"] for p in team], ["Anne", "Bo"])
        self.assertEqual(team[0]["items"], ["Export"])
        self.st.team_delete(a["id"])
        self.assertEqual([p["name"] for p in self.st.active()["team"]], ["Bo"])

    def test_copy_names_from_an_earlier_sprint(self):
        self.st.team_save("Anna", ["Login"])
        old = self.st.active()
        new = self.st.create("Sprint 15", "", "2026-12-14", "2026-12-25", 20)
        self.st.activate(new["id"])
        self.assertEqual(self.st.team_copy(old["id"]), 1)
        self.assertEqual(self.st.active()["team"][0]["items"], [])      # names only: the cards start empty
        self.assertEqual([x["team"] for x in self.st.overview()["sprints"] if x["id"] == old["id"]], [1])


@unittest.skipUnless(HAVE_CV, "OpenCV is not installed here (it is in the app's .venv)")
class Drawing(unittest.TestCase):
    def test_everyone_gets_a_turn_and_a_card(self):
        """The deck: shuffle, the name card flips, then the story card; each person once."""
        import numpy as np
        from effects.standup import Standup
        ctx = {"width": 1280, "height": 720, "fps": 30,
               "colours": {"primary": "#0A3A66", "deep": "#061E36", "accent": "#6FA8DC", "text": "#FFFFFF"}}
        fx = Standup(ctx, {})
        fx.handle("team", 0, {"people": [{"name": "Anna", "items": ["SL-12 Login", "Export with a very long name " * 3], "note": "Access"},
                                         {"name": "Bo", "items": [], "note": ""}, {"name": "Cy", "items": ["Search"]}]})
        fx.handle("chat", 0, {"name": "Someone in the chat"})            # never on this wheel
        frame = np.full((720, 1280, 3), 90, np.uint8)
        t, seen, slow = 100.0, [], []
        fx.set(True, t, {})
        for _ in range(4):
            fx.handle("spin", t, {})
            for _ in range(int(7 * 30)):
                t0 = time.perf_counter()
                out = fx.render(frame.copy(), t)
                slow.append(time.perf_counter() - t0)
                t += 1 / 30
                if fx._draw is not None:
                    time.sleep(0.001)                                    # room for the cards drawn in the background
            seen.append(fx.summary()["winner"])
        self.assertEqual(sorted(seen[:3]), ["Anna", "Bo", "Cy"])         # each once, then nobody is left
        self.assertEqual(fx.summary()["count"], 0)
        self.assertIn("EVERYONE HAD A TURN", fx._tag_text())
        self.assertNotEqual(int(out.mean()), 90)
        slow.sort()
        self.assertLess(slow[int(len(slow) * 0.95)], 0.025)
        fx.handle("reset", t, {})
        self.assertEqual(fx.summary()["count"], 3)


if __name__ == "__main__":
    unittest.main()
