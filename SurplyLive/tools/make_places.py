"""Builds assets/places.json: the cities, towns, regions and countries the live map understands.

Cities: GeoNames (www.geonames.org, CC BY 4.0), via the geonamescache package; all cities in the
world with at least 15,000 inhabitants, with other names for big ones (e.g. "Den Haag", "Keulen").
Smaller towns (Europe 5,000+, the Netherlands 1,000+, names only): GeoNames too, from the
all-the-cities npm package (MIT); extract them with tools/extract_towns.cjs first.
Countries: every country (English names), plus Dutch / local names for the ones people often type;
the pin goes in the middle of the country's largest piece of land (from the world-atlas map data).
Run (needs:  pip install geonamescache):
    .venv/bin/python tools/make_places.py towns.json path/to/world-atlas/package
"""
import sys
import json
import re
import unicodedata
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "assets" / "places.json"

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
    "GB": (53.00, -1.80, ["united kingdom", "great britain", "britain", "verenigd koninkrijk", "groot brittannie", "uk"]),
}
COUNTRIES["NL"][2].append("nl")
# Other names for countries outside Europe (English names come from GeoNames)
WORLD_NAMES = {
    "US": ["usa", "us", "america", "amerika", "united states of america", "verenigde staten"],
    "CA": ["canada"], "MX": ["mexico"], "BR": ["brazil", "brazilie", "brasil"], "AR": ["argentinie"],
    "CL": ["chili"], "CO": ["colombia"], "PE": ["peru"], "ZA": ["south africa", "zuid afrika"],
    "EG": ["egypte"], "MA": ["marokko", "maroc"], "TN": ["tunesie"], "DZ": ["algerije"],
    "IN": ["india", "indie"], "CN": ["china"], "JP": ["japan"], "KR": ["south korea", "zuid korea", "korea"],
    "ID": ["indonesie"], "AU": ["australie", "oz"], "NZ": ["nieuw zeeland"], "PH": ["filipijnen"],
    "AE": ["uae", "emirates", "verenigde arabische emiraten", "emiraten"], "SA": ["saoedi arabie"],
    "MY": ["maleisie"], "SR": ["suriname", "sranan"], "CW": ["curacao", "curacao"], "AW": ["aruba"],
    "BQ": ["bonaire", "sint eustatius", "saba"], "SX": ["sint maarten"], "IL": ["israel"],
    "TH": ["thailand"], "VN": ["vietnam"], "SG": ["singapore", "singapur"], "IR": ["iran"],
    "IQ": ["irak", "iraq"], "SY": ["syrie"], "LB": ["libanon"], "JO": ["jordanie"], "KE": ["kenia"],
    "NG": ["nigeria"], "GH": ["ghana"], "ET": ["ethiopie"], "TZ": ["tanzania"], "UG": ["oeganda"],
    "CU": ["cuba"], "DO": ["dominicaanse republiek"], "VE": ["venezuela"], "EC": ["ecuador"],
    "TW": ["taiwan"], "HK": ["hong kong", "hongkong"], "PK": ["pakistan"], "BD": ["bangladesh"],
    "LK": ["sri lanka"], "NP": ["nepal"], "QA": ["qatar"], "KW": ["koeweit"], "GE": ["georgie"],
    "AM": ["armenie"], "AZ": ["azerbeidzjan"], "KZ": ["kazachstan"],
}
# Provinces and well-known regions of the Netherlands (the city names Groningen and Utrecht win)
NL_REGIONS = {
    "drenthe": (52.86, 6.62, "Drenthe"), "friesland": (53.11, 5.85, "Friesland"),
    "fryslan": (53.11, 5.85, "Friesland"), "flevoland": (52.53, 5.60, "Flevoland"),
    "overijssel": (52.44, 6.45, "Overijssel"), "gelderland": (52.06, 5.95, "Gelderland"),
    "noord holland": (52.58, 4.87, "Noord-Holland"), "north holland": (52.58, 4.87, "Noord-Holland"),
    "zuid holland": (52.00, 4.50, "Zuid-Holland"), "south holland": (52.00, 4.50, "Zuid-Holland"),
    "zeeland": (51.49, 3.85, "Zeeland"), "noord brabant": (51.56, 5.20, "Noord-Brabant"),
    "brabant": (51.56, 5.20, "Noord-Brabant"), "north brabant": (51.56, 5.20, "Noord-Brabant"),
    "limburg": (51.20, 5.93, "Limburg"), "twente": (52.30, 6.80, "Twente"),
    "achterhoek": (51.98, 6.50, "Achterhoek"), "veluwe": (52.20, 5.85, "Veluwe"),
    "west friesland": (52.70, 5.05, "West-Friesland"), "texel": (53.08, 4.80, "Texel"),
    "vlieland": (53.27, 5.03, "Vlieland"), "terschelling": (53.40, 5.35, "Terschelling"),
    "ameland": (53.45, 5.78, "Ameland"), "schiermonnikoog": (53.48, 6.20, "Schiermonnikoog"), "het gooi": (52.25, 5.17, "Het Gooi"),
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


def land_centres(folder):
    """lat, lon of the middle of each country's largest piece of land (world-atlas, 50m)."""
    topo = json.loads((Path(folder) / "countries-50m.json").read_text())
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    arcs = []
    for arc in topo["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x, y = x + dx, y + dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)
    import geonamescache
    iso = {str(c["isonumeric"]).zfill(3): c["iso"] for c in geonamescache.GeonamesCache().get_countries().values()}
    out = {}
    for geom in topo["objects"]["countries"]["geometries"]:
        code = iso.get(str(geom.get("id")))
        if not code or geom.get("type") not in ("Polygon", "MultiPolygon"):
            continue
        polys = geom["arcs"] if geom["type"] == "MultiPolygon" else [geom["arcs"]]
        best = None
        for poly in polys:
            ring = []
            for i in poly[0]:
                pts = arcs[i] if i >= 0 else arcs[~i][::-1]
                ring.extend(pts if not ring else pts[1:])
            if max(p[0] for p in ring) - min(p[0] for p in ring) > 180:
                continue                               # crosses the date line: skip this piece
            a = cx = cy = 0.0
            for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
                f = x0 * y1 - x1 * y0
                a += f
                cx += (x0 + x1) * f
                cy += (y0 + y1) * f
            if a and (best is None or abs(a) > best[0]):
                best = (abs(a), cy / (3 * a), cx / (3 * a))
        if best:
            out[code] = (round(best[1], 2), round(best[2], 2))
    return out


def main():
    import geonamescache
    gc = geonamescache.GeonamesCache()
    centres = land_centres(sys.argv[2])
    cities = []
    for city in gc.get_cities().values():
        code, lat, lon = city["countrycode"], float(city["latitude"]), float(city["longitude"])
        europe = code in EUROPE and BOX[0] <= lon <= BOX[2] and BOX[1] <= lat <= BOX[3]
        keys = {plain(city["name"])}
        if city["population"] >= (50000 if europe else 250000):   # well-known places: other names too
            for alt in city.get("alternatenames", []):
                if len(alt) >= 4 and LATIN.match(alt) and not alt.isupper() and len(alt) <= 30:
                    keys.add(plain(alt))
        keys.discard("")
        if not plain(city["name"]):
            continue
        cities.append({"n": city["name"], "c": code, "la": round(lat, 3), "lo": round(lon, 3),
                       "p": int(city["population"]), "k": sorted(keys - {plain(city["name"])}),
                       "m": plain(city["name"])})
    known = {(c["m"], c["c"]) for c in cities}
    ids = {str(c["geonameid"]) for c in gc.get_cities().values()}
    for town in json.loads(Path(sys.argv[1]).read_text()):       # extra small towns
        lat, lon = float(town["la"]), float(town["lo"])
        key = plain(town["n"])
        least = 1000 if town["c"] == "NL" else 5000
        if town["p"] < least or str(town["id"]) in ids or (key, town["c"]) in known or not key \
                or not (BOX[0] <= lon <= BOX[2] and BOX[1] <= lat <= BOX[3]) or not LATIN.match(town["n"]):
            continue
        known.add((key, town["c"]))
        cities.append({"n": town["n"], "c": town["c"], "la": round(lat, 3), "lo": round(lon, 3),
                       "p": int(town["p"]), "k": [], "m": key})
    countries = []
    for c, info in sorted(gc.get_countries().items()):
        name = {"GB": "United Kingdom", "NL": "Netherlands", "CZ": "Czechia"}.get(c, info["name"])
        keys = {plain(info["name"]), plain(name)}
        if c in COUNTRIES:
            la, lo, extra = COUNTRIES[c]
            keys |= {plain(x) for x in extra}
        elif c in centres:
            la, lo = centres[c]
        else:
            continue                                   # tiny places without land on the map
        keys |= {plain(x) for x in WORLD_NAMES.get(c, [])}
        keys.discard("")
        countries.append({"c": c, "n": name, "la": la, "lo": lo, "k": sorted(keys)})
    regions = [{"c": c, "n": label, "la": la, "lo": lo, "k": [key]} for key, (c, la, lo, label) in REGIONS.items()]
    regions += [{"c": "NL", "n": label, "la": la, "lo": lo, "k": [key]} for key, (la, lo, label) in NL_REGIONS.items()]
    data = {"source": "Cities: GeoNames (geonames.org), CC BY 4.0. Countries: SurplyLive.",
            "cities": sorted(cities, key=lambda x: -x["p"]), "countries": countries, "regions": regions}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    alt_count = sum(len(c["k"]) for c in cities)
    print(f"Saved {OUT}: {len(cities)} cities ({alt_count} other names), {len(countries)} countries, "
          f"{len(regions)} regions, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
