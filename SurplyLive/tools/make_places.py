"""Builds assets/places_europe.json: European cities and countries that the map understands.

Cities: GeoNames (www.geonames.org, CC BY 4.0), via the geonamescache package; all European
cities with at least 15,000 inhabitants, with their alternative names (e.g. "Den Haag").
Countries: a hand-made table with names in English, Dutch, the local language and German.
Smaller towns (5,000+ people, names only): GeoNames too, from the all-the-cities npm package
(MIT); extract its European towns with tools/extract_towns.js first and pass that file.
Run (needs:  pip install geonamescache):   .venv/bin/python tools/make_places.py [towns.json]
"""
import sys
import json
import re
import unicodedata
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "assets" / "places_europe.json"

# code: (latitude, longitude, [names])   (the point is roughly the middle of the country)
COUNTRIES = {
    "AL": (41.15, 20.17, ["albania", "albanie", "albanien", "shqiperia"]),
    "AD": (42.55, 1.60, ["andorra"]),
    "AT": (47.60, 14.10, ["austria", "oostenrijk", "osterreich", "autriche"]),
    "BY": (53.70, 28.00, ["belarus", "wit rusland", "witrusland", "weissrussland", "bielorussie"]),
    "BE": (50.60, 4.60, ["belgium", "belgie", "belgique", "belgien", "belgië"]),
    "BA": (44.20, 17.80, ["bosnia", "bosnia and herzegovina", "bosnie", "bosnien"]),
    "BG": (42.70, 25.30, ["bulgaria", "bulgarije", "bulgarien", "bulgarie"]),
    "HR": (45.10, 15.60, ["croatia", "kroatie", "hrvatska", "kroatien", "croatie"]),
    "CY": (35.00, 33.20, ["cyprus", "zypern", "chypre", "kypros"]),
    "CZ": (49.80, 15.50, ["czechia", "czech republic", "tsjechie", "cesko", "tschechien", "tchequie"]),
    "DK": (56.10, 9.30, ["denmark", "denemarken", "danmark", "danemark", "daenemark"]),
    "EE": (58.70, 25.50, ["estonia", "estland", "eesti", "estonie"]),
    "FI": (63.50, 26.00, ["finland", "suomi", "finnland", "finlande"]),
    "FR": (46.60, 2.40, ["france", "frankrijk", "frankreich"]),
    "DE": (51.10, 10.40, ["germany", "duitsland", "deutschland", "allemagne"]),
    "GR": (39.30, 22.00, ["greece", "griekenland", "hellas", "ellada", "griechenland", "grece"]),
    "HU": (47.20, 19.40, ["hungary", "hongarije", "magyarorszag", "ungarn", "hongrie"]),
    "IS": (64.90, -18.60, ["iceland", "ijsland", "island", "islande"]),
    "IE": (53.20, -8.00, ["ireland", "ierland", "eire", "irland", "irlande"]),
    "IT": (42.80, 12.60, ["italy", "italie", "italia", "italien"]),
    "XK": (42.60, 20.90, ["kosovo"]),
    "LV": (56.90, 24.60, ["latvia", "letland", "latvija", "lettland", "lettonie"]),
    "LI": (47.16, 9.55, ["liechtenstein"]),
    "LT": (55.20, 23.90, ["lithuania", "litouwen", "lietuva", "litauen", "lituanie"]),
    "LU": (49.80, 6.10, ["luxembourg", "luxemburg", "letzebuerg"]),
    "MT": (35.90, 14.40, ["malta", "malte"]),
    "MD": (47.20, 28.50, ["moldova", "moldavie", "moldawien"]),
    "MC": (43.74, 7.42, ["monaco"]),
    "ME": (42.70, 19.30, ["montenegro", "crna gora"]),
    "NL": (52.20, 5.50, ["netherlands", "the netherlands", "nederland", "holland", "niederlande", "pays bas"]),
    "MK": (41.60, 21.70, ["north macedonia", "macedonia", "noord macedonie", "nordmazedonien"]),
    "NO": (61.00, 9.50, ["norway", "noorwegen", "norge", "norwegen", "norvege"]),
    "PL": (52.10, 19.40, ["poland", "polen", "polska", "pologne"]),
    "PT": (39.60, -8.00, ["portugal"]),
    "RO": (45.90, 24.90, ["romania", "roemenie", "rumanien", "roumanie"]),
    "RU": (55.75, 37.60, ["russia", "rusland", "rossiya", "russland", "russie"]),
    "SM": (43.94, 12.46, ["san marino"]),
    "RS": (44.00, 20.80, ["serbia", "servie", "srbija", "serbien", "serbie"]),
    "SK": (48.70, 19.70, ["slovakia", "slowakije", "slovensko", "slowakei", "slovaquie"]),
    "SI": (46.10, 14.80, ["slovenia", "slovenie", "slovenija", "slowenien"]),
    "ES": (40.20, -3.70, ["spain", "spanje", "espana", "spanien", "espagne"]),
    "SE": (60.50, 15.50, ["sweden", "zweden", "sverige", "schweden", "suede"]),
    "CH": (46.80, 8.20, ["switzerland", "zwitserland", "schweiz", "suisse", "svizzera"]),
    "TR": (39.00, 33.00, ["turkey", "turkije", "turkiye", "tuerkei", "turquie"]),
    "UA": (49.00, 31.40, ["ukraine", "oekraine", "ukraina"]),
    "GB": (53.00, -1.80, ["united kingdom", "great britain", "britain", "verenigd koninkrijk", "groot brittannie"]),
}
# Parts of the UK people often name, and short codes (only understood when the whole message is the code)
REGIONS = {
    "england": ("GB", 52.50, -1.50, "England"), "engeland": ("GB", 52.50, -1.50, "England"),
    "scotland": ("GB", 56.80, -4.20, "Scotland"), "schotland": ("GB", 56.80, -4.20, "Scotland"),
    "wales": ("GB", 52.30, -3.70, "Wales"),
    "northern ireland": ("GB", 54.60, -6.70, "Northern Ireland"), "noord ierland": ("GB", 54.60, -6.70, "Northern Ireland"),
}
EUROPE = set(COUNTRIES)
BOX = (-26.0, 33.0, 45.0, 72.0)          # west, south, east, north
LATIN = re.compile(r"^[A-Za-zÀ-ÖØ-öø-ÿĀ-žḀ-ỿ' .\-]+$")


