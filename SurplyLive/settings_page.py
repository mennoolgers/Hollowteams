"""The Settings page in the SurplyLive window: reads config.yaml into a form and writes it back.

config.yaml stays the one place where settings live; the page keeps its comments and layout
(the comments become the help texts on the page). Uses ruamel.yaml, which keeps comments.
"""
import copy
import re
import shutil

from settings import CONFIG_FILE

SECTIONS = {   # top-level blocks: title, description, needs a restart
    "output": ("Video output", "What SurplyLive sends to Zoom, Teams and Meet.", True),
    "camera": ("Camera", "What SurplyLive asks your webcam for. Higher than the output gives a crisper picture.", True),
    "colours": ("Colours", "Your colours, used by all effects. Marine Blue is the main one.", False),
    "server": ("Stream Deck address", "The local web address your Stream Deck calls. Only this Mac can reach it.", True),
    "recording": ("Recording", "The Record button: saves what SurplyLive sends to the meeting, with your voice.", False),
    "chat": ("Chat reading", "Which meeting chats SurplyLive reads (needs Accessibility permission).", True),
}
EFFECT_TITLES = {
    "countdown": "Countdown", "logo": "Logo", "brb": "Back in a moment", "slides": "Slides", "poll": "Yes / No poll",
    "quiz": "Quiz", "rating": "Rating", "words": "Word cloud", "people": "People in the call",
    "map": "Live map", "preshow": "Pre-show", "highlight": "Chat question", "wheel": "Spin the wheel", "guess": "Guess the number", "choice": "Poll with answer options",
    "sprint": "Road to success (sprints)",
}
CHOICES = {
    "corner": ["top-left", "top-right", "bottom-left", "bottom-right"],
    "style": ["ring", "aurora", "editorial"],
    "area": ["europe", "world", "netherlands"],
    "orientation": ["auto", "landscape", "portrait", "full"],
    "animation": ["slide", "fade"],
    "correct": ["A", "B", "C", "D", "E", "F"],
}
# Choices that depend on where the setting is (two effects can use the same word, e.g. "style")
PATH_CHOICES = {("effects", "poll", "style"): ["tug", "gauge", "jars", "score", "swipe"],
                ("effects", "guess", "winner"): ["closest", "no_over"],
                ("chat", "auto_names"): ["when_people_join", "every 5 min", "every 10 min", "off"]}
LABELS = {"fps": "Frames per second", "blur": "Camera blur", "brb": "Back in a moment", "yes_words": "Words that count as yes",
          "no_words": "Words that count as no", "lookback_seconds": "Answers before showing count (seconds)",
          "end_seconds": "End text stays (seconds)", "play_music": "Play music", "pin_colour": "Pin colour",
          "top_colour": "Colour of the top word", "min": "Lowest number", "max": "Highest number",
          "camera_shift": "Move you aside", "blur_camera": "Blur the camera", "tint_camera": "Tint the camera",
          "tilt": "3D tilt", "prompt_netherlands": "Prompt on the Netherlands map", "right_label": "Label for right answers",
          "correct": "Right answer", "zoom": "Read the Zoom chat", "teams": "Read the Teams chat", "auto_names": "Get names from Teams by itself",
          "primary": "Main colour", "deep": "Dark colour", "accent": "Highlight colour", "text": "Text colour",
          "time_slot": "Time slot", "end_text": "End text", "low_label": "Word at the low end",
          "high_label": "Word at the high end", "yes_label": "Yes label", "no_label": "No label",
          "yes_colour": "Yes colour", "no_colour": "No colour", "adjust": "Adjust the count", "sound": "Record sound", "microphone": "Microphone",
          "margin": "Distance from the edge", "wheel": "Spin the wheel", "winner_text": "Text above the winner",
          "from_call": "Everyone in the call", "from_chat": "Everyone who writes in the chat", "names": "Extra names",
          "leave_out": "Never pick", "remove_winners": "Winners leave the wheel", "spin_seconds": "Spin time (seconds)",
          "max_names": "Most names on the wheel", "show_guesses": "Show guesses as they come in",
          "runners_up": "Runners-up", "tape_colour": "Tape colour", "tape_opacity": "Tape opacity (%)",
          "plate_colour": "Plate colour", "plate_opacity": "Plate opacity (%)", "size": "Size (%)",
          "guesses_word": "Word for guesses", "answer_word": "Word over the answer", "closest_word": "Word over the winner",
          "off_by": "Off by ({n} = the difference)", "spot_on": "Spot on", "closed_text": "Guesses closed",
          "nobody_text": "Nobody guessed", "over_text": "Everyone went over",
          "big_reveal": "Big reveal of the closest", "suspense_text": "Text while waiting for the closest",
          "team_name": "Name on the team's avatar", "fullscreen": "Full screen", "ahead_colour": "Team colour when ahead",
          "behind_colour": "Team colour when behind"}
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
RETIRED_BLOCKS = ("keyword", "confetti", "glow")      # effects that were removed from SurplyLive
# Words that YAML could read as on/off or a number when written without quotes
TRICKY = re.compile(r"^(yes|no|on|off|true|false|y|n|null|~|[-+]?[\d.]+(e[-+]?\d+)?)$", re.I)


