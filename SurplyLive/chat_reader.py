"""Reads new messages from Zoom's chat panel on a Mac, the way a screen reader does.

Needs: SurplyLive (or Terminal) allowed under System Settings > Privacy & Security > Accessibility,
and the chat panel open in Zoom (inside the meeting window or popped out).

Only messages that arrive while the app runs are passed on; older ones are skipped.
Nothing leaves your Mac.
"""
import re
import sys
import threading
import time
from collections import Counter

MESSAGE_CELL = "ZMTextMessageCellView"
_NAME_SUFFIX = re.compile(r"\s+(to everyone|to you|\(privately\)|\(direct message\))$", re.I)


# "Open participants panel, closed, 23 participants", "People (12)", "In this meeting (12)", "Deelnemers 8"
_COUNT_WORDS = r"(?:participants?|people|attendees|in this meeting|in the meeting|deelnemers?|personen|mensen)"
_COUNT_AFTER = re.compile(r"(\d{1,5})\s*" + _COUNT_WORDS, re.I)
_COUNT_BEFORE = re.compile(_COUNT_WORDS + r"\D{0,4}?\(?\s*(\d{1,5})\s*\)?", re.I)


NO_ACCESS = ("allow SurplyLive under System Settings > Privacy & Security > Accessibility, then restart "
             "SurplyLive. Is the switch already on? After the app was rebuilt, macOS forgets it: select "
             "SurplyLive in that list, remove it with the minus button, add it again with the plus button "
             "(or run make_app_mac.command once more), then restart SurplyLive")


def count_in(text: str):
    """The number of people in a label like '23 participants' or 'People (12)', else None."""
    text = str(text or "")
    found = _COUNT_AFTER.search(text) or _COUNT_BEFORE.search(text)
    return int(found.group(1)) if found else None


def clean_name(name: str) -> str:
    return _NAME_SUFFIX.sub("", " ".join(str(name).split())).strip() or "Guest"


def before(clock: str, since: float) -> bool:
    """True when a chat time such as '21:02' or '9:02 PM' is earlier (today) than 'since'."""
    m = re.search(r"(\d{1,2}):(\d{2})\s*([ap]\.?m\.?)?", str(clock or ""), re.I)
    if not m or since is None:
        return False
    h, mi = int(m.group(1)), int(m.group(2))
    if m.group(3):
        h = h % 12 + (12 if m.group(3).lower().startswith("p") else 0)
    t = time.localtime(since)
    return h * 60 + mi < t.tm_hour * 60 + t.tm_min - 1


def parse_rows(rows: list) -> list:
    """Turn row snapshots into (sender, group time, text).

    A row snapshot is {"time": "21:02" or None, "values": [texts in order]}.
    The first message of a group has a time and [sender, ..., message];
    follow-up messages only have [message] and belong to the sender above.
    """
    messages, sender, group_time = [], None, None
    for row in rows:
        if not row or not row["values"]:
            continue
        if row["time"] is not None and len(row["values"]) >= 2:
            sender, group_time = clean_name(row["values"][0]), row["time"]
        if sender is None:
            continue                     # the group's header scrolled out of view
        messages.append((sender, group_time, row["values"][-1]))
    return messages


# ---------------------------------------------------------------------------
# Names of the people in the call (for Spin the wheel), from the Participants panel (Zoom) or
# the People panel (Teams). Only readable while that panel is open; names are kept once seen.
# ---------------------------------------------------------------------------
ROSTER_MARK = re.compile(r"participant|roster|in this meeting|in the meeting|in deze vergadering|deelnemers|"
                         r"attendees|aanwezigen|people in|personen in", re.I)
ROSTER_ITEM = ("AXRow", "AXCell", "AXListItem", "AXTreeItem", "AXOutlineRow", "AXButton", "AXGroup")
STATUS_WORD = re.compile(r"\b(muted|unmuted|mute|unmute|mic|microphone|camera|video|audio|speaking|raised|hand|"
                         r"organi[sz]er|presenter|attendee|host|co-host|guest|external|unverified|me|you|"
                         r"gedempt|organisator|gast|extern|camera uit|presentator|deelnemer)\b", re.I)
NOT_A_NAME = re.compile(r"particip|\b(invite|invited|total|uitnodigen|mute all|everyone|iedereen|in this meeting|in the meeting|"
                        r"suggested|suggestions|lobby|waiting|wachtruimte|share|copy|search|zoeken|more|meer|options|"
                        r"opties|people|personen|attendees|aanwezigen|deelnemers|close|sluiten|admit|toelaten|chat)\b|"
                        r"https?:|@|\d{3,}|^\W*$", re.I)


