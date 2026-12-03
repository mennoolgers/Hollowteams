"""Tests for reading Jira pastes and CSV exports (sprint_import.py) and importing them into a sprint."""
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sprint_import import parse, parse_date, parse_points, read_table  # noqa: E402
from sprints import SprintStore  # noqa: E402

# Jira cloud "Export CSV (all fields)": two Sprint columns, two points columns, people columns
JIRA_CLOUD = (
    "﻿Summary,Issue key,Issue id,Issue Type,Status,Assignee,Reporter,Created,Resolved,Sprint,Sprint,"
    "Custom field (Story point estimate),Custom field (Story Points)\n"
    'Login page,SL-101,10001,Story,Done,Anna de Vries,Bob,01/Dec/26 9:00 AM,03/Dec/26 2:15 PM,Sprint 7,Sprint 8,5,\n'
    '"Search, with filters",SL-102,10002,Story,In Progress,Anna de Vries,Bob,01/Dec/26 9:05 AM,,Sprint 8,,,8\n'
    "Export button,SL-103,10003,Story,Closed,Carl,Bob,01/Dec/26 9:10 AM,,Sprint 8,,3,\n"
    "Old thing,SL-090,9990,Story,Done,Carl,Bob,20/Nov/26 9:10 AM,25/Nov/26 4:00 PM,Sprint 7,,2,\n"
)
# copied from a Jira list in the browser: tabs, short names, ISO dates
PASTE = (
    "Key\tSummary\tStatus\tStory Points\tResolved\n"
    "SL-101\tLogin page\tDone\t5\t2026-12-03T14:15:00.000+0100\n"
    "SL-102\tSearch with filters\tIn Progress\t8\t\n"
    "SL-104\tDark mode\tTo Do\t2,5\t\n"
)
# a Dutch spreadsheet saved as CSV: semicolons, names the app does not know
DUTCH = (
    "Sleutel;Samenvatting;Status;Punten;Opgelost\n"
    "SL-201;Inlogpagina;Done;5;3-12-2026\n"
    "SL-202;Zoeken;Bezig;8;\n"
)


class Dates(unittest.TestCase):
    def test_formats(self):
        d = date(2026, 12, 3)
        for text in ("03/Dec/26 2:15 PM", "3/Dec/2026 14:15", "2026-12-03", "2026-12-03T14:15:00.000+0100",
                     "3 Dec 2026", "Dec 3, 2026", "03-12-2026", "3.12.26", "3-12-26"):
            self.assertEqual(parse_date(text), d, text)
        self.assertEqual(parse_date("15/03/2026"), date(2026, 3, 15))     # day first when it can only be
        self.assertEqual(parse_date("03/15/2026"), date(2026, 3, 15))     # month first when it can only be
        self.assertEqual(parse_date("12/03/2026"), date(2026, 3, 12))     # unclear: day first
        self.assertEqual(parse_date("05/mei/26"), date(2026, 5, 5))       # Dutch month
        self.assertIsNone(parse_date(""))
        with self.assertRaises(ValueError):
            parse_date("next week")

    def test_points(self):
        self.assertEqual(parse_points("5"), 5)
        self.assertEqual(parse_points("2,5"), 2.5)
        self.assertEqual(parse_points(""), 0)
        with self.assertRaises(ValueError):
            parse_points("big")