def _quoted(text):
    from ruamel.yaml.scalarstring import DoubleQuotedScalarString
    return DoubleQuotedScalarString(text)


class SettingsError(Exception):
    pass


def _yaml():
    try:
        from ruamel.yaml import YAML
    except ImportError as exc:
        raise SettingsError("A helper is missing for the Settings page: run update_mac.command "
                            "(or setup_mac.command) once.") from exc
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=2, sequence=4, offset=2)      # lists look like the original file
    return y


def _load():
    y = _yaml()
    try:
        with open(CONFIG_FILE, encoding="utf-8") as fh:
            return y, y.load(fh)
    except FileNotFoundError as exc:
        raise SettingsError("config.yaml was not found in the SurplyLive folder.") from exc
    except Exception as exc:  # noqa: BLE001
        raise SettingsError(f"config.yaml has a typing mistake: {exc}") from exc


def _comment(node, key):
    """The comment written after a setting on the same line, without the #."""
    items = getattr(getattr(node, "ca", None), "items", {}) or {}
    for part in items.get(key) or []:
        for tok in (part if isinstance(part, list) else [part]):
            value = getattr(tok, "value", None)
            if value and value.startswith("#"):
                return value.splitlines()[0].lstrip("#").strip()
    return ""


def _is_bool(value):
    return isinstance(value, bool) or type(value).__name__ == "ScalarBoolean"


def _label(key):
    return LABELS.get(key) or key.replace("_", " ").capitalize()


def _field(node, key, path):
    value = node[key]
    help_text = _comment(node, key)
    base = {"path": path, "key": key, "label": _label(key), "help": help_text}
    if _is_bool(value):
        return {**base, "type": "bool", "value": bool(value)}
    if isinstance(value, int):
        return {**base, "type": "int", "value": value}
    if isinstance(value, float):
        return {**base, "type": "float", "value": value}
    if isinstance(value, dict):
        return {**base, "type": "group", "fields": [_field(value, k, path + [k]) for k in value]}
    if isinstance(value, list):
        if value and all(isinstance(v, dict) for v in value):
            items = [[_field(v, k, []) for k in v] for v in value]
            template = [{**f, "value": _empty(f)} for f in items[0]]
            return {**base, "type": "items", "items": items, "template": template}
        return {**base, "type": "lines", "value": [str(v) for v in value]}
    text = "" if value is None else str(value)
    if tuple(path) in PATH_CHOICES or key in CHOICES:
        options = list(PATH_CHOICES.get(tuple(path)) or CHOICES[key])
        if text and text not in options:
            options.append(text)
        return {**base, "type": "choice", "value": text, "options": options}
    if HEX.match(text):
        return {**base, "type": "colour", "value": text}
    return {**base, "type": "text", "value": text}


def _empty(field):
    return {"bool": False, "int": 0, "float": 0.0, "lines": [], "choice": (field.get("options") or [""])[0]}.get(
        field["type"], "")


def _exists(name):
    from settings import HERE
    return name not in RETIRED_BLOCKS and (HERE / "effects" / f"{name}.py").is_file()


def remove_retired_blocks() -> list:
    """Take the settings of removed effects (Key word, Confetti, Warm glow) out of config.yaml,
    keeping everything else as it is. A copy of the old file goes to config.yaml.bak."""
    try:
        y, doc = _load()
    except SettingsError:
        return []
    effects = doc.get("effects") if isinstance(doc, dict) else None
    gone = [name for name in RETIRED_BLOCKS if isinstance(effects, dict) and name in effects]
    if not gone:
        return []
    keys = list(effects.keys())
    for name in gone:
        i = keys.index(name)
        # the blank line / comment after a block belongs to its last setting: keep it with the block before
        block = effects[name]
        tail = None
        if isinstance(block, dict) and block:
            tail = block.ca.items.get(list(block.keys())[-1])
        del effects[name]
        keys.remove(name)
        if tail and i > 0:
            prev = effects[keys[i - 1]]
            if isinstance(prev, dict) and prev:
                last = list(prev.keys())[-1]
                if last not in prev.ca.items:
                    prev.ca.items[last] = tail
    shutil.copyfile(CONFIG_FILE, CONFIG_FILE.with_name("config.yaml.bak"))
    tmp = CONFIG_FILE.with_name("config.yaml.saving")
    with open(tmp, "w", encoding="utf-8") as fh:
        y.dump(doc, fh)
    tmp.replace(CONFIG_FILE)
    print("Removed old settings from config.yaml:", ", ".join(gone), "(backup: config.yaml.bak)", flush=True)
    return gone