def roster_name(label: str):
    """A person's name from a line in the participants list, or None."""
    text = " ".join(str(label or "").split())
    if not text or len(text) > 120:
        return None
    text = re.sub(r"\s*\((?:[^)]*)\)", "", text).strip()           # (Host, me), (Guest), (Organizer)
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if not parts:
        return None
    if len(parts) >= 2 and not STATUS_WORD.search(parts[1]) and len(parts[1].split()) <= 3 \
            and not STATUS_WORD.search(parts[0]):
        name = f"{parts[1]} {parts[0]}"                                # Teams: "Ribeiro, Ana"
    else:
        name = parts[0]
    name = re.sub(r"\s+(?:is |has )?(?:speaking|muted|gedempt)$", "", name, flags=re.I).strip(" -·:")
    if not (2 <= len(name) <= 50) or NOT_A_NAME.search(name) or not re.search(r"[^\W\d_]", name):
        return None
    if STATUS_WORD.fullmatch(name.lower()):
        return None
    return name


def read_roster(get, roots, limit=15000):
    """Names in the open participants list under these accessibility elements (a set)."""
    names = set()
    stack = [(el, 0, False) for el in roots]
    seen = 0
    while stack and seen < limit:
        el, depth, inside = stack.pop()
        seen += 1
        role = str(get(el, "AXRole") or "")
        label = " ".join(str(get(el, a) or "") for a in ("AXTitle", "AXDescription", "AXDOMIdentifier", "AXIdentifier"))
        if not inside and len(label) < 120 and ROSTER_MARK.search(label) and role not in ("AXButton", "AXStaticText"):
            inside = True
        elif inside and role in ROSTER_ITEM:
            first = None
            for a in ("AXTitle", "AXDescription", "AXValue"):
                value = get(el, a)
                if value:
                    first = roster_name(value)
                    if first:
                        break
            if first is None:                                          # else: its first piece of text
                for child in (get(el, "AXChildren") or [])[:6]:
                    if str(get(child, "AXRole") or "") == "AXStaticText":
                        first = roster_name(get(child, "AXValue") or get(child, "AXTitle"))
                        if first:
                            break
            if first and role != "AXGroup":
                names.add(first)
                continue
        if depth < 60:
            stack.extend((c, depth + 1, inside) for c in get(el, "AXChildren") or [])
    return names


