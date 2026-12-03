"""An optional, read-only Jira connection for the Sprints panel: fetches the active sprint of one board.

Works with a personal API token (no admin rights needed):
  - Jira Cloud (yourcompany.atlassian.net): your email plus an API token from
    id.atlassian.com, Security, API tokens. A token with scopes (read-only) works too: those only
    work through api.atlassian.com, so when the site itself refuses the token, SurplyLive asks the
    site for its cloud id and goes through api.atlassian.com instead (and remembers that).
  - Jira Server / Data Center: a personal access token (leave the email empty)

Only what the sprint needs is requested: the issue key, summary, status, story points, created and
resolved dates, and the sprint's name, dates and goal. People (assignee, reporter and so on) are
never requested, so they never reach SurplyLive.

The connection details are kept in jira.json in the SurplyLive folder (readable by you only). The
token is never sent to the window, the screen or the log.

Paste and CSV keep working without this: when Jira cannot be reached, the panel just says why.
"""
import base64
import json
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request

from settings import HERE

CONFIG_FILE = HERE / "jira.json"
GATEWAY = "https://api.atlassian.com/ex/jira/"   # where tokens with scopes must go (Jira Cloud)
POINT_NAMES = ("story points", "story point estimate", "story points estimate", "storypoints")
TIMEOUT = 20


SSL_MESSAGE = ("A secure connection to Jira could not be made. Run update_mac.command once more, or ask IT "
               "whether Jira can be reached from this Mac.")


def _jira_message(err):
    """Jira's own short explanation from an error answer (never longer than a line)."""
    try:
        body = json.loads(err.read().decode("utf-8", "replace") or "{}")
    except Exception:  # noqa: BLE001
        return ""
    msg = body.get("message") or " ".join(body.get("errorMessages") or []) if isinstance(body, dict) else ""
    return " ".join(str(msg or "").split())[:160]


class JiraError(ValueError):
    """A problem with a plain message for the panel."""


def _ssl_context():
    try:
        import certifi                                          # the up-to-date list of trusted certificates
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:  # noqa: BLE001 - fall back to the system's own list
        return ssl.create_default_context()


def clean_url(url):
    url = str(url or "").strip().rstrip("/")
    if not url:
        return ""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    parts = urllib.parse.urlsplit(url)
    if not parts.netloc or " " in parts.netloc:
        raise JiraError("That does not look like a Jira address. It looks like yourcompany.atlassian.net.")
    path = parts.path
    for tail in ("/jira", "/secure", "/browse", "/projects"):     # someone pasted a page address
        if tail in path and "atlassian.net" in parts.netloc:
            path = ""
    return f"{parts.scheme}://{parts.netloc}{path.rstrip('/')}"


class JiraConfig:
    """jira.json: {"url", "email", "token", "board": {"id", "name"}, "points_field"}."""

    def __init__(self, path=CONFIG_FILE):
        self.path = path
        self.persist = True
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(self.data, dict):
                self.data = {}
        except (OSError, ValueError):
            self.data = {}

    def save(self):
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)                                # only you can read it
        except OSError:
            pass
        tmp.replace(self.path)

    def trial(self, url=None, email=None, token=None):
        """A copy with new connection details, to test before anything is saved."""
        t = JiraConfig.__new__(JiraConfig)
        t.path, t.data, t.persist = self.path, dict(self.data), False
        t._apply(url, email, token, None)
        return t

    def remember(self):
        """Save what was learned (the story points field, the address that works), unless this is a trial."""
        if self.persist:
            self.save()

    def update(self, url=None, email=None, token=None, board=None, label=None):
        self._apply(url, email, token, board)
        if label is not None:                                   # boards without sprints: only this label
            self.data["label"] = str(label).strip()[:60]
        self.save()

    def _apply(self, url, email, token, board):
        if url is not None:
            new = clean_url(url)
            if new != self.data.get("url"):
                self.data.pop("points_field", None)
                self.data.pop("board", None)
                self.data.pop("api_base", None)
                self.data.pop("api_auth", None)
            self.data["url"] = new
        if email is not None:
            self.data["email"] = "".join(str(email).split())
        if token:                                               # empty: keep the saved token
            self.data["token"] = "".join(str(token).split())   # tokens never have spaces: drop pasted ones
            self.data.pop("api_base", None)                     # a new token may be a different kind
            self.data.pop("api_auth", None)
        if board is not None:
            self.data["board"] = board or None
            self.data.pop("points_field", None)

    def forget(self):
        self.data = {}
        try:
            self.path.unlink()
        except OSError:
            pass

    def public(self):
        """What the window may see: never the token."""
        d = self.data
        return {"url": d.get("url") or "", "email": d.get("email") or "", "hasToken": bool(d.get("token")),
                "board": d.get("board") or None, "label": d.get("label") or "", "ready": bool(d.get("url") and d.get("token") and d.get("board"))}