def plain(text: str) -> str:
    """lower case, no accents, hyphens and apostrophes as spaces: 's-Hertogenbosch -> s hertogenbosch"""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"['’`]", "", text)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


def main():
    import geonamescache
    gc = geonamescache.GeonamesCache()
    names = {c: info[2] for c, info in COUNTRIES.items()}
    english = {c: n[0].title() for c, n in names.items()}
    cities = []
    for city in gc.get_cities().values():
        code, lat, lon = city["countrycode"], float(city["latitude"]), float(city["longitude"])
        if code not in EUROPE or not (BOX[0] <= lon <= BOX[2] and BOX[1] <= lat <= BOX[3]):
            continue
        keys = {plain(city["name"])}
        if city["population"] >= 50000:            # well-known places: also Dutch/English/... names
            for alt in city.get("alternatenames", []):
                if len(alt) >= 4 and LATIN.match(alt) and not alt.isupper() and len(alt) <= 30:
                    keys.add(plain(alt))
        keys.discard("")
        cities.append({"n": city["name"], "c": code, "la": round(lat, 3), "lo": round(lon, 3),
                       "p": int(city["population"]), "k": sorted(keys - {plain(city["name"])}),
                       "m": plain(city["name"])})
    known = {(c["m"], c["c"]) for c in cities}
    ids = {str(c["geonameid"]) for c in gc.get_cities().values()}
    if len(sys.argv) > 1:                          # extra small towns
        for town in json.loads(Path(sys.argv[1]).read_text()):
            lat, lon = float(town["la"]), float(town["lo"])
            key = plain(town["n"])
            if town["p"] < 5000 or str(town["id"]) in ids or (key, town["c"]) in known or not key \
                    or not (BOX[0] <= lon <= BOX[2] and BOX[1] <= lat <= BOX[3]) or not LATIN.match(town["n"]):
                continue
            known.add((key, town["c"]))
            cities.append({"n": town["n"], "c": town["c"], "la": round(lat, 3), "lo": round(lon, 3),
                           "p": int(town["p"]), "k": [], "m": key})
    countries = [{"c": c, "n": english[c] if c != "GB" else "United Kingdom", "la": la, "lo": lo,
                  "k": sorted({plain(x) for x in n})} for c, (la, lo, n) in COUNTRIES.items()]
    regions = [{"c": c, "n": label, "la": la, "lo": lo, "k": [key]} for key, (c, la, lo, label) in REGIONS.items()]
    data = {"source": "Cities: GeoNames (geonames.org), CC BY 4.0. Countries: SurplyLive.",
            "cities": sorted(cities, key=lambda x: -x["p"]), "countries": countries, "regions": regions}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    alt_count = sum(len(c["k"]) for c in cities)
    print(f"Saved {OUT}: {len(cities)} cities ({alt_count} other names), {len(countries)} countries, "
          f"{OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