class ZoomChatReader(threading.Thread):
    def __init__(self, on_message, interval: float = 0.6):
        super().__init__(daemon=True)
        self.on_message = on_message
        self.interval = interval
        self.status = "starting"
        self._running = True
        self._seen = set()
        self._primed = False
        self._table = None
        self._last_search = 0.0
        self.people = None               # people in the meeting (from the Participants button)
        self.names = set()               # names seen in the Participants panel
        self._names_at = 0.0
        self._since = None               # when this reader first saw the chat
        self._people_el = None
        self._people_at = 0.0

    def stop(self):
        self._running = False

    def _count_people(self):
        """Zoom writes the number on its Participants button: '..., 23 participants'."""
        if time.time() - self._people_at < 3:
            return
        self._people_at = time.time()
        el = self._people_el
        n = count_in(self._get(el, "AXDescription")) if el is not None else None
        if n is None:
            self._people_el = None
            apps = [a for a in self._ws.sharedWorkspace().runningApplications()
                    if str(a.bundleIdentifier() or "") == "us.zoom.xos"]
            if apps:
                root = self._app_el(apps[0].processIdentifier())
                stack = [(w, 0) for w in self._get(root, "AXWindows") or []]
                seen = 0
                while stack and seen < 6000:
                    e, depth = stack.pop()
                    seen += 1
                    if self._get(e, "AXRole") == "AXButton" and \
                            (self._get(e, "AXIdentifier") == "participant"
                             or "participant" in str(self._get(e, "AXDescription") or "").lower()):
                        n = count_in(self._get(e, "AXDescription"))
                        if n is not None:
                            self._people_el = e
                            break
                    if depth < 40:
                        stack.extend((c, depth + 1) for c in self._get(e, "AXChildren") or [])
        self.people = n

    # ---- macOS accessibility helpers ---------------------------------------
    def _setup(self):
        from AppKit import NSWorkspace
        from HIServices import (AXIsProcessTrusted, AXUIElementCopyAttributeValue,
                                AXUIElementCreateApplication)
        self._ws, self._trusted = NSWorkspace, AXIsProcessTrusted
        self._copy, self._app_el = AXUIElementCopyAttributeValue, AXUIElementCreateApplication

    def _get(self, el, name):
        err, value = self._copy(el, name, None)
        return value if err == 0 else None

    def _find_table(self):
        apps = [a for a in self._ws.sharedWorkspace().runningApplications()
                if str(a.bundleIdentifier() or "") == "us.zoom.xos"]
        if not apps:
            return None, "Zoom is not running"
        root = self._app_el(apps[0].processIdentifier())
        windows = [w for w in self._get(root, "AXWindows") or []
                   if re.search(r"meeting|vergadering", str(self._get(w, "AXTitle") or ""), re.I) or
                   not re.search(r"team chat|workplace|^zoom$", str(self._get(w, "AXTitle") or "").strip(), re.I)]
        stack = [(w, 0) for w in windows]
        while stack:
            el, depth = stack.pop()
            if self._get(el, "AXRole") == "AXTable":
                desc = str(self._get(el, "AXDescription") or "")
                if desc.lower().startswith("chat list") or self._has_messages(el):
                    return el, None
                continue
            if depth < 40:
                stack.extend((c, depth + 1) for c in self._get(el, "AXChildren") or [])
        return None, "open the Chat panel in Zoom"

    def _has_messages(self, table):
        for row in (self._get(table, "AXChildren") or [])[:6]:
            for cell in self._get(row, "AXChildren") or []:
                if self._get(cell, "AXIdentifier") == MESSAGE_CELL:
                    return True
        return False

    def _snapshot(self, table):
        rows = []
        children = self._get(table, "AXChildren")
        if children is None:
            return None                      # the table is gone (panel closed)
        for row in children:
            if self._get(row, "AXRole") != "AXRow":
                continue
            snap = None
            for cell in self._get(row, "AXChildren") or []:
                if self._get(cell, "AXIdentifier") != MESSAGE_CELL:
                    continue
                snap = {"time": None, "values": []}
                for part in self._get(cell, "AXChildren") or []:
                    role = self._get(part, "AXRole")
                    if role == "AXStaticText":
                        snap["time"] = str(self._get(part, "AXValue") or "")
                    elif role == "AXUnknown":
                        value = self._get(part, "AXValue")
                        if value not in (None, ""):
                            snap["values"].append(str(value))
                break
            rows.append(snap)
        return rows

    # ---- main loop ----------------------------------------------------------
    def _new_messages(self, messages):
        counts, keys = Counter(), []
        for m in messages:
            counts[m] += 1
            keys.append((m, counts[m]))
        fresh = [k for k in keys if k not in self._seen]
        self._seen.update(keys)
        history = not self._primed          # first look: everything already there is old
        self._primed = True
        if self._since is None:
            self._since = time.time()
        # a message from before SurplyLive started reading (e.g. loaded by scrolling up) is old too
        return [(m, n, history or before(m[1], self._since)) for m, n in fresh]

    def run(self):
        if sys.platform != "darwin":
            self.status = "only available on a Mac"
            return
        try:
            self._setup()
        except ImportError:
            self.status = "helper missing: run setup_mac.command"
            return
        while self._running:
            try:
                if not self._trusted():
                    self.status = NO_ACCESS
                    time.sleep(2)
                    continue
                try:
                    self._count_people()
                except Exception:  # noqa: BLE001 - the count is a bonus; the chat matters more
                    self.people = None
                if time.time() - self._names_at > 5:
                    self._names_at = time.time()
                    try:
                        apps = [a for a in self._ws.sharedWorkspace().runningApplications()
                                if str(a.bundleIdentifier() or "") == "us.zoom.xos"]
                        if apps:
                            root = self._app_el(apps[0].processIdentifier())
                            windows = [w for w in self._get(root, "AXWindows") or []
                                       if re.search(r"meeting|participant|vergadering|deelnemer",
                                                    str(self._get(w, "AXTitle") or ""), re.I)]
                            self.names |= read_roster(self._get, windows)
                    except Exception:  # noqa: BLE001 - names are a bonus too
                        pass
                if self._table is None:
                    if time.time() - self._last_search < 2:
                        time.sleep(self.interval)
                        continue
                    self._last_search = time.time()
                    self._table, problem = self._find_table()
                    if self._table is None:
                        self.status = problem
                        continue
                rows = self._snapshot(self._table)
                if rows is None:
                    self._table = None
                    continue
                self.status = "reading the chat"
                for (sender, when, text), n, history in self._new_messages(parse_rows(rows)):
                    self.on_message(sender, text, "zoom:" + sender, history=history,
                                    key=f"zoom:{sender}|{when}|{text}|{n}")
            except Exception as exc:  # noqa: BLE001 - keep reading, report the problem
                self.status = f"problem: {exc}"
                self._table = None
            time.sleep(self.interval)


# ---------------------------------------------------------------------------
# Microsoft Teams (new Teams for Mac)
# ---------------------------------------------------------------------------
TEAMS_BUNDLES = ("com.microsoft.teams2", "com.microsoft.teams")
# Teams in a browser (teams.cloud.microsoft): Microsoft Edge, in its normal and preview versions.
TEAMS_HOSTS = ("teams.cloud.microsoft", "teams.microsoft.com", "teams.live.com")
# The Teams People panel: sections such as "In this meeting (12)" and "Others invited (3)", and one
# row per person ("Menno Olgers, Organizer, Unmuted"; "Olgers, Menno External unfamiliar, Away").
LEFT_OUT_SECTION = re.compile(r"invited|uitgenodigd|suggest|lobby|wachtruimte|waiting|wachtend|not in|niet in|"
                              r"requested|aangevraagd", re.I)
