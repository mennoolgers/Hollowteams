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

    def update(self, url=None, email=None, token=None, board=None):
        self._apply(url, email, token, board)
        self.save()

    def _apply(self, url, email, token, board):
        if url is not None:
            new = clean_url(url)
            if new != self.data.get("url"):
                self.data.pop("points_field", None)
                self.data.pop("board", None)
                self.data.pop("api_base", None)
            self.data["url"] = new
        if email is not None:
            self.data["email"] = str(email).strip()
        if token:                                               # empty: keep the saved token
            self.data["token"] = str(token).strip()
            self.data.pop("api_base", None)                     # a new token may be a different kind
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
                "board": d.get("board") or None, "ready": bool(d.get("url") and d.get("token") and d.get("board"))}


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
        try:
            return self._request(base, path, params)
        except urllib.error.HTTPError as e:
            if e.code in (401, 403) and d.get("email") and not base.startswith(GATEWAY):
                gateway = self._gateway()                      # perhaps a token with scopes
                if gateway:
                    try:
                        data = self._request(gateway, path, params)
                    except urllib.error.HTTPError as e2:
                        raise self._http_error(e2.code, scoped=True) from None
                    except (urllib.error.URLError, OSError, ValueError):
                        raise self._http_error(e.code) from None
                    d["api_base"] = gateway
                    self.cfg.remember()
                    return data
            raise self._http_error(e.code, scoped=base.startswith(GATEWAY)) from None
        except ssl.SSLError:
            raise JiraError("A secure connection to Jira could not be made. Run update_mac.command once more, "
                            "or ask IT whether Jira can be reached from this Mac.") from None
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, "reason", e)
            if isinstance(reason, ssl.SSLError):
                raise JiraError("A secure connection to Jira could not be made. Run update_mac.command once more, "
                                "or ask IT whether Jira can be reached from this Mac.") from None
            raise JiraError(f"Could not reach Jira at {d['url']}. Check the address and the internet "
                            "(or the VPN).") from None
        except ValueError:
            raise JiraError("Jira sent something that is not readable. Is the address the Jira site itself?") from None

    def _request(self, base, path, params=None, auth=True):
        """One read (GET) request. SurplyLive never sends anything else to Jira."""
        d = self.cfg.data
        url = base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "SurplyLive"}, method="GET")
        if auth and d.get("email"):
            pair = f"{d['email']}:{d['token']}".encode()
            req.add_header("Authorization", "Basic " + base64.b64encode(pair).decode())
        elif auth:
            req.add_header("Authorization", "Bearer " + d["token"])
        with self.opener(req) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")

    def _gateway(self):
        """api.atlassian.com/ex/jira/<cloud id> for this site, or None. The cloud id is public."""
        try:
            info = self._request(self.cfg.data["url"], "/_edge/tenant_info", auth=False)
            cloud_id = str(info.get("cloudId") or "").strip()
        except Exception:  # noqa: BLE001 - not a Jira Cloud site, or not reachable: no gateway
            return None
        return GATEWAY + cloud_id if cloud_id and all(c.isalnum() or c == "-" for c in cloud_id) else None

    @staticmethod
    def _http_error(code, scoped=False):
        if code == 401:
            return JiraError("Jira did not accept the email and token. Check both (Jira Cloud needs your email "
                             "plus an API token)." + (" For a token with scopes, also check its scopes." if scoped else ""))
        if code == 403:
            return JiraError("The token works, but Jira does not allow this. " +
                             ("The token may be missing a scope (see the list in the README), or you cannot "
                              "see this board." if scoped else
                              "Your company may have closed API access, or you cannot see this board."))
        if code == 404:
            return JiraError("Jira could not find this. Check the address, or choose the board again.")
        return JiraError(f"Jira answered with an error ({code}). Try again in a moment.")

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

    def issues(self, sprint_id, points_field):
        """{key: story} for the sprint, without sub-tasks. Never asks for people."""
        fields = ",".join(["summary", "status", "created", "resolutiondate", "issuetype", points_field])
        out, start = {}, 0
        while True:
            data = self._get(f"/rest/agile/1.0/sprint/{sprint_id}/issue",
                             {"fields": fields, "startAt": start, "maxResults": 100})
            items = data.get("issues") or []
            for it in items:
                f = it.get("fields") or {}
                if (f.get("issuetype") or {}).get("subtask"):
                    continue
                status = f.get("status") or {}
                pts = f.get(points_field)
                try:
                    pts = max(0.0, float(pts)) if pts not in (None, "") else 0.0
                except (TypeError, ValueError):
                    pts = 0.0
                key = str(it.get("key") or "")[:40]
                if not key:
                    continue
                out[key] = {"key": key, "title": str(f.get("summary") or key)[:120], "points": pts,
                            "status": str(status.get("name") or "")[:40],
                            "done": (status.get("statusCategory") or {}).get("key") == "done",
                            # a resolution date only counts while the issue is done (reopened ones lose it)
                            "resolved": str(f.get("resolutiondate") or "")[:10] if (status.get("statusCategory") or {}).get("key") == "done" else "",
                            "created": str(f.get("created") or "")[:10]}
            start += len(items)
            if not items or start >= int(data.get("total") or 0):
                break
        return out

    def fetch(self):
        """The board's active sprint and its stories."""
        board = self.cfg.data.get("board") or {}
        if not board.get("id"):
            raise JiraError("Choose your board first.")
        sprint = self.active_sprint(board["id"])
        stories = self.issues(sprint["id"], self.points_field(board["id"]))
        return {"sprint": sprint, "stories": stories, "board": board}