class Reading(unittest.TestCase):
    def test_delimiters(self):
        self.assertEqual(read_table(PASTE)[0][:2], ["Key", "Summary"])
        self.assertEqual(read_table(DUTCH)[0][:2], ["Sleutel", "Samenvatting"])
        h, rows = read_table(JIRA_CLOUD)
        self.assertEqual(h[1], "Issue key")
        self.assertEqual(rows[1][0], "Search, with filters")             # a comma inside quotes stays

    def test_jira_cloud_export(self):
        r = parse(JIRA_CLOUD)
        self.assertTrue(r["ok"])
        s = r["stories"]
        self.assertEqual(s["SL-101"]["points"], 5)                        # from Story point estimate
        self.assertEqual(s["SL-102"]["points"], 8)                        # from Story Points
        self.assertEqual(s["SL-101"]["resolved"], "2026-12-03")
        self.assertEqual(s["SL-101"]["sprint"], "Sprint 8")               # the last sprint column
        self.assertEqual(r["sprints"], ["Sprint 8", "Sprint 7"])
        self.assertEqual(r["errors"], [])

    def test_no_people_are_read(self):
        r = parse(JIRA_CLOUD)
        self.assertNotIn("Anna", json.dumps(r["stories"]))
        self.assertNotIn("assignee", json.dumps(r["stories"]).lower())

    def test_paste(self):
        r = parse(PASTE)
        self.assertEqual(len(r["stories"]), 3)
        self.assertEqual(r["stories"]["SL-104"]["points"], 2.5)
        self.assertEqual(r["stories"]["SL-101"]["resolved"], "2026-12-03")

    def test_mapping_step(self):
        r = parse(DUTCH)
        self.assertFalse(r["ok"])
        self.assertTrue(r["needs_mapping"])
        self.assertEqual(set(r["missing"]), {"key", "points"})
        self.assertIn("Sleutel", r["headers"])
        r = parse(DUTCH, {"key": "Sleutel", "points": "Punten", "title": "Samenvatting", "resolved": "Opgelost"})
        self.assertTrue(r["ok"])
        self.assertEqual(r["stories"]["SL-201"]["resolved"], "2026-12-03")
        self.assertEqual(r["stories"]["SL-201"]["title"], "Inlogpagina")

    def test_unreadable_rows_are_listed(self):
        text = PASTE + "SL-105\tBroken\tDone\tlots\t\n\tNo key\tDone\t3\t\nSL-106\tWhen\tDone\t1\tsomeday\n"
        r = parse(text)
        self.assertEqual(len(r["stories"]), 3)
        self.assertEqual([e["row"] for e in r["errors"]], [5, 6, 7])
        self.assertIn("not a number", r["errors"][0]["reason"])
        self.assertIn("no issue key", r["errors"][1]["reason"])
        self.assertIn("unreadable date", r["errors"][2]["reason"])

    def test_us_dates_in_a_column(self):
        text = "Key,Points,Resolved\nA-1,3,12/03/2026\nA-2,2,12/15/2026\n"
        r = parse(text)
        self.assertEqual(r["stories"]["A-1"]["resolved"], "2026-12-03")     # the column is month first
        self.assertEqual(r["stories"]["A-2"]["resolved"], "2026-12-15")

    def test_empty(self):
        self.assertFalse(parse("  \n")["ok"])


class Importing(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "sprints.json"
        self.store = SprintStore(self.path, today="2026-12-04")
        self.sprint = self.store.create("Sprint 8", "Ship search", "2026-11-30", "2026-12-11", 0)

    def tearDown(self):
        self.dir.cleanup()

    def test_import_and_reimport_without_duplicates(self):
        r = self.store.import_stories(PASTE)
        self.assertTrue(r["saved"])
        self.assertEqual(sorted(r["added"]), ["SL-101", "SL-102", "SL-104"])
        self.assertEqual(self.sprint["committed"], 15.5)                  # no commitment typed: the import total
        again = PASTE.replace("SL-102\tSearch with filters\tIn Progress\t8\t",
                              "SL-102\tSearch with filters\tDone\t8\t2026-12-04")
        r = self.store.import_stories(again)
        self.assertEqual(r["added"], [])
        self.assertEqual(r["changed"], ["SL-102"])
        self.assertEqual(len(self.sprint["stories"]), 3)

    def test_newly_closed_since_last_checkin(self):
        self.store.import_stories(PASTE)
        st = SprintStore(self.path, today="2026-12-04")
        st.save_checkin()                                                  # counts SL-101
        later = SprintStore(self.path, today="2026-12-08")
        again = PASTE.replace("In Progress\t8\t", "Done\t8\t2026-12-07")
        r = later.import_stories(again, dry_run=True)
        self.assertEqual(r["newly_closed"], ["SL-102"])
        self.assertFalse(r["saved"])
        self.assertEqual(later.active()["stories"]["SL-102"]["status"], "In Progress")   # dry run: unchanged
        later.import_stories(again)
        self.assertEqual(later.save_checkin()["closed"], ["SL-102"])

    def test_sprint_filter_and_replace(self):
        r = self.store.import_stories(JIRA_CLOUD, sprint_name="Sprint 8")
        self.assertEqual(sorted(self.sprint["stories"]), ["SL-101", "SL-102", "SL-103"])
        self.assertEqual(r["done"], 8)                                     # SL-101 resolved + SL-103 Closed
        self.store.import_stories(PASTE.split("SL-102")[0], replace=True)  # only SL-101 left in the list
        self.assertEqual(sorted(self.sprint["stories"]), ["SL-101"])

    def test_mapping_is_remembered(self):
        r = self.store.import_stories(DUTCH)
        self.assertTrue(r["needs_mapping"])
        r = self.store.import_stories(DUTCH, mapping={"key": "Sleutel", "points": "Punten", "resolved": "Opgelost"})
        self.assertTrue(r["saved"])
        st = SprintStore(self.path, today="2026-12-04")                    # after a restart
        r = st.import_stories(DUTCH.replace("SL-202;Zoeken;Bezig;8;", "SL-202;Zoeken;Done;8;4-12-2026"))
        self.assertTrue(r["saved"])
        self.assertEqual(r["done"], 13)

    def test_no_people_in_the_file(self):
        self.store.import_stories(JIRA_CLOUD)
        self.assertNotIn("Anna", self.path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
