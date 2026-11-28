"""Builds assets/europe_map.json: the outline of Europe's countries, already projected.

Source: Natural Earth (public domain), as packed in the world-atlas npm package (ISC licence):
    npm pack world-atlas@2.0.2   then unpack and pass countries-50m.json to this script.
Run:   .venv/bin/python tools/make_europe_map.py path/to/countries-50m.json
The map uses a Lambert azimuthal equal-area projection centred on Europe (like most EU maps).
Point coordinates are stored from 0 to 1000 across the map's width.
"""
import json
import math
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "assets" / "europe_map.json"
LON0, LAT0 = 10.0, 52.0
# ISO numeric (used by Natural Earth / world-atlas) -> the two-letter codes used by the place list
ISO = {"008": "AL", "020": "AD", "040": "AT", "112": "BY", "056": "BE", "070": "BA", "100": "BG",
       "191": "HR", "196": "CY", "203": "CZ", "208": "DK", "233": "EE", "246": "FI", "250": "FR",
       "276": "DE", "300": "GR", "348": "HU", "352": "IS", "372": "IE", "380": "IT", "428": "LV",
       "438": "LI", "440": "LT", "442": "LU", "470": "MT", "498": "MD", "492": "MC", "499": "ME",
       "528": "NL", "807": "MK", "578": "NO", "616": "PL", "620": "PT", "642": "RO", "643": "RU",
       "674": "SM", "688": "RS", "703": "SK", "705": "SI", "724": "ES", "752": "SE", "756": "CH",
       "792": "TR", "804": "UA", "826": "GB"}
VIEW = (-24.0, 34.0, 42.0, 71.5)          # west, south, east, north of the area that is shown


def project(lon, lat):
    l, p = math.radians(lon - LON0), math.radians(lat)
    p0 = math.radians(LAT0)
    k = math.sqrt(2 / (1 + math.sin(p0) * math.sin(p) + math.cos(p0) * math.cos(p) * math.cos(l)))
    x = k * math.cos(p) * math.sin(l)
    y = k * (math.cos(p0) * math.sin(p) - math.sin(p0) * math.cos(p) * math.cos(l))
    return x, -y                            # y grows downwards, like on screen


def view_box():
    pts = [project(VIEW[0] + (VIEW[2] - VIEW[0]) * i / 40, VIEW[1] + (VIEW[3] - VIEW[1]) * j / 40)
           for i in range(41) for j in range(41)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    # the corners of the box bulge; trim a little so the view is filled with map
    return min(xs) * 0.82, min(ys) * 0.97, max(xs) * 0.80, max(ys) * 0.93


def main(src):
    topo = json.loads(Path(src).read_text())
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

    def ring(indices):
        out = []
        for i in indices:
            pts = arcs[i] if i >= 0 else arcs[~i][::-1]
            out.extend(pts if not out else pts[1:])
        return out

    x0, y0, x1, y1 = view_box()
    scale = 1000 / (x1 - x0)
    height = (y1 - y0) * scale
    countries = []
    for geom in topo["objects"]["countries"]["geometries"]:
        if geom.get("type") not in ("Polygon", "MultiPolygon"):
            continue
        polys = geom["arcs"] if geom["type"] == "MultiPolygon" else [geom["arcs"]]
        rings = []
        for poly in polys:
            for r in poly[:1]:              # outer ring only (lakes are left out)
                lonlat = ring(r)
                if not any(-40 <= lo <= 70 and 25 <= la <= 82 for lo, la in lonlat):
                    continue
                pts, last = [], None
                for lo, la in lonlat:
                    px, py = project(lo, la)
                    px, py = round((px - x0) * scale, 1), round((py - y0) * scale, 1)
                    if last is None or abs(px - last[0]) + abs(py - last[1]) >= 0.6:
                        pts.append([px, py])
                        last = (px, py)
                if len(pts) < 3:
                    continue
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                if max(xs) < -50 or min(xs) > 1050 or max(ys) < -50 or min(ys) > height + 50:
                    continue
                if (max(xs) - min(xs)) * (max(ys) - min(ys)) < 0.4:
                    continue                # tiny islets
                rings.append(pts)
        if rings:
            name = geom.get("properties", {}).get("name", "")
            code = "XK" if name == "Kosovo" else ISO.get(str(geom.get("id")), "")
            countries.append({"name": name, "c": code, "rings": rings})
    data = {"source": "Natural Earth (public domain), via world-atlas",
            "projection": {"type": "laea", "lon0": LON0, "lat0": LAT0, "x0": x0, "y0": y0, "scale": scale},
            "width": 1000, "height": round(height, 1), "countries": countries}
    OUT.write_text(json.dumps(data, separators=(",", ":")))
    print(f"Saved {OUT}: {len(countries)} countries, size 1000 x {height:.0f}, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main(sys.argv[1])
