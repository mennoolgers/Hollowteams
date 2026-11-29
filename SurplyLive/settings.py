"""Loads config.yaml (your settings) and remembers small things like the last camera."""
import json
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
CONFIG_FILE = HERE / "config.yaml"
STATE_FILE = HERE / ".state.json"   # remembered choices; safe to delete

DEFAULTS = {
    "output": {"width": 1280, "height": 720, "fps": 30},
    "camera": {"width": 1920, "height": 1080, "fps": 30},
    "colours": {"primary": "#0A3A66", "deep": "#061E36", "accent": "#6FA8DC", "text": "#FFFFFF"},
    "server": {"port": 8765},
    "effects": {},
    "chat": {"zoom": True, "teams": True},
    "recording": {"folder": "recordings", "sound": True, "microphone": ""},
}


def _merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merge(out[key], value)
        else:
            out[key] = value
    return out


EXAMPLE_FILE = HERE / "config.example.yaml"


def _block(lines, start, indent):
    """The lines of one settings block: from its key line up to the next key at the same level."""
    end = start + 1
    while end < len(lines):
        line = lines[end]
        if line.strip() and (len(line) - len(line.lstrip(" "))) <= indent:
            break
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1                       # leave trailing blank lines out
    return lines[start:end]


# Files from older versions that are no longer used. Updates copy new files over the old
# folder, so these would stay behind; they are removed when SurplyLive starts.
RETIRED_FILES = ["effects/glow.py", "effects/keyword.py", "effects/confetti.py",
                 "stream-deck-icons/glow.png", "stream-deck-icons/keyword.png", "stream-deck-icons/confetti.png",
                 "assets/europe_map.json", "assets/places_europe.json",
                 "tools/make_europe_map.py", "tools/extract_towns.js"]


def remove_retired_files() -> list:
    removed = []
    for name in RETIRED_FILES:
        path = HERE / name
        try:
            if path.is_file():
                path.unlink()
                removed.append(name)
        except OSError:
            pass
    if removed:
        print("Removed old files:", ", ".join(removed), flush=True)
    return removed


def add_missing_settings() -> list:
    """New versions bring new settings blocks (in config.example.yaml). Add the blocks that are
    missing from your config.yaml, without touching anything you changed. Returns what was added."""
    try:
        user_text = CONFIG_FILE.read_text(encoding="utf-8")
        example_text = EXAMPLE_FILE.read_text(encoding="utf-8")
        user, example = yaml.safe_load(user_text) or {}, yaml.safe_load(example_text) or {}
    except (OSError, yaml.YAMLError):
        return []                        # no example, or a typing mistake: leave it to load_config
    lines, ex = user_text.splitlines(), example_text.splitlines()
    added = []
    # 1. Missing effects (blocks indented under "effects:")
    if isinstance(example.get("effects"), dict) and isinstance(user.get("effects"), dict):
        missing = [k for k in example["effects"] if k not in user["effects"]]
        if missing:
            top = next((i for i, l in enumerate(lines) if l.startswith("effects:")), None)
            if top is not None:
                at = next((i for i in range(top + 1, len(lines)) if lines[i][:1].isalpha()), len(lines))
                while at > top + 1 and (not lines[at - 1].strip() or lines[at - 1].startswith("#")):
                    at -= 1              # before the comment that introduces the next section
                insert = []
                for key in missing:
                    i = next((n for n, l in enumerate(ex) if l.startswith(f"  {key}:")), None)
                    if i is not None:
                        insert += [""] + _block(ex, i, 2)
                        added.append(f"effects: {key}")
                lines[at:at] = insert
    # 1b. Missing settings inside effects you already have (e.g. "style:" in preshow)
    if isinstance(example.get("effects"), dict) and isinstance(user.get("effects"), dict):
        for name, ex_block in example["effects"].items():
            mine = user["effects"].get(name)
            if not isinstance(ex_block, dict) or not isinstance(mine, dict):
                continue
            new_keys = [k for k in ex_block if k not in mine]
            e_start = next((n for n, l in enumerate(ex) if l.startswith(f"  {name}:")), None)
            if not new_keys or e_start is None:
                continue
            e_block = _block(ex, e_start, 2)
            ex_keys = list(ex_block)
            have = set(mine)
            for key in new_keys:                 # each one next to the setting before it (e.g. blur under style)
                u_start = next((n for n, l in enumerate(lines) if l.startswith(f"  {name}:")), None)
                i = next((n for n, l in enumerate(e_block) if l.startswith(f"    {key}:")), None)
                if u_start is None or i is None:
                    continue
                u_len = len(_block(lines, u_start, 2))
                at = u_start + u_len
                prev = next((k for k in reversed(ex_keys[:ex_keys.index(key)]) if k in have), None)
                if prev is not None:
                    p = next((n for n in range(u_start + 1, u_start + u_len) if lines[n].startswith(f"    {prev}:")), None)
                    if p is not None:
                        at = p + len(_block(lines, p, 4))
                lines[at:at] = _block(e_block, i, 4)
                have.add(key)
                added.append(f"{name}: {key}")
    # 2. Missing top-level sections (e.g. "chat:")
    for key in example:
        if key not in user:
            i = next((n for n, l in enumerate(ex) if l.startswith(f"{key}:")), None)
            if i is not None:
                lines += [""] + _block(ex, i, 0)
                added.append(key)
    if not added:
        return []
    merged = "\n".join(lines) + "\n"
    try:
        check = yaml.safe_load(merged) or {}
        assert all(k in check for k in user) and all(k in check.get("effects", {}) for k in user.get("effects", {}))
    except Exception:  # noqa: BLE001 - never risk breaking your settings
        return []
    (HERE / "config.yaml.bak").write_text(user_text, encoding="utf-8")
    CONFIG_FILE.write_text(merged, encoding="utf-8")
    print("Added new settings to config.yaml: " + ", ".join(added) + " (backup: config.yaml.bak)", flush=True)
    return added


def load_config() -> dict:
    remove_retired_files()
    try:                                   # settings of removed effects (needs ruamel.yaml)
        from settings_page import remove_retired_blocks
        remove_retired_blocks()
    except Exception:  # noqa: BLE001 - never stop the app over tidying up
        pass
    add_missing_settings()
    try:
        with open(CONFIG_FILE, encoding="utf-8") as fh:
            user = yaml.safe_load(fh) or {}
    except FileNotFoundError:
        user = {}
    except yaml.YAMLError as exc:
        raise SystemExit(f"There is a typing mistake in config.yaml:\n{exc}")
    return _merge(DEFAULTS, user)


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state: dict) -> None:
    try:
        STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except OSError:
        pass


def hex_to_rgb(value: str) -> tuple:
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))
