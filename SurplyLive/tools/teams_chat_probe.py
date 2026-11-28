"""Microsoft Teams chat probe (Mac only).

Writes down how the Teams window is built (the Teams app, or Teams in Microsoft Edge
at teams.cloud.microsoft), so the chat reader can be checked or adjusted.
Nothing is sent anywhere: the result is a text file in the SurplyLive folder,
teams_chat_probe.txt, which you can read first.

Use it in a TEST meeting: open the meeting chat, send the messages
   yes
   nee
   hello surplylive
(from a second device too, if you can), then run run_teams_probe.command.
"""
import sys
import time
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "teams_chat_probe.txt"
ATTRS = ("AXRole", "AXSubrole", "AXRoleDescription", "AXTitle", "AXValue", "AXDescription",
         "AXIdentifier", "AXDOMIdentifier", "AXDOMClassList", "AXHelp", "AXURL")
TEAMS_HOSTS = ("teams.cloud.microsoft", "teams.microsoft.com", "teams.live.com")
MARKERS = ("surplylive", "nee", "yes")
MAX_NODES, MAX_DEPTH = 30000, 90


def main() -> int:
    if sys.platform != "darwin":
        print("This probe only works on a Mac.")
        return 1
    try:
        from AppKit import NSWorkspace
        from HIServices import (AXIsProcessTrustedWithOptions, AXUIElementCopyAttributeValue,
                                AXUIElementCreateApplication, AXUIElementSetAttributeValue,
                                kAXTrustedCheckOptionPrompt)
    except ImportError as exc:
        print("A helper is missing. Close this window, double-click setup_mac.command, then try again.")
        print(f"(Details for your developer: {exc})")
        return 1

    if not AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True}):
        print("\nmacOS needs your OK first:")
        print("  System Settings > Privacy & Security > Accessibility > switch on Terminal.")
        print("Then close this window and run the probe again.")
        return 1

    apps = [a for a in NSWorkspace.sharedWorkspace().runningApplications()
            if str(a.bundleIdentifier() or "").lower().startswith(("com.microsoft.teams", "com.microsoft.edgemac"))]
    if not apps:
        print("Neither Microsoft Teams nor Edge is running. Start a test meeting, open the chat, "
              "then run this again.")
        return 1

    def get(el, name):
        err, value = AXUIElementCopyAttributeValue(el, name, None)
        return value if err == 0 else None

    # Teams only builds its readable layer when a helper asks for it: ask, then give it a moment.
    roots = []
    for app in apps:
        root = AXUIElementCreateApplication(app.processIdentifier())
        for flag in ("AXManualAccessibility", "AXEnhancedUserInterface"):
            AXUIElementSetAttributeValue(root, flag, True)
        roots.append((app, root))
    print("Waking up Teams' readable layer...")
    time.sleep(3)

    def page_url(window):
        stack, seen = [(window, 0)], 0
        while stack and seen < 400:
            el, depth = stack.pop(0)
            seen += 1
            if get(el, "AXRole") == "AXWebArea":
                return str(get(el, "AXURL") or "")
            if depth < 14:
                stack.extend((c, depth + 1) for c in get(el, "AXChildren") or [])
        return ""

    lines, hits, count = [], [], 0
    started = time.time()

    def describe(el):
        parts = []
        for name in ATTRS:
            value = get(el, name)
            if value is None or value == "" or (hasattr(value, "__len__") and len(value) == 0):
                continue
            if name == "AXDOMClassList":
                value = " ".join(str(v) for v in value)
            text = str(value).replace("\n", "\\n")
            if len(text) > 160:
                text = text[:160] + "..."
            parts.append(f"{name[2:]}={text!r}")
        return " ".join(parts)

    def walk(el, depth, path):
        nonlocal count
        if count >= MAX_NODES or depth > MAX_DEPTH:
            return
        count += 1
        if count % 2000 == 0:
            print(f"  {count} items read ({int(time.time() - started)} s)...")
        info = describe(el)
        lines.append("  " * depth + info)
        low = info.lower()
        if any(m in low for m in MARKERS):
            hits.append(path + [info])
        for child in get(el, "AXChildren") or []:
            walk(child, depth + 1, path + [info])

    for app, root in roots:
        lines.append(f"### {app.localizedName()} ({app.bundleIdentifier()}) pid={app.processIdentifier()}")
        is_edge = "edgemac" in str(app.bundleIdentifier() or "").lower()
        for window in get(root, "AXWindows") or []:
            title = str(get(window, "AXTitle") or "")
            url = page_url(window) if is_edge else ""
            if is_edge and "teams" not in title.lower() and not any(h in url.lower() for h in TEAMS_HOSTS):
                host = url.split("/")[2] if url.count("/") >= 2 else "?"
                lines.append(f"## (Edge window without Teams, skipped: title starts {title[:30]!r}, site {host!r})")
                continue
            lines.append(f"## WINDOW title={title!r} url={url[:120]!r}")
            walk(window, 1, [f"WINDOW {get(window, 'AXTitle')!r}"])

    hit_lines = []
    for chain in hits[:60]:
        hit_lines.append("----")
        hit_lines += ["  " * i + step for i, step in enumerate(chain[-14:])]
    OUT.write_text(
        f"Teams chat probe, {time.strftime('%Y-%m-%d %H:%M')}, {count} items\n\n"
        f"=== WHERE THE TEST WORDS ARE ({len(hits)} found, last 14 steps of each) ===\n"
        + "\n".join(hit_lines) + "\n\n=== THE WHOLE WINDOW ===\n" + "\n".join(lines),
        encoding="utf-8")
    print(f"\nDone: {count} items, {len(hits)} places with the test words.")
    print(f"Written to:\n  {OUT}")
    if not hits:
        print("\nThe test words were not found. Is the meeting chat open and visible, with")
        print("'yes', 'nee' and 'hello surplylive' sent? Then run the probe again.")
    print("Open it in TextEdit if you like, then send it to your developer.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
