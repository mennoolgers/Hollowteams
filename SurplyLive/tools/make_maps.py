"""Builds the live map outlines: assets/map_europe.json, map_world.json and map_netherlands.json.

Source: Natural Earth (public domain), as packed in the world-atlas npm package (ISC licence):
    npm pack world-atlas@2.0.2   then unpack it and pass its folder to this script.
Dutch provinces (Netherlands map): Natural Earth admin-1, 10m (public domain), the file
ne_10m_admin_1_states_provinces.geojson from github.com/nvkelso/natural-earth-vector (geojson/).
Run:   .venv/bin/python tools/make_maps.py path/to/world-atlas/package path/to/admin1.geojson
Point coordinates are stored from 0 to 1000 across the map's width.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mapproj import raw  # noqa: E402

ASSETS = Path(__file__).resolve().parent.parent / "assets"
AREAS = {
    # name: (detail file, projection, (west, south, east, north), trim of the box, countries in focus)
    "europe": ("countries-50m.json", {"type": "laea", "lon0": 10.0, "lat0": 52.0},
               (-24.0, 34.0, 42.0, 71.5), (0.82, 0.97, 0.80, 0.93), None),
    "world": ("countries-50m.json", {"type": "equalearth", "lon0": 0.0},
              (-180.0, -56.0, 180.0, 83.0), (1, 1, 1, 1), None),
    "netherlands": ("countries-10m.json", {"type": "laea", "lon0": 5.4, "lat0": 52.2},
                    (3.05, 50.68, 7.35, 53.62), (1, 1, 1, 1), {"NL"}),
}


# Big lakes that Natural Earth's country shapes count as land (lon, lat), drawn as water.
LAKES = {
    "IJsselmeer and Markermeer": [
        (5.04, 52.93), (5.33, 53.07), (5.40, 53.04), (5.43, 52.98), (5.40, 52.93), (5.36, 52.88),
        (5.50, 52.85), (5.70, 52.84), (5.66, 52.78), (5.60, 52.67), (5.55, 52.60), (5.47, 52.57),
        (5.42, 52.53), (5.33, 52.45), (5.22, 52.38), (5.10, 52.36), (5.00, 52.38), (5.02, 52.43),
        (5.10, 52.46), (5.06, 52.50), (5.05, 52.55), (5.06, 52.64), (5.18, 52.67), (5.29, 52.70),
        (5.22, 52.74), (5.11, 52.77), (5.05, 52.85)],
}


def clip_lon(lonlat, limit, keep_below):
    """Cut a shape at a meridian (Sutherland-Hodgman): keep the part west or east of it."""
    inside = (lambda p: p[0] <= limit) if keep_below else (lambda p: p[0] >= limit)
    out = []
    for a, b in zip(lonlat, lonlat[1:] + lonlat[:1]):
        if inside(b):
            if not inside(a):
                out.append(cross(a, b, limit))
            out.append(b)
        elif inside(a):
            out.append(cross(a, b, limit))
    return out


def cross(a, b, limit):
    t = (limit - a[0]) / (b[0] - a[0])
    return (limit, a[1] + (b[1] - a[1]) * t)


def split_dateline(lonlat):
    """A shape that crosses the date line (Russia's far east, Fiji) becomes two shapes,
    one at each edge of the world map, instead of a line straight across the map."""
    if not any(abs(a[0] - b[0]) > 180 for a, b in zip(lonlat, lonlat[1:])):
        return [lonlat]
    east = [(lo + 360 if lo < 0 else lo, la) for lo, la in lonlat]
    west = [(lo - 360 if lo > 0 else lo, la) for lo, la in lonlat]
    return [part for part in (clip_lon(east, 180.0, True), clip_lon(west, -180.0, False)) if len(part) >= 3]


def iso_table():
    """ISO numeric (world-atlas ids) -> two-letter codes, from geonamescache."""
    import geonamescache
    return {str(c["isonumeric"]).zfill(3): c["iso"] for c in geonamescache.GeonamesCache().get_countries().values()}


def view_box(p, view, trim):
    w, s, e, n = view
    pts = [raw(w + (e - w) * i / 60, s + (n - s) * j / 60, p) for i in range(61) for j in range(61)]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    return min(xs) * trim[0], min(ys) * trim[1], max(xs) * trim[2], max(ys) * trim[3]


def decode(topo):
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
    return arcs


def provinces(path, proj, x0, y0, scale):
    """The twelve Dutch provinces, projected like the Netherlands map."""
    data = json.loads(Path(path).read_text())
    out = []
    for f in data["features"]:
        props = f["properties"]
        if props.get("iso_a2") != "NL" or props.get("type_en") != "Province":
            continue
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        rings = []
        for poly in polys:
            pts, last = [], None
            for lo, la in poly[0]:
                px, py = raw(lo, la, proj)
                q = [round((px - x0) * scale, 1), round((py - y0) * scale, 1)]
                if last is None or abs(q[0] - last[0]) + abs(q[1] - last[1]) >= 0.8:
                    pts.append(q)
                    last = q
            if len(pts) >= 3:
                rings.append(pts)
        lo, la = props.get("longitude"), props.get("latitude")
        label = None
        if lo is not None and la is not None:
            px, py = raw(lo, la, proj)
            label = [round((px - x0) * scale, 1), round((py - y0) * scale, 1)]
        out.append({"name": props["name"], "rings": rings, "label": label})
    return out


def build(area, folder, iso):
    src, proj, view, trim, focus = AREAS[area]
    topo = json.loads((Path(folder) / src).read_text())
    arcs = decode(topo)

    def ring(indices):
        out = []
        for i in indices:
            pts = arcs[i] if i >= 0 else arcs[~i][::-1]
            out.extend(pts if not out else pts[1:])
        return out

    x0, y0, x1, y1 = view_box(proj, view, trim)
    scale = 1000 / (x1 - x0)
    height = (y1 - y0) * scale
    w, s, e, n = view
    pad_lon, pad_lat = (e - w) * 0.4, (n - s) * 0.4
    step = 0.6 if area != "world" else 0.9
    def shape_point(lo, la):
        px, py = raw(lo, la, proj)
        return [round((px - x0) * scale, 1), round((py - y0) * scale, 1)]

    def shape(lonlat):
        if not any(w - pad_lon <= lo <= e + pad_lon and s - pad_lat <= la <= n + pad_lat for lo, la in lonlat):
            return None
        pts, last = [], None
        for lo, la in lonlat:
            px, py = raw(lo, la, proj)
            px, py = round((px - x0) * scale, 1), round((py - y0) * scale, 1)
            if last is None or abs(px - last[0]) + abs(py - last[1]) >= step:
                pts.append([px, py])
                last = (px, py)
        if len(pts) < 3:
            return None
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        if max(xs) < -50 or min(xs) > 1050 or max(ys) < -50 or min(ys) > height + 50:
            return None
        area_px = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2
        if area_px < 0.4:
            return None                                 # tiny islets, or a sliver left at the date line
        return pts

    countries = []
    for geom in topo["objects"]["countries"]["geometries"]:
        if geom.get("type") not in ("Polygon", "MultiPolygon"):
            continue
        polys = geom["arcs"] if geom["type"] == "MultiPolygon" else [geom["arcs"]]
        rings = []
        lines = []                                    # borders, without the cut along the date line
        for poly in polys:
            parts = split_dateline(ring(poly[0])) if area == "world" else [ring(poly[0])]   # outer ring only
            for lonlat in parts:
                pts = shape(lonlat)
                if not pts:
                    continue
                rings.append(pts)
                if area == "world" and (len(parts) > 1 or any(abs(lo) >= 179.99 for lo, _la in lonlat)):
                    edge = [abs(lo) >= 179.99 for lo, _la in lonlat]
                    run = []
                    for (lo, la), on_edge, nxt in zip(lonlat, edge, edge[1:] + edge[:1]):
                        q = shape_point(lo, la)
                        run.append(q)
                        if on_edge and nxt:            # this piece runs along the edge: break the line
                            if len(run) > 1:
                                lines.append(run)
                            run = []
                    if len(run) > 1:
                        lines.append(run)
                else:
                    lines.append(pts + pts[:1])
        name = geom.get("properties", {}).get("name", "")
        if rings and name != "Antarctica":
            code = "XK" if name == "Kosovo" else iso.get(str(geom.get("id")), "")
            entry = {"name": name, "c": code, "rings": rings}
            if any(len(r) != len(l) - 1 for r, l in zip(rings, lines)) or len(lines) != len(rings):
                entry["lines"] = lines
            if focus is not None and code not in focus:
                entry["dim"] = True                     # neighbours: drawn darker
            countries.append(entry)
    data = {"source": "Natural Earth (public domain), via world-atlas", "area": area,
            "projection": {**proj, "x0": x0, "y0": y0, "scale": scale},
            "lakes": [[[round((x - x0) * scale, 1), round((y - y0) * scale, 1)]
                       for x, y in (raw(lo, la, proj) for lo, la in pts)] for pts in LAKES.values()]
            if area != "world" else [],
            "view": view, "width": 1000, "height": round(height, 1), "countries": countries}
    out = ASSETS / f"map_{area}.json"
    if area == "netherlands" and len(sys.argv) > 2:
        data["provinces"] = provinces(sys.argv[2], proj, x0, y0, scale)
    out.write_text(json.dumps(data, separators=(",", ":")))
    print(f"Saved {out.name}: {len(countries)} countries, 1000 x {height:.0f}, {out.stat().st_size // 1024} KB")


if __name__ == "__main__":
    table = iso_table()
    for name in AREAS:
        build(name, sys.argv[1], table)
