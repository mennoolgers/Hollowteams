"""Map projections for the live map: turn latitude/longitude into a point on the map.

laea:        Lambert azimuthal equal-area (Europe, the Netherlands): little distortion near the centre.
equalearth:  Equal Earth (the whole world): countries keep their true size, looks natural.
"""
import math

EE = (1.340264, -0.081106, 0.000893, 0.003796)


def raw(lon, lat, p):
    """Projected (x, y) before scaling; y grows downwards like on screen."""
    if p["type"] == "equalearth":
        a1, a2, a3, a4 = EE
        th = math.asin(math.sqrt(3) / 2 * math.sin(math.radians(lat)))
        t2 = th * th
        t6 = t2 * t2 * t2
        x = 2 * math.sqrt(3) * math.radians(lon - p.get("lon0", 0)) * math.cos(th) / \
            (3 * (a1 + 3 * a2 * t2 + t6 * (7 * a3 + 9 * a4 * t2)))
        y = th * (a1 + a2 * t2 + t6 * (a3 + a4 * t2))
        return x, -y
    lam, phi, p0 = math.radians(lon - p["lon0"]), math.radians(lat), math.radians(p["lat0"])
    k = math.sqrt(2 / max(1e-9, 1 + math.sin(p0) * math.sin(phi) + math.cos(p0) * math.cos(phi) * math.cos(lam)))
    x = k * math.cos(phi) * math.sin(lam)
    y = k * (math.cos(p0) * math.sin(phi) - math.sin(p0) * math.cos(phi) * math.cos(lam))
    return x, -y


def to_map(lon, lat, p):
    """Point on the map, from 0 to 1000 across its width."""
    x, y = raw(lon, lat, p)
    return (x - p["x0"]) * p["scale"], (y - p["y0"]) * p["scale"]
