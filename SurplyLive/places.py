"""Finds a European city or country in a chat message ("Calling from Utrecht!", "Lyon, France",
"hier vanuit Den Haag", "Belgium"). Used by the map effect.

The list of places is assets/places_europe.json (made by tools/make_places.py).
"""
import json
import re
import unicodedata

from fx import HERE

PLACES_FILE = HERE / "assets" / "places.json"
MAX_WORDS = 4          # longest place name we look for, in words ("Frankfurt am Main")

# Ordinary words that are also the name of a town somewhere. They only count as a place
# when typed with a capital letter (Nice, Split, Best), or when they are the whole message.
COMMON = set("""
a an and are as at be been best born bath but by can cork day de den des die do does don done
for from going good great had has have he hello her here hi his hoi how i in is it its just
like live living me met mijn my new nice of oh ok on one or our out over own reading said see
so split still sun that the their them then there they this to too two up us very was way we
well were what when where who why will with work working yes you your zo
ben bij dag dat de der die dit een en goed haar hallo heb het hier hij hoe hou ik in is ja
jij kan laat leuk maar met mij morgen na naar nee niet nog nu of om ook op over te thuis tot
uit van vanuit veel voor waar wat we wel werk wij zijn
vie fin sale mons sens ede epe lier ham hof bree lens bra alle hove eu
""".split())
# A common word right after one of these is meant as a place: "from Best", "in Nice"
CUES = [[w] for w in ("from", "in", "uit", "vanuit", "near", "bij", "at", "aus", "de", "nabij")]


def plain(text: str) -> str:
    """lower case, no accents, punctuation as spaces ('s-Hertogenbosch -> s hertogenbosch)"""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"['’`]", "", text)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def inside(entry, box):
    w, s, e, n = box
    return w <= entry["lo"] <= e and s <= entry["la"] <= n


class Places:
    def __init__(self, path=PLACES_FILE):
        data = json.loads(path.read_text(encoding="utf-8"))
        self.countries = {c["c"]: c for c in data["countries"]}
        self.by_name = {}            # plain name -> [(kind, entry)], best first
        for c in data["countries"]:
            for key in c["k"]:
                self.by_name.setdefault(key, []).append(("country", c))
        for r in data.get("regions", []):
            for key in r["k"]:
                self.by_name.setdefault(key, []).append(("region", r))
        # Real names before other names (Porto is Porto, not an old name of Bordeaux),
        # biggest towns first, so the best guess comes first.
        for city in data["cities"]:
            if len(city["m"]) >= 3:
                self.by_name.setdefault(city["m"], []).append(("city", city))
        for city in data["cities"]:
            for key in city["k"]:
                if len(key) >= 3:
                    self.by_name.setdefault(key, []).append(("city", city))

    def _pick(self, key, box, home):
        """Among places with the same name, the one on the map (box) or near home, else the biggest."""
        options = self.by_name[key]
        if options[0][0] == "country" or len(options) == 1:
            return options[0]
        if box is not None:
            on_map = next((o for o in options if inside(o[1], box)), None)
            if on_map is not None:
                return on_map
        if home is not None:            # world map: Valencia in Spain, not Venezuela, unless far smaller
            top = options[0][1].get("p", 0)
            return next((o for o in options[:12] if inside(o[1], home) and o[1].get("p", 0) >= top * 0.2),
                        options[0])
        return options[0]

    def find(self, text: str, box=None, home=None):
        """The place in this message as a dict (name, country, lat, lon, kind), or None.
        box = (west, south, east, north): prefer places on that map; home: prefer places there."""
        words = re.findall(r"[^\W\d_]+(?:['’\-][^\W\d_]+)*", text)
        if not words or len(words) > 25:
            return None                            # no words, or a long story: not an answer
        keys = [plain(w) for w in words]
        whole = plain(text)
        found = []                                 # (start, length, kind, entry)
        for size in range(min(MAX_WORDS, len(words)), 0, -1):
            for i in range(len(words) - size + 1):
                key = " ".join(keys[i:i + size]).strip()
                if not key or key not in self.by_name:
                    continue
                kind, entry = self._pick(key, box, home)
                if key in COMMON and entry.get("m", key) != key:
                    continue                       # "Hallo" is an old name of Harlow: never a place
                if size == 1 and key in COMMON and key != whole and keys[i - 1:i] not in CUES:
                    continue                       # "Nice to see you" is not about Nice, "in Nice" is
                if kind == "city" and entry["p"] < 100000 and key != whole and keys[i - 1:i] not in CUES \
                        and len(words) > size:
                    continue                       # "I agree with Anna": a name, not the town Anna
                if size == 1 and len(key) <= 3 and key != whole and not words[i][:1].isupper():
                    continue
                if any(s <= i < s + n or i <= s < i + size for s, n, *_ in found):
                    continue                       # part of a longer name already found
                found.append((i, size, kind, entry, key))
        if not found:
            return None
        countries = {e["c"] for _i, _n, kind, e, _k in found if kind == "country"}
        cities = [(i, n, k, e, key) for i, n, k, e, key in found if k in ("city", "region")]
        if cities:
            # "Valencia, Spain" or "Paris Frankrijk": prefer a place in the country mentioned
            i, n, kind, entry, key = max(cities, key=lambda f: (f[1], -f[0]))
            if countries and entry["c"] not in countries:
                better = next((e for k, e in self.by_name[key] if k != "country" and e["c"] in countries), None)
                if better is not None:
                    entry = better
            return {"name": entry["n"].removesuffix(" Stad"), "country": entry["c"], "lat": entry["la"], "lon": entry["lo"],
                    "kind": kind, "countryName": self.countries.get(entry["c"], {}).get("n", entry["c"])}
        entry = next(e for _i, _n, k, e, _k in found if k == "country")
        return {"name": entry["n"], "country": entry["c"], "lat": entry["la"], "lon": entry["lo"],
                "kind": "country", "countryName": entry["n"]}