TEAMS_STATUS = re.compile(r"^(available|away|busy|offline|do not disturb|be right back|appear away|in a call|"
                          r"in a meeting|presenting|no response|unmuted|muted|organi[sz]er|co-organi[sz]er|presenter|"
                          r"attendee|guest|external|unfamiliar|external unfamiliar|unknown|beschikbaar|afwezig|"
                          r"bezet|niet storen|zo terug|in een gesprek|in een vergadering|presenteert|geen reactie|"
                          r"gedempt|organisator|presentator|deelnemer|gast|extern|onbekend|camera on|camera off|"
                          r"video on|video off|speaking|hand raised)$", re.I)
MEETING_CHAT = re.compile(r"^(meeting chat|vergaderchat|chat in (de )?vergadering|besprechungschat|"
                          r"conversation de la réunion|chat della riunione|chat de la reunión)$", re.I)
MEETING_STARTED = re.compile(r"meeting started|vergadering (is )?gestart|besprechung gestartet|réunion a commencé", re.I)
EDGE_BUNDLES = ("com.microsoft.edgemac", "com.microsoft.edgemac.Beta",
                "com.microsoft.edgemac.Dev", "com.microsoft.edgemac.Canary")
_LAST_FIRST = re.compile(r"^\s*([^,]+),\s*([^,]+?)\s*$")


def teams_name(name: str) -> str:
    """Teams may write 'Olgers, Menno'; show it as 'Menno Olgers'."""
    name = " ".join(str(name).split())
    match = _LAST_FIRST.match(name)
    return f"{match.group(2)} {match.group(1)}" if match else (name or "Guest")