def _example_order():
    """The order of each effect's settings in the standard settings file (config.example.yaml)."""
    from settings import EXAMPLE_FILE
    try:
        import yaml
        example = yaml.safe_load(EXAMPLE_FILE.read_text(encoding="utf-8")) or {}
    except Exception:  # noqa: BLE001
        return {}
    return {name: list(block) for name, block in (example.get("effects") or {}).items() if isinstance(block, dict)}


def describe() -> dict:
    """Everything the Settings page shows, section by section."""
    try:                                     # settings that a new version brought, not yet in the file
        from settings import add_missing_settings
        add_missing_settings()
    except Exception:  # noqa: BLE001
        pass
    order = _example_order()
    _y, doc = _load()
    sections = []
    for key, value in doc.items():
        if key == "effects":
            for name, block in (value or {}).items():
                if not isinstance(block, dict) or not _exists(name):
                    continue                    # an effect that is no longer in SurplyLive
                wanted = order.get(name, [])
                keys = sorted(block, key=lambda k: (wanted.index(k) if k in wanted else len(wanted)))
                sections.append({"id": f"effects.{name}", "title": EFFECT_TITLES.get(name, _label(name)),
                                 "help": _comment(value, name), "restart": False, "group": "Effects",
                                 "fields": [_field(block, k, ["effects", name, k]) for k in keys]})
        elif isinstance(value, dict):
            title, help_text, restart = SECTIONS.get(key, (_label(key), "", True))
            sections.append({"id": key, "title": title, "help": help_text, "restart": restart, "group": "General",
                             "fields": [_field(value, k, [key, k]) for k in value]})
    return {"sections": sections, "file": str(CONFIG_FILE)}


# ---- saving -------------------------------------------------------------------------------
def _convert(old, new, where):
    """The new value, in the same kind as the old one (text, number, on/off, list)."""
    from ruamel.yaml.comments import CommentedMap, CommentedSeq
    label = " › ".join(where)
    if _is_bool(old):
        return new is True or str(new).lower() in ("true", "1", "on", "yes")
    if isinstance(old, int):
        try:
            return int(round(float(new)))
        except (TypeError, ValueError) as exc:
            raise SettingsError(f"{label}: please type a whole number.") from exc
    if isinstance(old, float):
        try:
            return float(new)
        except (TypeError, ValueError) as exc:
            raise SettingsError(f"{label}: please type a number (like 0.5).") from exc
    if isinstance(old, list):
        if old and all(isinstance(v, dict) for v in old):
            out = CommentedSeq()
            for i, item in enumerate(new or []):
                proto = old[min(i, len(old) - 1)]
                entry = CommentedMap()
                for k in proto:
                    entry[k] = _convert(proto[k], item.get(k, proto[k]), where + [f"{i + 1}", k])
                out.append(entry)
            if out and old:                      # keep the comment / blank line after the last item
                last_old, last_new = old[-1], out[-1]
                for k in last_old:
                    if k in last_new and k in getattr(last_old.ca, "items", {}):
                        last_new.ca.items[k] = last_old.ca.items[k]
            return out
        out = CommentedSeq(_quoted(str(v)) for v in (new or []) if str(v).strip() != "")
        if getattr(getattr(old, "fa", None), "flow_style", lambda: False)():
            out.fa.set_flow_style()
        return out
    text = "" if new is None else str(new)
    if HEX.match(str(old or "")) and text and not HEX.match(text):
        raise SettingsError(f"{label}: a colour looks like #0A3A66.")
    if type(old).__name__ in ("DoubleQuotedScalarString", "SingleQuotedScalarString"):
        return type(old)(text)
    if text == "" or TRICKY.match(text) or text != text.strip() or any(c in text for c in ":#{}[],&*!|>'\"%@`"):
        return _quoted(text)
    return text


def save(changes: list) -> dict:
    """changes: [{"path": [...], "value": ...}]. Writes config.yaml (backup in config.yaml.bak).
    Returns which top-level parts changed, so the app knows what to reload."""
    y, doc = _load()
    changed = set()
    for change in changes or []:
        path = [str(p) for p in change.get("path") or []]
        if not path:
            continue
        node = doc
        for p in path[:-1]:
            if not isinstance(node, dict) or p not in node:
                raise SettingsError(f"Unknown setting: {' › '.join(path)}")
            node = node[p]
        last = path[-1]
        if not isinstance(node, dict) or last not in node:
            raise SettingsError(f"Unknown setting: {' › '.join(path)}")
        old = node[last]
        new = _convert(copy.deepcopy(old), change.get("value"), path)
        if new != old:
            node[last] = new
            changed.add(path[0] if path[0] != "effects" else f"effects.{path[1]}")
    if changed:
        shutil.copyfile(CONFIG_FILE, CONFIG_FILE.with_name("config.yaml.bak"))
        tmp = CONFIG_FILE.with_name("config.yaml.saving")
        with open(tmp, "w", encoding="utf-8") as fh:
            y.dump(doc, fh)
        tmp.replace(CONFIG_FILE)
    return {"changed": sorted(changed)}
