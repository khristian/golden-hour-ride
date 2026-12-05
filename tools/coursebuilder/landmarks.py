"""Landmarks: famous buildings along the route, drawn in their real place, size and height, with a simple shape where a
box would not be recognised (an obelisk, a dome), and named in a banner as the rider passes. A landmark with no shape
is a place named in a banner only (a lake, a quarter of the city).

The building is the OpenStreetMap building at the given point, found with a query of its own (some famous buildings
are mapped as multipolygons, which the scenery query doesn't fetch). Its footprint gives the size and the direction;
its height comes from its tags unless one is given.
"""

import math

from . import BuildError, osm
from .markers import _along

SHAPES = ("box", "obelisk", "dome", "capitol", "arches", "none")
NAMED_WITHIN = 1000.0  # metres: a landmark is named on passes of the route this near, and
NAMED_NEAREST = 1.5, 150.0  # no farther than 1.5 × its nearest pass's distance + 150 m (not on every lap of a loop)


def landmark_query(lat, lon):
    return f"""[out:json][timeout:60];
(
  way["building"](around:80,{lat:.6f},{lon:.6f});
  relation["building"](around:80,{lat:.6f},{lon:.6f});
);
out geom;"""


def _inside(p, ring):
    """Is point p inside the closed ring (a list of points)?"""
    x, z, hit = p[0], p[1], False
    for (x1, z1), (x2, z2) in zip(ring, ring[1:] + ring[:1]):
        if (z1 > z) != (z2 > z) and x < x1 + (z - z1) * (x2 - x1) / (z2 - z1):
            hit = not hit
    return hit


def footprint(elements, frame, point):
    """The building at a point (local metres) among Overpass elements: (its outline's points, its tags), from the
    building whose outline holds the point, or else the nearest; None if there is none."""
    to_xy = frame.lonlat()

    def local(g):
        return frame.local(*to_xy.transform(g["lon"], g["lat"], direction="INVERSE"))

    found = []
    for e in elements:
        tags = e.get("tags", {})
        if e.get("type") == "way" and len(e.get("geometry") or []) >= 4:
            outlines = [[local(g) for g in e["geometry"]]]
        elif e.get("type") == "relation":
            parts = [
                [(g["lat"], g["lon"]) for g in m["geometry"]]
                for m in e.get("members", [])
                if m.get("type") == "way" and m.get("geometry") and (m.get("role") or "outer") == "outer"
            ]
            outlines = [[local({"lat": la, "lon": lo}) for la, lo in r] for r in osm.rings(parts)]
        else:
            continue
        if not outlines:
            continue
        pts = [p for r in outlines for p in r]
        cx, cz = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        holds = any(_inside(point, r) for r in outlines)
        found.append((not holds, math.dist((cx, cz), point), pts, tags))
    if not found:
        return None
    _, _, pts, tags = min(found, key=lambda f: (f[0], f[1]))
    return pts, tags


def make(elements, frame, name, point, shape, height=None):
    """A landmark for scenery.json: {name, shape, x, z, w, d, ang, h}, from the building at point (local metres)."""
    if shape == "none":
        return {"name": name, "shape": "none", "x": round(point[0], 1), "z": round(point[1], 1)}
    found = footprint(elements, frame, point)
    if not found:
        raise BuildError(f'no OpenStreetMap building within 80 m of the --landmark "{name}"')
    pts, tags = found
    x, z, w, d, ang = osm._box(pts)
    if w < d:
        w, d, ang = d, w, ang + math.pi / 2
    h = height if height else osm._height(tags)
    return {
        "name": name,
        "shape": shape,
        "x": round(x, 1),
        "z": round(z, 1),
        "w": round(w, 1),
        "d": round(d, 1),
        "ang": round(ang, 3),
        "h": round(h, 1),
    }


def banners(road_xz, landmark, point):
    """Markers naming a landmark at the route's nearest approach on its nearest passes, either way: within
    NAMED_WITHIN, and not much farther than the nearest (a loop ridden in laps that passes it across a river, say, is
    not named every lap)."""
    found = nearest_approaches(road_xz, point)
    if not found:
        return []
    k, extra = NAMED_NEAREST
    reach = min(d for _, d in found) * k + extra
    return [{"at": at, "title": landmark["name"]} for at, d in found if d <= reach]


def nearest_approaches(road_xz, point):
    """Each pass of the closed road line within NAMED_WITHIN of point, however near the passes run to each other (the
    way there and back through a city both stay within a kilometre of a landmark): (metres along the line, how near),
    where the distance is least. Two such places are one pass unless the road goes well away in between, beyond
    NAMED_NEAREST's reach of the farther of them (a road that wiggles past a landmark passes it once)."""
    along, _ = _along(road_xz)
    n = len(road_xz)
    near = []  # each point's nearest spot on its segment: (metres along, distance)
    for k in range(n):
        a, b = road_xz[k], road_xz[(k + 1) % n]
        dx, dz = b[0] - a[0], b[1] - a[1]
        ll = dx * dx + dz * dz or 1.0
        t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dz) / ll))
        near.append((along[k] + t * math.sqrt(ll), math.hypot(point[0] - a[0] - t * dx, point[1] - a[1] - t * dz)))
    dist = [d for _, d in near]
    lows = [k for k in range(n) if dist[k] < NAMED_WITHIN and dist[k] <= dist[k - 1] and dist[k] < dist[(k + 1) % n]]
    k_, extra = NAMED_NEAREST

    def apart(i, j):  # does the road go well away between points i and j, either way round the loop?
        lim = max(dist[i], dist[j]) * k_ + extra
        i, j = min(i, j), max(i, j)
        return max(dist[i : j + 1]) > lim and max(dist[j:] + dist[: i + 1]) > lim

    kept = []
    for k in sorted(lows, key=lambda k: dist[k]):  # nearest first: it stands for the rest of its pass
        if all(apart(k, o) for o in kept):
            kept.append(k)
    return sorted((round(near[k][0], 1), near[k][1]) for k in kept)


def covers(landmark, x, z, margin=3.0):
    """Does the landmark's footprint (with a margin) hold the point? Its ordinary building is left out there."""
    if landmark["shape"] == "none":
        return False
    c, s = math.cos(landmark["ang"]), math.sin(landmark["ang"])
    u = (x - landmark["x"]) * c + (z - landmark["z"]) * s
    v = -(x - landmark["x"]) * s + (z - landmark["z"]) * c
    return abs(u) <= landmark["w"] / 2 + margin and abs(v) <= landmark["d"] / 2 + margin


def fetch_all(specs, frame, road_xz, cache_dir):
    """The landmarks given on the command line ([(name, lat, lon, shape, height), ...]): (scenery.json's landmarks,
    the markers naming them)."""
    to_xy = frame.lonlat()
    out, marks = [], []
    for name, lat, lon, shape, height in specs:
        point = frame.local(*to_xy.transform(lon, lat, direction="INVERSE"))
        elements = [] if shape == "none" else osm.fetch(landmark_query(lat, lon), cache_dir).get("elements", [])
        lm = make(elements, frame, name, point, shape, height)
        out.append(lm)
        marks += banners(road_xz, lm, point)
    return out, marks