class TeamsChatReader(threading.Thread):
    """Reads new messages from the Teams meeting chat.

    Teams shows its chat as a web page. Every message has a number, shared by its
    'author-<n>' and 'content-<n>' parts, so new messages are easy to spot.
    """

    def __init__(self, on_message, interval: float = 0.8):
        super().__init__(daemon=True)
        self.on_message = on_message
        self.interval = interval
        self.status = "starting"
        self._running = True
        self._seen = set()
        self._primed = False
        self._list = None
        self._roots = {}                # pid -> accessibility element of that app
        self._found_in = None           # (kind, pid) where the chat list was found
        self._last_check = 0.0          # when we last checked it is still the right list
        self.where = "Teams"
        self._last_search = 0.0
        self.people = None               # people in the meeting (People button badge or panel)
        self._people_at = 0.0
        self.names = set()               # names seen in the People panel
        self._names_at = 0.0
        self._missing_since = None       # since when no meeting chat was found
        self.diag = ""                   # what the last search saw (shown in the window when not reading)
        self._since = None               # when this reader first saw the meeting chat
        self._meeting_started = None
        self.want_names = False          # Spin the wheel asked for the names
        self.names_note = ""
        self._roster = None

    def stop(self):
        self._running = False

    # ---- macOS accessibility helpers ---------------------------------------
    def _setup(self):
        from AppKit import NSWorkspace
        from HIServices import (AXIsProcessTrusted, AXUIElementCopyAttributeValue,
                                AXUIElementCreateApplication, AXUIElementSetAttributeValue)
        self._ws, self._trusted = NSWorkspace, AXIsProcessTrusted
        self._copy, self._app_el, self._set = (AXUIElementCopyAttributeValue, AXUIElementCreateApplication,
                                               AXUIElementSetAttributeValue)

    def _get(self, el, name):
        err, value = self._copy(el, name, None)
        return value if err == 0 else None

    def _children(self, el):
        return self._get(el, "AXChildren") or []

    def _wake(self, root):
        """Teams only builds its readable layer when a helper asks for it."""
        for flag in ("AXManualAccessibility", "AXEnhancedUserInterface"):
            try:
                self._set(root, flag, True)
            except Exception:  # noqa: BLE001
                pass

    def _page_url(self, window):
        """The web address of the tab a browser window shows (or '')."""
        stack, seen = [(window, 0)], 0
        while stack and seen < 400:
            el, depth = stack.pop(0)
            seen += 1
            if self._get(el, "AXRole") == "AXWebArea":
                return str(self._get(el, "AXURL") or "")
            if depth < 14:
                stack.extend((c, depth + 1) for c in self._children(el))
        return ""

    def _teams_windows(self, root):
        """Browser windows showing Teams: by window title, or by the tab's web address."""
        found = []
        for w in self._get(root, "AXWindows") or []:
            title = str(self._get(w, "AXTitle") or "").lower()
            if "teams" in title or any(h in self._page_url(w).lower() for h in TEAMS_HOSTS):
                found.append(w)
        return found

    MEETING_IDS = ("microphone-button", "hangup-button", "roster-button", "callingButtons-showMoreBtn",
                   "video-button", "share-button")

    def _find_list(self, root, browser=False):
        """The chat of the running meeting, and nothing else: never a private or group chat in
        Teams. A chat counts only in a window with the meeting buttons (microphone, People,
        Share). In that window: its only chat, or, when there are several, the one next to the
        "Meeting chat" heading."""
        windows = self._teams_windows(root) if browser else (self._get(root, "AXWindows") or [])
        seen_windows = []
        self.diag = f"{len(windows)} Teams window(s)"
        for window in windows:
            stack, seen, lists, meeting = [(window, 0)], 0, [], False
            heading_at, after_heading, before_heading = None, None, None
            while stack and seen < 20000:                      # in screen order
                el, depth = stack.pop()
                seen += 1
                ident = str(self._get(el, "AXDOMIdentifier") or "")
                if ident == "chat-pane-list":
                    lists.append(el)
                    if heading_at is not None and after_heading is None:
                        after_heading = el
                    continue                                   # no need to look inside the messages
                if ident in self.MEETING_IDS:
                    meeting = True
                if heading_at is None and self._get(el, "AXRole") == "AXHeading" and \
                        MEETING_CHAT.match(str(self._get(el, "AXTitle") or "").strip()):
                    heading_at = len(lists)
                    before_heading = lists[-1] if lists else None
                if depth < 80:
                    stack.extend((c, depth + 1) for c in reversed(self._children(el)))
            title = str(self._get(window, "AXTitle") or "untitled")[:40]
            seen_windows.append(f"'{title}': {'meeting buttons' if meeting else 'no meeting buttons'}, "
                                f"{len(lists)} chat list(s){', Meeting chat heading' if heading_at is not None else ''}")
            self.diag = f"{len(windows)} Teams window(s): " + "; ".join(seen_windows)
            if not (lists and meeting):
                continue
            if len(lists) == 1:
                return lists[0]
            if after_heading is not None:
                return after_heading
            if before_heading is not None:
                return before_heading
        return None

    def _find_ident(self, windows, ident, limit=20000):
        stack, seen = [(w, 0) for w in windows], 0
        while stack and seen < limit:
            el, depth = stack.pop()
            seen += 1
            if str(self._get(el, "AXDOMIdentifier") or "") == ident:
                return el
            if depth < 80:
                stack.extend((c, depth + 1) for c in self._children(el))
        return None

    def _roster_names(self, windows):
        """Names in the open People panel, only from sections like "In this meeting" (not from
        "Others invited" or the lobby). An empty set when the panel is closed."""
        names, ok, seen = set(), True, 0
        stack = [(w, 0) for w in reversed(list(windows))]
        while stack and seen < 25000:
            el, depth = stack.pop()
            seen += 1
            ident = str(self._get(el, "AXDOMIdentifier") or "")
            if ident.startswith("roster-title-section"):
                title = str(self._get(el, "AXTitle") or self._get(el, "AXDescription") or "")
                ok = not LEFT_OUT_SECTION.search(title)
                continue
            if ident.startswith("calling-roster-item-"):
                if ok:
                    name = self._roster_item_name(el)
                    if name:
                        names.add(name)
                continue
            if depth < 80:
                stack.extend((c, depth + 1) for c in reversed(self._children(el)))
        return names

    def _roster_item_name(self, el):
        title = " ".join(str(self._get(el, "AXTitle") or self._get(el, "AXDescription") or "").split())
        for child in self._children(el):                       # tags such as "Guest", "External unfamiliar"
            tag = str(self._get(child, "AXTitle") or "")
            if tag and not self._get(child, "AXDOMIdentifier") and len(tag) < 40:
                title = title.replace(" " + tag, "", 1)
        lead = []
        for part in (p.strip() for p in title.split(",")):
            if not part or TEAMS_STATUS.match(part):
                break
            lead.append(part)
        if not lead:
            return None
        name = f"{lead[1]} {lead[0]}" if len(lead) >= 2 else lead[0]   # "Olgers, Menno" -> "Menno Olgers"
        return roster_name(name)

    def grab_names(self):
        """Asked by Spin the wheel: open People for a moment, take the names, go back to Chat."""
        self.want_names = True

    def _grab(self, sources):
        found, note = set(), "Teams: no meeting found"
        for kind, pid in sources:
            root = self._roots.get(pid)
            if root is None:
                continue
            windows = self._teams_windows(root) if kind == "edge" else (self._get(root, "AXWindows") or [])
            people = self._find_ident(windows, "roster-button")
            if people is None:
                continue
            chat = self._find_ident(windows, "chat-button")
            was_open = bool(self._roster_names(windows))
            if not was_open:
                self._press(people)
            end, last = time.time() + 4.5, set()
            while time.time() < end:
                time.sleep(0.6)
                got = self._roster_names(windows)
                if got and got == last:
                    break
                last = got
            found = last
            if not was_open and chat is not None:
                self._press(chat)                                  # back to the chat
                self._list = None                                  # find the chat list again
            note = f"Teams: {len(found)} {'name' if len(found) == 1 else 'names'} from People" if found \
                else "Teams: no names found in People"
            break
        self.names |= found
        self.names_note = note

    def _press(self, el):
        try:
            from HIServices import AXUIElementPerformAction
            AXUIElementPerformAction(el, "AXPress")
        except Exception:  # noqa: BLE001
            pass

    def _texts(self, el, depth=0, out=None):
        out = [] if out is None else out
        if depth > 5:
            return out
        if self._get(el, "AXRole") == "AXStaticText":
            value = self._get(el, "AXValue")
            if value:
                out.append(str(value))
        for child in self._children(el):
            self._texts(child, depth + 1, out)
        return out

    def _count_people(self, sources):
        """Teams shows the number as a small badge on its People button, and in the People
        panel's heading ('In this meeting (12)'). Checked every few seconds."""
        if time.time() - self._people_at < 3:
            return
        self._people_at = time.time()
        n = None
        if self._roster is not None and self._get(self._roster, "AXRole") is not None:
            n = self._roster_count(self._roster)
        else:
            self._roster = None
        if n is None:
            for kind, pid in sources:
                root = self._roots.get(pid)
                if root is None:
                    continue
                windows = self._teams_windows(root) if kind == "edge" else (self._get(root, "AXWindows") or [])
                windows = [w for w in windows if self._find_ident([w], "roster-button", 8000) is not None]
                stack, seen, heading = [(w, 0) for w in windows], 0, None
                while stack and seen < 20000:
                    el, depth = stack.pop()
                    seen += 1
                    ident = str(self._get(el, "AXDOMIdentifier") or "")
                    if ident == "roster-button":
                        self._roster = el
                        n = self._roster_count(el)
                        if n is not None:
                            break
                        continue
                    if heading is None and self._get(el, "AXRole") in ("AXHeading", "AXStaticText", "AXButton",
                                                                       "AXDisclosureTriangle", "AXGroup"):
                        label = " ".join(str(self._get(el, a) or "") for a in ("AXTitle", "AXDescription", "AXValue"))
                        if len(label) < 80 and re.search(r"in this meeting|in the meeting|in deze vergadering|"
                                                         r"participants|deelnemers", label, re.I):
                            heading = count_in(label) if count_in(label) is not None else \
                                next((int(t) for t in re.findall(r"\((\d{1,5})\)", label)), None)
                    if depth < 80:
                        stack.extend((c, depth + 1) for c in self._children(el))
                if n is None:
                    n = heading
                if n is not None:
                    break
            if n is None:
                self._people_at = time.time() + 12      # not shown right now: look again in 15 s
        self.people = n

    def _roster_count(self, button):
        """A number in the People button's label or in its little badge."""
        label = " ".join(str(self._get(button, a) or "") for a in ("AXTitle", "AXDescription", "AXHelp"))
        n = count_in(label)
        if n is None:
            digits = [t for t in self._texts(button) if t.strip().isdigit()]
            n = int(digits[0]) if digits else None
        if n is None:
            found = re.search(r"\((\d{1,5})\)|\b(\d{1,5})\b", label)
            n = int(found.group(1) or found.group(2)) if found else None
        return n

    # ---- reading the list ------------------------------------------------------
    def snapshot(self, chat_list):
        """[(message number, name, text)] in screen order, or None if the list is gone."""
        if self._get(chat_list, "AXRole") is None:
            return None
        authors, contents = {}, []
        state = {"heading": None, "author": None, "started": None}

        def walk(el, depth):
            ident = str(self._get(el, "AXDOMIdentifier") or "")
            if ident.startswith("control-message-"):           # "Meeting started at 18:21"
                title = str(self._get(el, "AXTitle") or " ".join(self._texts(el)))
                if MEETING_STARTED.search(title):
                    number = ident[len("control-message-"):]
                    if number.isdigit() and (state["started"] is None or int(number) > state["started"]):
                        state["started"] = int(number)
                return
            if ident.startswith("author-"):
                texts = self._texts(el)
                if texts:
                    authors[ident[7:]] = state["author"] = texts[0]
                return
            if ident.startswith("content-") and not ident.startswith("content-control"):
                text = self._get(el, "AXTitle") or self._get(el, "AXDescription") or " ".join(self._texts(el))
                contents.append((ident[8:], str(text or ""), state["heading"], state["author"]))
                return
            if self._get(el, "AXRole") == "AXHeading":
                title = str(self._get(el, "AXTitle") or "")
                state["heading"] = title.rsplit(" by ", 1)[1] if " by " in title else None
            if depth < 16:
                for child in self._children(el):
                    walk(child, depth + 1)

        walk(chat_list, 0)
        self._meeting_started = state["started"]
        messages = []
        for number, text, heading_name, last_author in contents:
            if state["started"] and number.isdigit() and int(number) < state["started"]:
                continue                    # from an earlier session of this (recurring) meeting
            name = authors.get(number) or heading_name or last_author
            if name and text.strip():
                messages.append((number, " ".join(str(name).split()), text.strip()))
        return messages

    def new_messages(self, messages):
        # name: exactly as Teams writes it (tells people apart); shown as teams_name(name)
        fresh = [(number, name, text) for number, name, text in messages if number not in self._seen]
        self._seen.update(number for number, _n, _t in messages)
        history = not self._primed            # first look: what is already there is old
        self._primed = True
        if self._since is None:
            self._since = time.time()

        def old(number):                      # Teams numbers its messages with the time they were sent
            return number.isdigit() and len(number) == 13 and int(number) / 1000 < self._since - 20

        return [(number, name, text, history or old(number)) for number, name, text in fresh]

    def _sources(self):
        """Running Teams apps and Edge browsers, as (kind, pid); new ones are woken up."""
        found = []
        apps = []
        for app in self._ws.sharedWorkspace().runningApplications():
            bundle = str(app.bundleIdentifier() or "")
            kind = "app" if bundle in TEAMS_BUNDLES else "edge" if bundle in EDGE_BUNDLES else None
            if kind is not None:
                apps.append((kind, app.processIdentifier()))
        if not any(k == "app" for k, _p in apps):
            apps += [("app", pid) for pid in self._teams_pids()]   # Teams started after SurplyLive
        for kind, pid in apps:
            if pid not in self._roots:
                self._roots[pid] = self._app_el(pid)
                self._wake(self._roots[pid])        # give it a moment to build its readable layer
                time.sleep(1)
            found.append((kind, pid))
        alive = {pid for _k, pid in found}
        for pid in list(self._roots):
            if pid not in alive:
                del self._roots[pid]
        return sorted(found)                         # the Teams app first, then Edge

    def _teams_pids(self):
        """The Teams app's process, asked of macOS directly (at most every 5 seconds): the list of
        running apps a helper thread sees is not always brought up to date."""
        if time.time() - getattr(self, "_pid_check", 0.0) < 5:
            return getattr(self, "_pid_cache", [])
        self._pid_check = time.time()
        pids = []
        try:
            import subprocess
            out = subprocess.run(["pgrep", "-x", "MSTeams"], capture_output=True, text=True, timeout=3).stdout
            pids = [int(p) for p in out.split() if p.isdigit()]
            if not pids:
                out = subprocess.run(["pgrep", "-x", "Microsoft Teams"], capture_output=True, text=True, timeout=3).stdout
                pids = [int(p) for p in out.split() if p.isdigit()]
        except Exception:  # noqa: BLE001
            pids = []
        self._pid_cache = pids[:1]
        return self._pid_cache

    # ---- main loop ----------------------------------------------------------------
    def run(self):
        if sys.platform != "darwin":
            self.status = "only available on a Mac"
            return
        try:
            self._setup()
        except ImportError:
            self.status = "helper missing: run setup_mac.command"
            return
        while self._running:
            try:
                if not self._trusted():
                    self.status = NO_ACCESS
                    time.sleep(2)
                    continue
                sources = self._sources()
                if not sources:
                    self.status, self._list, self.people = "Teams is not running", None, None
                    time.sleep(2)
                    continue
                try:
                    self._count_people(sources)
                except Exception:  # noqa: BLE001 - the count is a bonus; the chat matters more
                    self.people = None
                if self.want_names:
                    self.want_names = False
                    try:
                        self._grab(sources)
                    except Exception as exc:  # noqa: BLE001
                        self.names_note = f"Teams: could not read the names ({exc})"
                if time.time() - self._names_at > 5:
                    self._names_at = time.time()
                    try:
                        for kind, pid in sources:
                            root = self._roots.get(pid)
                            if root is not None:
                                windows = self._teams_windows(root) if kind == "edge" else (self._get(root, "AXWindows") or [])
                                self.names |= self._roster_names(windows)
                    except Exception:  # noqa: BLE001 - names are a bonus too
                        pass
                if self._list is None:
                    if time.time() - self._last_search < 2:
                        time.sleep(self.interval)
                        continue
                    self._last_search = time.time()
                    teams_open = False
                    for kind, pid in sources:
                        root = self._roots[pid]
                        if kind == "edge":
                            self._wake(root)          # so its tabs' web addresses can be read
                            if not self._teams_windows(root):
                                continue              # Edge without a Teams tab: nothing to read
                        teams_open = True
                        self._wake(root)
                        found = self._find_list(root, browser=(kind == "edge"))
                        if found is not None:
                            if self._found_in != (kind, pid):   # a new place: its chat so far is old
                                self._found_in, self._primed = (kind, pid), False
                            self._list = found
                            self._last_check = time.time()
                            self.where = "Teams (Edge)" if kind == "edge" else "Teams"
                            break
                    if self._list is None:
                        self.status = "open the meeting chat in Teams" if teams_open else "Teams is not running"
                        if self._missing_since is None:
                            self._missing_since = time.time()
                        elif time.time() - self._missing_since > 12:
                            self._roots.clear()       # connect to Teams afresh, as a restart of SurplyLive would
                            self._missing_since = None
                        continue
                    self._missing_since = None
                if time.time() - self._last_check > 5 and self._found_in in [tuple(s) for s in sources]:
                    # Teams may rebuild its chat (e.g. after rejoining) without the old list
                    # disappearing: look again, and switch to the new list if there is one.
                    self._last_check = time.time()
                    kind, pid = self._found_in
                    fresh = self._find_list(self._roots[pid], browser=(kind == "edge"))
                    if fresh is None:
                        self._list = None
                        continue
                    if fresh != self._list:
                        self._list, self._primed = fresh, False     # its chat so far is history
                messages = self.snapshot(self._list)
                if messages is None:
                    self._list = None
                    continue
                self.status = "reading the chat"
                for number, name, text, history in self.new_messages(messages):
                    self.on_message(teams_name(name), text, "teams:" + name, history=history,
                                    key=f"teams:{number}")
            except Exception as exc:  # noqa: BLE001 - keep reading, report the problem
                self.status = f"problem: {exc}"
                self._list = None
            time.sleep(self.interval)


