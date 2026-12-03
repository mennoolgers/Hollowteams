"""Tests for the optional Jira connection (jira.py), with a pretend Jira: no network is used."""
import io
import json
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jira import JiraClient, JiraConfig, JiraError, clean_url  # noqa: E402
from sprints import SprintStore, current  # noqa: E402


def issue(key, title, points, status, cat, resolved="", created="2026-11-25T10:00:00.000+0100", subtask=False):
    return {"key": key, "fields": {"summary": title, "customfield_10016": points, "issuetype": {"subtask": subtask},
                                   "status": {"name": status, "statusCategory": {"key": cat}},
                                   "resolutiondate": resolved, "created": created,
                                   "assignee": {"displayName": "Anna de Vries"}}}


ISSUES = [issue("SL-1", "Login page", 5, "Klaar", "done", "2026-12-01T14:00:00.000+0100"),
          issue("SL-2", "Search", 8, "Bezig", "indeterminate"),
          issue("SL-3", "Export", 3, "Klaar", "done", ""),                       # done, no resolution date
          issue("SL-4", "Reopened", 2, "To Do", "new", "2026-11-28T09:00:00.000+0100"),
          issue("SL-5", "A sub-task", 1, "Klaar", "done", "2026-12-01T09:00:00.000+0100", subtask=True)]


class FakeJira:
    """Answers like Jira Cloud. Records every request."""
    def __init__(self, status=200, issues=ISSUES, page=2, scoped=False, scoped_auth="Basic", kanban=False):
        self.status, self.issues, self.page, self.requests, self.scoped = status, issues, page, [], scoped
        self.kanban = kanban
        self.scoped_auth = scoped_auth

    def __call__(self, req):
        self.requests.append(req)
        if self.status != 200:
            raise urllib.error.HTTPError(req.full_url, self.status, "no", {}, io.BytesIO(b""))
        assert req.get_method() == "GET"                                    # SurplyLive only reads
        url = urllib.parse.urlsplit(req.full_url)
        q = dict(urllib.parse.parse_qsl(url.query))
        p = url.path
        if self.scoped:                     # a token with scopes: only through api.atlassian.com
            if url.netloc == "api.atlassian.com" and p.startswith("/ex/jira/abc-123/"):
                if not (req.get_header("Authorization") or "").startswith(self.scoped_auth):
                    raise urllib.error.HTTPError(req.full_url, 401, "no", {}, io.BytesIO(
                        b'{"code": 401, "message": "Unauthorized; scope does not match"}'))
                p = p[len("/ex/jira/abc-123"):]
            elif p == "/_edge/tenant_info":
                assert not req.get_header("Authorization")                  # the cloud id is public
                return io.BytesIO(b'{"cloudId": "abc-123"}')
            else:
                raise urllib.error.HTTPError(req.full_url, 401, "no", {}, io.BytesIO(b""))
        if p.endswith("/serverInfo"):
            body = {"version": "1001.0.0"}
        elif p.endswith("/myself"):
            body = {"accountId": "x"}
        elif p == "/rest/agile/1.0/board":
            body = {"values": [{"id": 7, "name": "Team Rocket", "type": "scrum", "location": {"projectKey": "SL"}}]}
        elif p.endswith("/configuration"):
            body = {"estimation": {"type": "field", "field": {"fieldId": "customfield_10016"}}}
        elif p.endswith("/sprint") and self.kanban:
            raise urllib.error.HTTPError(req.full_url, 400, "no", {}, io.BytesIO(
                b'{"errorMessages": ["The board does not support sprints"], "errors": {}}'))
        elif p == "/rest/agile/1.0/board/7/issue":
            assert self.kanban
            start = int(q.get("startAt", 0))
            body = {"issues": self.issues[start:start + self.page], "total": len(self.issues)}
        elif p.endswith("/sprint"):
            body = {"values": [{"id": 99, "name": "Sprint 14", "goal": "Checkout in one click",
                                "startDate": "2026-11-30T08:00:00.000Z", "endDate": "2026-12-11T17:00:00.000Z"}]}
        elif "/sprint/99/issue" in p:
            start = int(q.get("startAt", 0))
            body = {"issues": self.issues[start:start + self.page], "total": len(self.issues)}
        else:
            raise AssertionError("unexpected " + p)
        return io.BytesIO(json.dumps(body).encode())


