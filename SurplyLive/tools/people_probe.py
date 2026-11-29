"""People count probe (Mac only).

Writes down where Zoom and Teams (app, or Teams in Microsoft Edge) show how many people are
in the meeting, so SurplyLive's people count can be checked or adjusted. Nothing is sent
anywhere: the result is a text file in the SurplyLive folder, people_probe.txt.

Use it during a meeting (Zoom or Teams), with at least one other person joined, and with the
Participants panel (Zoom) or People panel (Teams) open: then it also lists the names that Spin
the wheel would put on the wheel.
"""
import re
import sys
import time
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "people_probe.txt"
ATTRS = ("AXRole", "AXRoleDescription", "AXTitle", "AXValue", "AXDescription", "AXHelp",
         "AXIdentifier", "AXDOMIdentifier")
WORDS = re.compile(r"particip|people|attendee|meeting|roster|deelnem|personen|mensen", re.I)
BUNDLES = ("us.zoom.xos", "com.microsoft.teams", "com.microsoft.edgemac")


def main() -> int:
    if sys.platform != "darwin":
        print("This probe only works on a Mac.")
        return 1
    try:
        from AppKit import NSWorkspace
        from HIServices import (AXIsProcessTrustedWithOptions, AXUIElementCopyAttributeValue,
                                AXUIElementCreateApplication, AXUIElementPerformAction,
                                AXUIElementSetAttributeValue, kAXTrustedCheckOptionPrompt)
    except ImportError as exc:
        print("A helper is missing. Close this window, double-click setup_mac.command, then try again.")
        print(f"(Details for your developer: {exc})")
        return 1
    if not AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True}):
        print("\nmacOS needs your OK first:")
        print("  System Settings > Privacy & Security > Accessibility > switch on Terminal.")
        print("Then close this window and run the probe again.")
        return 1

    def get(el, name):
        err, value = AXUIElementCopyAttributeValue(el, name, None)
        return value if err == 0 else None

    def describe(el):
        parts = []
        for a in ATTRS:
            v = get(el, a)
            if v not in (None, ""):
                v = str(v)
                parts.append(f"{a[2:]}={v[:160]!r}")
        return " ".join(parts)

    apps = [a for a in NSWorkspace.sharedWorkspace().runningApplications()
            if str(a.bundleIdentifier() or "").startswith(BUNDLES)]
    if not apps:
        print("Zoom, Teams and Edge are not running. Join a meeting first, then run this again.")
        return 1
    lines = [f"People probe, {time.strftime('%Y-%m-%d %H:%M')}"]
    for app in apps:
        root = AXUIElementCreateApplication(app.processIdentifier())
        for flag in ("AXManualAccessibility", "AXEnhancedUserInterface"):
            try:
                AXUIElementSetAttributeValue(root, flag, True)
            except Exception:  # noqa: BLE001
                pass
    time.sleep(2)
    for app in apps:
        bundle = str(app.bundleIdentifier())
        lines.append(f"\n=== {bundle} ===")
        root = AXUIElementCreateApplication(app.processIdentifier())
        stack, seen, hits = [(w, 0) for w in get(root, "AXWindows") or []], 0, 0
        while stack and seen < 40000 and hits < 150:
            el, depth = stack.pop()
            seen += 1
            text = " ".join(str(get(el, a) or "") for a in ("AXTitle", "AXDescription", "AXValue", "AXHelp",
                                                             "AXIdentifier", "AXDOMIdentifier"))
            ident = str(get(el, "AXDOMIdentifier") or "")
            if ident.startswith(("message-body", "control-message", "content-control")):
                continue                           # chat messages: not needed here
            if WORDS.search(text):
                hits += 1
                lines.append(f"[depth {depth}] {describe(el)}")
                sub = [(c, 1) for c in get(el, "AXChildren") or []]
                while sub:                         # what is inside (badges with the number)
                    c, d = sub.pop(0)
                    lines.append("    " * d + "- " + describe(c))
                    if d < 4:
                        sub.extend((g, d + 1) for g in get(c, "AXChildren") or [])
            if depth < 90:
                stack.extend((c, depth + 1) for c in get(el, "AXChildren") or [])
        lines.append(f"(looked at {seen} items)")
        # The People / Participants panel and the video tiles, in more detail
        panel, tiles = [], []
        stack, seen = [(w, 0) for w in get(root, "AXWindows") or []], 0
        while stack and seen < 60000:
            el, depth = stack.pop()
            seen += 1
            ident = str(get(el, "AXDOMIdentifier") or "")
            role = str(get(el, "AXRole") or "")
            label = " ".join(str(get(el, a) or "") for a in ("AXTitle", "AXDescription"))
            if ident.startswith(("message-body", "control-message", "content-control")):
                continue
            if role not in ("AXButton", "AXPopUpButton") and (
                    ("roster" in ident.lower() and ident != "roster-button") or
                    re.search(r"^(in this meeting|participants|deelnemers|attendees|in deze vergadering)", label.strip(), re.I)):
                panel.append((el, depth))
                continue
            if re.search(r"video|tile|stage|participant|avatar", ident, re.I) and role not in ("AXButton", "AXPopUpButton"):
                if len(tiles) < 80:
                    tiles.append(f"[depth {depth}] {describe(el)}")
            if depth < 90:
                stack.extend((c, depth + 1) for c in get(el, "AXChildren") or [])
        lines.append(f"\n--- People / Participants panel ({len(panel)} found) ---")
        count = 0
        for el, depth in panel[:6]:
            lines.append(f"[depth {depth}] {describe(el)}")
            sub = [(c, 1) for c in get(el, "AXChildren") or []]
            while sub and count < 500:
                c, d = sub.pop(0)
                count += 1
                lines.append("    " * d + "- " + describe(c))
                if d < 9:
                    sub.extend((g, d + 1) for g in get(c, "AXChildren") or [])
        lines.append(f"\n--- Video tiles ({len(tiles)}) ---")
        lines.extend(tiles)
        try:                                       # what Spin the wheel would read from the open panel
            sys.path.insert(0, str(OUT.parent))
            from chat_reader import read_roster
            names = sorted(read_roster(get, get(root, "AXWindows") or [], limit=40000))
            lines.append(f"\nNames for Spin the wheel ({len(names)}): " + (", ".join(names) or
                         "none found. Is the Participants (Zoom) or People (Teams) panel open?"))
        except Exception as exc:  # noqa: BLE001
            lines.append(f"Names for Spin the wheel: could not check ({exc})")
    # Teams shows People OR Chat in its side panel. Open People for a moment, note everything that
    # appears, and go back to Chat.
    def walk(root, limit=60000):
        out, stack, seen = [], [(w, 0) for w in get(root, "AXWindows") or []], 0
        while stack and seen < limit:
            el, depth = stack.pop()
            seen += 1
            out.append((depth, describe(el), el))
            if depth < 90:
                stack.extend((c, depth + 1) for c in get(el, "AXChildren") or [])
        return out

    def find(root, ident):
        for _d, _t, el in walk(root, 20000):
            if str(get(el, "AXDOMIdentifier") or "") == ident:
                return el
        return None

    for app in apps:
        if str(app.bundleIdentifier()) not in ("com.microsoft.teams2", "com.microsoft.teams"):
            continue
        root = AXUIElementCreateApplication(app.processIdentifier())
        people, chat = find(root, "roster-button"), find(root, "chat-button")
        lines.append(f"\n=== Teams with the People panel opened by the probe ===")
        if people is None:
            lines.append("No People button found (is a meeting open?).")
            continue
        before = {t for _d, t, _e in walk(root)}
        AXUIElementPerformAction(people, "AXPress")
        time.sleep(3.5)
        after = walk(root)
        new = [(d, t) for d, t, _e in after if t not in before]
        lines.append(f"{len(new)} new items appeared:")
        lines.extend("    " * min(d, 30) + t for d, t in new[:900])
        try:
            sys.path.insert(0, str(OUT.parent))
            from chat_reader import read_roster
            names = sorted(read_roster(get, get(root, "AXWindows") or [], limit=60000))
            lines.append(f"\nNames for Spin the wheel with People open ({len(names)}): " + (", ".join(names) or "none found"))
        except Exception as exc:  # noqa: BLE001
            lines.append(f"Names: could not check ({exc})")
        if chat is not None:
            AXUIElementPerformAction(chat, "AXPress")      # back to the chat
        print("Teams: People was opened for a moment and Chat is back.")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"Done. Saved {OUT.name} in the SurplyLive folder. You can open it to see what is in it,")
    print("then send it to your developer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