class JiraClient:
    def __init__(self, config, opener=None):
        self.cfg = config
        self.opener = opener or (lambda req: urllib.request.urlopen(req, timeout=TIMEOUT, context=_ssl_context()))

    # ---- talking to Jira
    @property
    def cloud(self):
        return "atlassian.net" in (self.cfg.data.get("url") or "") or bool(self.cfg.data.get("email"))

    def _get(self, path, params=None):
        d = self.cfg.data
        if not d.get("url") or not d.get("token"):
            raise JiraError("Fill in the Jira address and the API token first.")
        base = d.get("api_base") or d["url"]
        style = d.get("api_auth") or ("basic" if d.get("email") else "bearer")
        try:
            return self._request(base, path, params, style)
        except urllib.error.HTTPError as e:
            first = (e.code, _jira_message(e))
            if e.code in (401, 403) and d.get("email") and not base.startswith(GATEWAY):
                gateway = self._gateway()                      # perhaps a token with scopes
                if gateway:
                    last = first
                    for try_style in ("basic", "bearer"):      # Atlassian's docs say basic; some need bearer
                        try:
                            data = self._request(gateway, path, params, try_style)
                        except urllib.error.HTTPError as e2:
                            last = (e2.code, _jira_message(e2))
                            continue
                        except (urllib.error.URLError, OSError, ValueError):
                            break
                        d["api_base"], d["api_auth"] = gateway, try_style
                        self.cfg.remember()
                        return data
                    raise self._http_error(*last, scoped=True) from None
            raise self._http_error(*first, scoped=base.startswith(GATEWAY)) from None
        except ssl.SSLError:
            raise JiraError(SSL_MESSAGE) from None
        except (urllib.error.URLError, OSError) as e:
            if isinstance(getattr(e, "reason", e), ssl.SSLError):
                raise JiraError(SSL_MESSAGE) from None
            raise JiraError(f"Could not reach Jira at {d['url']}. Check the address and the internet "
                            "(or the VPN).") from None
        except ValueError:
            raise JiraError("Jira sent something that is not readable. Is the address the Jira site itself?") from None

    def _request(self, base, path, params=None, style="basic"):
        """One read (GET) request. SurplyLive never sends anything else to Jira.
        style: "basic" (email and token), "bearer" (the token alone) or None (no token: public)."""
        d = self.cfg.data
        url = base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "SurplyLive"}, method="GET")
        if style == "basic":
            pair = f"{d.get('email', '')}:{d['token']}".encode()
            req.add_header("Authorization", "Basic " + base64.b64encode(pair).decode())
        elif style == "bearer":
            req.add_header("Authorization", "Bearer " + d["token"])
        with self.opener(req) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")

    def diagnose(self):
        """Every step of the connection, one by one, in plain words: where it goes wrong. Never shows
        the token; Jira's own short answer is included."""
        d = self.cfg.data
        steps = []

        def add(name, ok, detail):
            steps.append({"step": name, "ok": ok, "detail": detail})

        def call(base, path, style, params=None):
            try:
                self._request(base, path, params, style)
                return True, "works"
            except urllib.error.HTTPError as e:
                msg = _jira_message(e)
                return False, f"Jira answered {e.code}" + (f": {msg}" if msg else "")
            except Exception as e:  # noqa: BLE001
                reason = getattr(e, "reason", e)
                if isinstance(reason, ssl.SSLError) or isinstance(e, ssl.SSLError):
                    return False, "no secure connection (certificates): " + type(reason).__name__
                return False, f"could not reach it ({type(reason).__name__}: {str(reason)[:120]})"

        url, email, token = d.get("url") or "", d.get("email") or "", d.get("token") or ""
        add("Jira address", bool(url), url or "missing")
        add("Email", bool(email) and "@" in email and " " not in email,
            (email[:2] + "…@" + email.split("@")[-1]) if "@" in email else ("empty (only for Jira Server)" if not email else "does not look like an email"))
        shape = f"{len(token)} characters"
        if token.startswith("ATATT"):
            shape += ", looks like an Atlassian API token"
        elif token:
            shape += ", does not start with ATATT like Atlassian API tokens do (is this the token itself, not its name?)"
        if any(c.isspace() for c in token):
            shape += ", contains a space or line break"
        add("API token", bool(token) and not any(c.isspace() for c in token), shape if token else "missing")
        if not url or not token:
            return steps
        try:
            info = self._request(url, "/_edge/tenant_info", style=None)
            cloud_id = str(info.get("cloudId") or "")
            add("Reach the Jira site", True, "Jira Cloud, cloud id found" if cloud_id else "reached (no cloud id: Jira Server?)")
        except Exception as e:  # noqa: BLE001
            cloud_id = ""
            ok, detail = call(url, "/status", None)
            add("Reach the Jira site", ok, detail if not ok else "reached (no cloud id: Jira Server?)")
        gateway = GATEWAY + cloud_id if cloud_id else None
        api = 3 if self.cloud else 2
        tries = [("Site, email + token (classic token)", url, "basic" if email else "bearer")]
        if gateway:
            tries += [("api.atlassian.com, email + token (token with scopes)", gateway, "basic"),
                      ("api.atlassian.com, token alone (token with scopes)", gateway, "bearer")]
        for name, base, style in tries:
            ok, detail = call(base, "/rest/agile/1.0/board", style, {"maxResults": 1})
            add(name + ": boards", ok, detail)
            if not ok:
                ok2, detail2 = call(base, f"/rest/api/{api}/serverInfo", style)
                add(name + ": basic Jira info", ok2, detail2)
        if any("scope" in x["detail"].lower() for x in steps) and not any(x["ok"] for x in steps if x["step"].endswith(": boards")):
            add("Conclusion", False, "the token is right, but misses a scope: make a new token with all scopes from the "
                "README, including read:project:jira, or a classic token without scopes")
        return steps

    @staticmethod
    def _http_error(code, message="", scoped=False):
        said = f" (Jira says: {message})" if message else ""
        if code == 401 and "scope" in message.lower():
            return JiraError("The token is right, but it misses a permission (scope) Jira needs for this. "
                             "Scopes cannot be added later: make a new token with all scopes from the README "
                             "(including read:project:jira), or a classic token without scopes." + said)
        if code == 401:
            return JiraError("Jira did not accept the email and token. Check both (Jira Cloud needs your email "
                             "plus an API token)." + (" For a token with scopes, also check its scopes." if scoped else "") +
                             said + " Press Check the connection to see each step.")
        if code == 403:
            return JiraError("The token works, but Jira does not allow this. " +
                             ("The token may be missing a scope (see the list in the README), or you cannot "
                              "see this board." if scoped else
                              "Your company may have closed API access, or you cannot see this board.") + said)
        if code == 404:
            return JiraError("Jira could not find this. Check the address, or choose the board again." + said)
        return JiraError(f"Jira answered with an error ({code}). Try again in a moment." + said)

    def _gateway(self):
        """api.atlassian.com/ex/jira/<cloud id> for this site, or None. The cloud id is public."""
        try:
            info = self._request(self.cfg.data["url"], "/_edge/tenant_info", style=None)
            cloud_id = str(info.get("cloudId") or "").strip()
        except Exception:  # noqa: BLE001 - not a Jira Cloud site, or not reachable: no gateway
            return None
        return GATEWAY + cloud_id if cloud_id and all(c.isalnum() or c == "-" for c in cloud_id) else None

    def test(self):
        """Is the address and token right? Asks for one board: nothing about you is read."""
        self._get("/rest/agile/1.0/board", {"maxResults": 1})
        return True

    def boards(self, name=""):
        params = {"maxResults": 50}
        if str(name or "").strip():
            params["name"] = str(name).strip()
        data = self._get("/rest/agile/1.0/board", params)
        out = []
        for b in data.get("values") or []:
            loc = b.get("location") or {}
            label = b.get("name") or f"Board {b.get('id')}"
            if loc.get("projectKey"):
                label += f" ({loc['projectKey']})"
            out.append({"id": b.get("id"), "name": label, "type": b.get("type") or ""})
        return out

    def points_field(self, board_id):
        """The field that holds the story points: the board's own estimate field, else the field
        named Story Points / Story point estimate."""
        cached = self.cfg.data.get("points_field")
        if cached:
            return cached
        field = None
        try:
            conf = self._get(f"/rest/agile/1.0/board/{board_id}/configuration")
            est = (conf.get("estimation") or {}).get("field") or {}
            if est.get("fieldId") and est.get("fieldId") != "timeoriginalestimate":
                field = est["fieldId"]
        except JiraError:
            pass
        if not field:
            fields = self._get(f"/rest/api/{3 if self.cloud else 2}/field")
            for f in fields if isinstance(fields, list) else []:
                if str(f.get("name") or "").strip().lower() in POINT_NAMES:
                    field = f.get("id")
                    break
        if not field:
            raise JiraError("No story points field was found in this Jira. You can still paste or use a CSV file.")
        self.cfg.data["points_field"] = field
        self.cfg.remember()
        return field

    def active_sprint(self, board_id):
        data = self._get(f"/rest/agile/1.0/board/{board_id}/sprint", {"state": "active"})
        sprints = data.get("values") or []
        if not sprints:
            raise JiraError("This board has no active sprint right now.")
        s = sprints[-1]
        return {"id": s.get("id"), "name": str(s.get("name") or "Sprint"), "goal": str(s.get("goal") or ""),
                "start": str(s.get("startDate") or "")[:10], "end": str(s.get("endDate") or "")[:10]}

    @staticmethod
    def _story(it, points_field):
        """One Jira issue as a SurplyLive story, or None for a sub-task. Never keeps people."""
        f = it.get("fields") or {}
        if (f.get("issuetype") or {}).get("subtask"):
            return None
        status = f.get("status") or {}
        pts = f.get(points_field)
        try:
            pts = max(0.0, float(pts)) if pts not in (None, "") else 0.0
        except (TypeError, ValueError):
            pts = 0.0
        key = str(it.get("key") or "")[:40]
        if not key:
            return None
        done = (status.get("statusCategory") or {}).get("key") == "done"
        return {"key": key, "title": str(f.get("summary") or key)[:120], "points": pts,
                "status": str(status.get("name") or "")[:40], "done": done,
                # a resolution date only counts while the issue is done (reopened ones lose it)
                "resolved": str(f.get("resolutiondate") or "")[:10] if done else "",
                "created": str(f.get("created") or "")[:10]}

    def _pages(self, path, points_field, extra=None):
        fields = ",".join(["summary", "status", "created", "resolutiondate", "issuetype", points_field])
        out, start = {}, 0
        while True:
            data = self._get(path, {"fields": fields, "startAt": start, "maxResults": 100, **(extra or {})})
            items = data.get("issues") or []
            for it in items:
                story = self._story(it, points_field)
                if story:
                    out[story["key"]] = story
            start += len(items)
            if not items or start >= int(data.get("total") or 0):
                break
        return out

    def issues(self, sprint_id, points_field):
        """{key: story} for the sprint, without sub-tasks. Never asks for people."""
        return self._pages(f"/rest/agile/1.0/sprint/{sprint_id}/issue", points_field)

    def board_issues(self, board_id, points_field, since, label=""):
        """For a board without sprints: what is not done yet, plus what was finished since `since`
        (the start of your SurplyLive sprint). Optionally only stories with one label."""
        jql = f'(statusCategory != Done OR resolved >= "{since}")'
        label = "".join(c for c in str(label or "") if c not in '"\\').strip()
        if label:
            jql += f' AND labels = "{label}"'
        return self._pages(f"/rest/agile/1.0/board/{board_id}/issue", points_field, {"jql": jql})

    def fetch(self, since=None):
        """The board's active sprint and its stories. A board without sprints (Kanban): its stories
        for your own SurplyLive sprint, from `since` (that sprint's start date); sprint is then None."""
        board = self.cfg.data.get("board") or {}
        if not board.get("id"):
            raise JiraError("Choose your board first.")
        try:
            sprint = self.active_sprint(board["id"])
        except JiraError as e:
            if "support sprints" not in str(e).lower():
                raise
            if not since:
                raise JiraError("This board has no sprints. Make a sprint in SurplyLive first (name, dates and "
                                "goal), then press Get stories again: the board's stories go into that sprint.")
            stories = self.board_issues(board["id"], self.points_field(board["id"]), since, self.cfg.data.get("label"))
            return {"sprint": None, "stories": stories, "board": board}
        stories = self.issues(sprint["id"], self.points_field(board["id"]))
        return {"sprint": sprint, "stories": stories, "board": board}