class Client(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.cfg = JiraConfig(Path(self.dir.name) / "jira.json")
        self.cfg.update(url="yourcompany.atlassian.net", email="me@example.com", token="secret-token",
                        board={"id": 7, "name": "Team Rocket (SL)"})

    def tearDown(self):
        self.dir.cleanup()

    def test_addresses(self):
        self.assertEqual(clean_url("yourcompany.atlassian.net/"), "https://yourcompany.atlassian.net")
        self.assertEqual(clean_url("https://yourcompany.atlassian.net/jira/software/projects/SL/boards/7"),
                         "https://yourcompany.atlassian.net")
        self.assertEqual(clean_url("https://jira.example.com/jira"), "https://jira.example.com/jira")

    def test_fetch(self):
        fake = FakeJira()
        got = JiraClient(self.cfg, fake).fetch()
        self.assertEqual(got["sprint"], {"id": 99, "name": "Sprint 14", "goal": "Checkout in one click",
                                         "start": "2026-11-30", "end": "2026-12-11"})
        s = got["stories"]
        self.assertEqual(sorted(s), ["SL-1", "SL-2", "SL-3", "SL-4"])         # no sub-tasks
        self.assertEqual(s["SL-1"]["resolved"], "2026-12-01")
        self.assertTrue(s["SL-3"]["done"])
        self.assertEqual(s["SL-4"]["resolved"], "")                         # reopened: not done
        self.assertEqual(s["SL-2"]["created"], "2026-11-25")
        self.assertEqual(s["SL-2"]["points"], 8)
        self.assertEqual(self.cfg.data["points_field"], "customfield_10016")
        # Basic auth with email and token; people are never asked for, nor kept
        self.assertTrue(fake.requests[0].get_header("Authorization").startswith("Basic "))
        asked = [urllib.parse.unquote(r.full_url) for r in fake.requests if "/issue" in r.full_url]
        self.assertEqual(len(asked), 3)                                     # three pages of two
        self.assertTrue(all("assignee" not in a and "reporter" not in a for a in asked))
        self.assertNotIn("Anna", json.dumps(s))

    def test_server_token(self):
        self.cfg.update(url="https://jira.example.com", email="")
        self.cfg.update(board={"id": 7, "name": "x"})
        fake = FakeJira()
        JiraClient(self.cfg, fake).boards()
        self.assertEqual(fake.requests[0].get_header("Authorization"), "Bearer secret-token")

    def test_plain_errors(self):
        with self.assertRaises(JiraError) as e:
            JiraClient(self.cfg, FakeJira(status=401)).test()
        self.assertIn("did not accept", str(e.exception))
        with self.assertRaises(JiraError) as e:
            JiraClient(self.cfg, FakeJira(status=403)).fetch()
        self.assertIn("does not allow", str(e.exception))

        def offline(req):
            raise urllib.error.URLError("no network")
        with self.assertRaises(JiraError) as e:
            JiraClient(self.cfg, offline).test()
        self.assertIn("Could not reach Jira", str(e.exception))

    def test_nothing_is_saved_before_jira_accepts_it(self):
        fresh = JiraConfig(Path(self.dir.name) / "other.json")
        trial = fresh.trial(url="x.atlassian.net", email="me@example.com", token="wrong")
        with self.assertRaises(JiraError):
            JiraClient(trial, FakeJira(status=401)).test()
        self.assertFalse(fresh.public()["hasToken"])
        self.assertFalse((Path(self.dir.name) / "other.json").exists())

    def test_token_with_scopes_goes_through_api_atlassian_com(self):
        fake = FakeJira(scoped=True)
        trial = self.cfg.trial(token="scoped-token")
        JiraClient(trial, fake).test()
        self.assertEqual(trial.data["api_base"], "https://api.atlassian.com/ex/jira/abc-123")
        self.assertNotIn("api_base", JiraConfig(self.cfg.path).data)       # a trial saves nothing
        self.cfg.update(token="scoped-token")
        self.cfg.data["api_base"] = trial.data["api_base"]
        got = JiraClient(self.cfg, fake).fetch()
        self.assertEqual(len(got["stories"]), 4)
        later = [r.full_url for r in fake.requests[-3:]]
        self.assertTrue(all(u.startswith("https://api.atlassian.com/ex/jira/abc-123/") for u in later))

    def test_bearer_when_basic_is_refused(self):
        fake = FakeJira(scoped=True, scoped_auth="Bearer")
        trial = self.cfg.trial(token="ATATTscoped")
        JiraClient(trial, fake).test()
        self.assertEqual(trial.data["api_auth"], "bearer")

    def test_check_the_connection(self):
        trial = self.cfg.trial(token="ATATTscoped")
        steps = {s["step"]: s for s in JiraClient(trial, FakeJira(scoped=True)).diagnose()}
        self.assertTrue(steps["API token"]["ok"])
        self.assertTrue(steps["Reach the Jira site"]["ok"])
        self.assertFalse(steps["Site, email + token (classic token): boards"]["ok"])
        self.assertTrue(steps["api.atlassian.com, email + token (token with scopes): boards"]["ok"])
        bad = {s["step"]: s for s in JiraClient(trial, FakeJira(scoped=True, scoped_auth="Nobody")).diagnose()}
        self.assertIn("scope does not match", bad["api.atlassian.com, email + token (token with scopes): boards"]["detail"])
        self.assertNotIn("ATATTscoped", json.dumps(list(bad.values())))
        pasted = self.cfg.trial(token="ATATT3x abc\ndef ")                 # copied across a line break
        self.assertEqual(pasted.data["token"], "ATATT3xabcdef")
        odd = {s["step"]: s for s in JiraClient(self.cfg.trial(token="Token for SurplyLive"), FakeJira()).diagnose()}
        self.assertIn("not its name", odd["API token"]["detail"])

    def test_token_stays_private(self):
        self.assertNotIn("secret", json.dumps(self.cfg.public()))
        self.assertTrue(self.cfg.public()["ready"])
        self.cfg.update(token="")                                           # empty keeps the saved token
        self.assertEqual(self.cfg.data["token"], "secret-token")
        self.cfg.forget()
        self.assertFalse(self.cfg.public()["hasToken"])


class Importing(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.store = SprintStore(Path(self.dir.name) / "sprints.json", today="2026-12-03")
        self.cfg = cfg = JiraConfig(Path(self.dir.name) / "jira.json")
        cfg.update(url="x.atlassian.net", email="me@example.com", token="t", board={"id": 7, "name": "Team"})
        self.client = JiraClient(cfg, FakeJira())

    def tearDown(self):
        self.dir.cleanup()

    def test_jira_sprint_becomes_the_active_sprint_once(self):
        r = self.store.import_jira(self.client.fetch())
        self.assertTrue(r["new_sprint"])
        s = self.store.active()
        self.assertEqual((s["name"], s["goal"], s["start"], s["end"]), ("Sprint 14", "Checkout in one click", "2026-11-30", "2026-12-11"))
        self.assertEqual(s["committed"], 18)                                # the total at the first fetch
        self.assertEqual(current(s, "2026-12-03")["done"], 8)               # SL-1 (resolved) + SL-3 (done in Jira)
        self.store.update(s["id"], goal="Our own words", why="So customers pay faster")
        r = self.store.import_jira(self.client.fetch())
        self.assertFalse(r["new_sprint"])
        self.assertEqual(r["added"], [])
        self.assertEqual(len([x for x in self.store.sprints() if x.get("jira_id") == 99]), 1)
        self.assertEqual(self.store.active()["goal"], "Our own words")      # your own goal is kept
        self.assertEqual(self.store.active()["committed"], 18)

    def test_board_without_sprints(self):
        fake = FakeJira(kanban=True)
        with self.assertRaises(JiraError) as e:                         # no SurplyLive sprint yet
            JiraClient(self.cfg, fake).fetch()
        self.assertIn("Make a sprint in SurplyLive first", str(e.exception))
        self.cfg.update(label='sprint-1"')
        got = JiraClient(self.cfg, fake).fetch(since="2026-11-30")
        self.assertIsNone(got["sprint"])
        self.assertEqual(sorted(got["stories"]), ["SL-1", "SL-2", "SL-3", "SL-4"])
        jql = [dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.full_url).query)).get("jql")
               for r in fake.requests if r.full_url.split("?")[0].endswith("/board/7/issue")][0]
        self.assertEqual(jql, '(statusCategory != Done OR resolved >= "2026-11-30") AND labels = "sprint-1"')
        with tempfile.TemporaryDirectory() as d:
            store = SprintStore(Path(d) / "sprints.json", today="2026-12-03")
            mine = store.create("Sprint 1", "First release", "2026-11-30", "2026-12-11", 0)
            res = store.import_jira(got)
            self.assertTrue(res["board_mode"])
            s = store.active()
            self.assertEqual((s["name"], s["goal"], s["start"]), ("Sprint 1", "First release", "2026-11-30"))
            self.assertEqual(len(s["stories"]), 4)
            self.assertEqual(s["committed"], 18)
            self.assertEqual(sum(1 for x in store.data["sprints"] if x.get("jira_board") == 7), 1)
            self.assertEqual(s["id"], mine["id"])

    def test_stories_that_left_the_sprint_are_removed(self):
        self.store.import_jira(self.client.fetch())
        self.client.opener.issues = ISSUES[:2]
        r = self.store.import_jira(self.client.fetch())
        self.assertEqual(sorted(r["removed"]), ["SL-3", "SL-4"])


if __name__ == "__main__":
    unittest.main()