# ---------------------------------------------------------------------------
# Both together
# ---------------------------------------------------------------------------
class ChatReaders:
    """Runs the Zoom and Teams readers side by side; whichever app is in use is read."""

    def __init__(self, on_message, zoom=True, teams=True):
        self.readers = []
        if zoom:
            self.readers.append(("Zoom", ZoomChatReader(on_message)))
        if teams:
            self.readers.append(("Teams", TeamsChatReader(on_message)))

    def start(self):
        if sys.platform == "darwin" and self.readers:
            try:   # ask macOS once, so the app appears in the Accessibility list by itself
                from HIServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
                AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})
            except Exception:  # noqa: BLE001
                pass
        for _name, reader in self.readers:
            reader.start()

    def stop(self):
        for _name, reader in self.readers:
            reader.stop()

    @property
    def people(self):
        """(number of people in the meeting, where it was read) or (None, None)."""
        for name, reader in self.readers:
            n = getattr(reader, "people", None)
            if n is not None:
                return n, getattr(reader, "where", name)
        return None, None

    def grab_names(self):
        for _name, reader in self.readers:
            if hasattr(reader, "grab_names"):
                reader.grab_names()

    @property
    def names_note(self) -> str:
        return " · ".join(n for n in (getattr(r, "names_note", "") for _x, r in self.readers) if n)

    @property
    def names(self) -> set:
        """Names of the people in the call, as far as seen in the participants panels."""
        found = set()
        for _name, reader in self.readers:
            found |= set(getattr(reader, "names", ()) or ())
        return found

    @property
    def status(self) -> str:
        states = [(name, reader.status) for name, reader in self.readers]
        reading = [getattr(reader, "where", name) for name, reader in self.readers
                   if reader.status == "reading the chat"]
        if reading:
            return "reading the " + " and ".join(reading) + " chat"
        for _name, s in states:                       # a real problem first
            if s.startswith(("allow", "helper", "problem")):
                return s
        # Teams first (and alone, while it runs); Zoom's message only when Teams is not running
        states.sort(key=lambda st: st[0] != "Teams")
        running = [(name, s) for name, s in states if "not running" not in s]
        if running:
            name, s = running[0]
            return s if s != "starting" else f"{name}: starting"
        if not states:
            return "off"
        return " and ".join(name for name, _s in states) + " not running"

    def details(self) -> list:
        """One line per app, for the System panel."""
        out = []
        for name, reader in self.readers:
            line = reader.status
            diag = getattr(reader, "diag", "")
            if diag and line != "reading the chat":
                line += f" ({diag})"
            out.append({"app": name, "status": line, "ok": reader.status == "reading the chat"})
        return out
