"""Scenery from OpenStreetMap: buildings, single trees, woodland, hedges and walls; water; and road bridges.

Fetched from the Overpass API for the terrain square and cached, so a rebuild doesn't fetch again.
OpenStreetMap data is © OpenStreetMap contributors, under the ODbL.
"""

import base64
import bisect
import hashlib
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

from . import BuildError

OVERPASS = "https://overpass-api.de/api/interpreter"
USER_AGENT = "golden-hour-ride-coursebuilder"
CREDIT = {
    "text": "Buildings, woods and hedges © OpenStreetMap contributors.",
    "licence": "ODbL-1.0",
    "url": "https://www.openstreetmap.org/copyright",
}
GOLF_CREDIT = (
    "Buildings, woods, hedges and golf courses © OpenStreetMap contributors."  # the credit, on a course with golf
)

TALL = 20  # metres: buildings this tall are kept however far from the road, as they show over the horizon
MAX_BUILDING = 200  # metres: longer footprints are usually a site, a terrace or a mapping error, not one block
SMALL_BUILDINGS = {"garage", "garages", "shed", "hut", "carport", "roof", "greenhouse"}


def query(south, west, north, east):
    box = f"({south:.6f},{west:.6f},{north:.6f},{east:.6f})"
    return f"""[out:json][timeout:180];
(
  way["building"]{box};
  node["natural"="tree"]{box};
  way["natural"="wood"]{box};
  way["landuse"="forest"]{box};
  relation["natural"="wood"]{box};
  relation["landuse"="forest"]{box};
  way["barrier"~"^(hedge|wall|retaining_wall)$"]{box};
);
out geom;"""


def fetch(q, cache_dir):
    """Overpass's answer to a query, from the cache if this query has been asked before."""
    cache = Path(cache_dir) / f"overpass-{hashlib.sha256(q.encode()).hexdigest()[:16]}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    body = urllib.parse.urlencode({"data": q}).encode()
    request = urllib.request.Request(OVERPASS, data=body, headers={"User-Agent": USER_AGENT})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=240) as r:
                data = r.read()
            break
        except urllib.error.HTTPError as ex:  # busy: wait and try again
            if ex.code not in (429, 502, 503, 504) or attempt == 4:
                raise BuildError(f"OpenStreetMap (Overpass) refused the request: {ex}") from ex
            time.sleep(15 * (attempt + 1))
        except urllib.error.URLError as ex:
            raise BuildError(f"could not reach OpenStreetMap (Overpass): {ex.reason}. Use --no-osm to skip") from ex
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(data)
    return json.loads(data)


def _height(tags):
    """A building's height in metres, from its tags or its kind."""
    try:
        return max(2.5, float(str(tags.get("height", "")).replace("m", "").strip()))
    except ValueError:
        pass
    try:
        return max(2.5, float(tags["building:levels"]) * 3)
    except (KeyError, ValueError):
        pass
    if tags.get("building") == "church" or tags.get("amenity") == "place_of_worship":
        return 13.0
    if tags.get("building") in SMALL_BUILDINGS:
        return 2.6
    return 5.6


def _box(pts):
    """The smallest rectangle around a footprint, trying each wall's direction: (x, z, width, depth, angle)."""
    best = None
    for (x1, z1), (x2, z2) in zip(pts, pts[1:]):
        length = math.hypot(x2 - x1, z2 - z1)
        if length < 0.5:
            continue
        ux, uz = (x2 - x1) / length, (z2 - z1) / length
        us = [x * ux + z * uz for x, z in pts]
        vs = [-x * uz + z * ux for x, z in pts]
        w, d = max(us) - min(us), max(vs) - min(vs)
        if best is None or w * d < best[0]:
            cu, cv = (max(us) + min(us)) / 2, (max(vs) + min(vs)) / 2
            best = (w * d, cu * ux - cv * uz, cu * uz + cv * ux, w, d, math.atan2(uz, ux))
    return best and best[1:]


class _Road:
    """Distance from the road line, for many points at once."""

    def __init__(self, road_xz):
        self.xz = np.asarray(road_xz, dtype=float)

    def dist(self, x, z):
        return float(np.sqrt(((self.xz[:, 0] - x) ** 2 + (self.xz[:, 1] - z) ** 2).min()))


def convert(elements, frame, road_xz):
    """OpenStreetMap elements to the course's scenery: buildings, trees, lines (hedges and walls) and woods.

    road_xz is the road line in local metres. Things you'd never see from the road, or that overlap it, are left
    out. The format of each entry is in docs/refactor-plan.md ("Course format, version 1").
    """
    to_xy = frame.lonlat()
    half = frame.half
    road = _Road(road_xz)

    def local(lat, lon):
        x, y = to_xy.transform(lon, lat, direction="INVERSE")
        return frame.local(x, y)

    def inside(x, z, m=0):
        return abs(x) < half - m and abs(z) < half - m

    def ring(geom):
        return [local(p["lat"], p["lon"]) for p in geom]

    buildings, trees, lines, woods, holes = [], [], [], [], []
    for e in elements:
        t = e.get("tags", {})
        if e["type"] == "node":
            if t.get("natural") == "tree":
                x, z = local(e["lat"], e["lon"])
                if inside(x, z, 20) and road.dist(x, z) > 4.5:
                    trees.append([round(x, 1), round(z, 1)])
        elif e["type"] == "way" and "geometry" in e:
            pts = ring(e["geometry"])
            if t.get("building") and len(pts) >= 4:
                b = _box(pts)
                if not b:
                    continue
                x, z, w, d, ang = b
                if w < d:
                    w, d, ang = d, w, ang + math.pi / 2
                if not inside(x, z, 40) or w > MAX_BUILDING or w < 2 or d < 2:
                    continue
                rd = road.dist(x, z)
                h = _height(t)
                if (rd > 700 and h < TALL) or rd < d / 2 + 4.5:
                    continue
                pitched = 0 if (h < 3.5 or d > 14) else 1
                buildings.append(
                    [round(x, 1), round(z, 1), round(w, 1), round(d, 1), round(ang, 3), round(h, 1), pitched]
                )
            elif t.get("natural") == "wood" or t.get("landuse") == "forest":
                if len(pts) >= 4:
                    woods.append(pts)
            elif t.get("barrier") in ("hedge", "wall", "retaining_wall"):
                kind = 0 if t["barrier"] == "hedge" else 1
                for (x1, z1), (x2, z2) in zip(pts, pts[1:]):
                    n = max(1, math.ceil(math.hypot(x2 - x1, z2 - z1) / 6))
                    for k in range(n):
                        ax, az = x1 + (x2 - x1) * k / n, z1 + (z2 - z1) * k / n
                        bx, bz = x1 + (x2 - x1) * (k + 1) / n, z1 + (z2 - z1) * (k + 1) / n
                        mx, mz = (ax + bx) / 2, (az + bz) / 2
                        if inside(mx, mz, 20) and 4.4 < road.dist(mx, mz) < 400:
                            lines.append([round(ax, 1), round(az, 1), round(bx, 1), round(bz, 1), kind])
        elif e["type"] == "relation" and (t.get("natural") == "wood" or t.get("landuse") == "forest"):
            for m in e.get("members", []):
                if m.get("type") == "way" and len(m.get("geometry") or []) >= 3:
                    (holes if m.get("role") == "inner" else woods).append(ring(m["geometry"]))
    return {"buildings": buildings, "trees": trees, "lines": lines, "woods": woods_mask(frame, woods, holes)}


def woods_mask(frame, woods, holes):
    """Woodland as one bit per terrain grid point (row 0 at the north edge), base64-encoded."""
    return _encode(_mask(frame, woods, holes))


def _mask(frame, fills, holes):
    """Polygons (local metres) as one byte per terrain grid point, row 0 at the north edge: 1 inside a fill, 0
    inside a hole (holes win)."""
    cells, size, half = frame.cells, frame.size, frame.half
    w = cells + 1
    mask = bytearray(w * w)

    def fill(poly, val):
        if poly[0] != poly[-1]:
            poly = poly + [poly[0]]
        zs = [p[1] for p in poly]
        top = max(0, math.ceil((min(zs) + half) / size * cells))
        bottom = min(cells, math.floor((max(zs) + half) / size * cells))
        for iz in range(top, bottom + 1):
            z = -half + iz * size / cells
            xs = sorted(
                x1 + (z - z1) / (z2 - z1) * (x2 - x1)
                for (x1, z1), (x2, z2) in zip(poly, poly[1:])
                if (z1 <= z < z2) or (z2 <= z < z1)
            )
            for a, b in zip(xs[::2], xs[1::2]):
                left = max(0, math.ceil((a + half) / size * cells))
                right = min(cells, math.floor((b + half) / size * cells))
                for ix in range(left, right + 1):
                    mask[iz * w + ix] = val

    for p in fills:
        fill(p, 1)
    for p in holes:
        fill(p, 0)
    return mask


def _encode(mask):
    bits = bytearray((len(mask) + 7) // 8)
    for i, v in enumerate(mask):
        if v:
            bits[i >> 3] |= 1 << (i & 7)
    return base64.b64encode(bytes(bits)).decode()


# --- Water


WATER_CLEAR = 8.0  # metres: no water this close to the road, whatever the map says (a quay, a causeway, a ford)


def water_query(south, west, north, east):
    box = f"({south:.6f},{west:.6f},{north:.6f},{east:.6f})"
    return f"""[out:json][timeout:180];
(
  way["natural"="water"]{box};
  way["waterway"="riverbank"]{box};
  way["landuse"="reservoir"]{box};
  relation["natural"="water"]{box};
  relation["waterway"="riverbank"]{box};
  relation["landuse"="reservoir"]{box};
);
out geom;"""


def _is_water(tags):
    return tags.get("natural") == "water" or tags.get("waterway") == "riverbank" or tags.get("landuse") == "reservoir"


def rings(ways):
    """Join ways (lists of points) end to end into closed rings. A multipolygon's outline is often drawn as many
    ways, each only part of the ring, in either direction. Pieces that never close are left out."""
    done, open_ = [], [list(w) for w in ways if len(w) >= 2]
    while open_:
        ring = open_.pop()
        while ring[0] != ring[-1]:
            for i, w in enumerate(open_):
                if w[0] == ring[-1]:
                    ring += w[1:]
                elif w[-1] == ring[-1]:
                    ring += w[-2::-1]
                elif w[-1] == ring[0]:
                    ring = w[:-1] + ring
                elif w[0] == ring[0]:
                    ring = w[:0:-1] + ring
                else:
                    continue
                open_.pop(i)
                break
            else:
                break  # nothing joins on: an unfinished ring (cut off by the query's box, or a mapping error)
        if ring[0] == ring[-1] and len(ring) >= 4:
            done.append(ring)
    return done


def water_mask(elements, frame, road_xz):
    """Lakes, rivers and reservoirs as one bit per terrain grid point, base64-encoded, and how many points are water.
    Islands (a multipolygon's inner rings) are left dry, and so is the road and WATER_CLEAR metres either side."""
    return area_mask(elements, frame, road_xz, _is_water, WATER_CLEAR)


def area_mask(elements, frame, road_xz, wanted, clear):
    """The ways and multipolygons whose tags `wanted` accepts, as one bit per terrain grid point, base64-encoded
    ("" if none), and how many points are set. Inner rings are left out, and so is the road and `clear` metres
    either side."""
    to_xy = frame.lonlat()

    def local(p):
        return frame.local(*to_xy.transform(p[1], p[0], direction="INVERSE"))

    def key(geom):
        return [(g["lat"], g["lon"]) for g in geom]

    fills, holes = [], []
    for e in elements:
        if not wanted(e.get("tags", {})):
            continue
        if e["type"] == "way" and len(e.get("geometry") or []) >= 4:
            g = key(e["geometry"])
            if g[0] == g[-1]:
                fills.append([local(p) for p in g])
        elif e["type"] == "relation":
            members = [m for m in e.get("members", []) if m.get("type") == "way" and m.get("geometry")]
            for role, out in (("outer", fills), ("inner", holes)):
                parts = [key(m["geometry"]) for m in members if (m.get("role") or "outer") == role]
                out.extend([local(p) for p in r] for r in rings(parts))
    mask = _mask(frame, fills, holes)
    _clear_road(mask, frame, road_xz, clear)
    n = sum(mask)
    return (_encode(mask) if n else ""), n


def _clear_road(mask, frame, road_xz, clear):
    """Set the grid points within `clear` metres of the road line (a closed loop) to 0."""
    cells, size, half = frame.cells, frame.size, frame.half
    w, step = cells + 1, size / cells
    pts = list(road_xz)
    for (x1, z1), (x2, z2) in zip(pts, pts[1:] + pts[:1]):
        dx, dz = x2 - x1, z2 - z1
        ll = dx * dx + dz * dz
        ix0 = max(0, math.floor((min(x1, x2) - clear + half) / step))
        ix1 = min(cells, math.ceil((max(x1, x2) + clear + half) / step))
        iz0 = max(0, math.floor((min(z1, z2) - clear + half) / step))
        iz1 = min(cells, math.ceil((max(z1, z2) + clear + half) / step))
        for iz in range(iz0, iz1 + 1):
            z = -half + iz * step
            for ix in range(ix0, ix1 + 1):
                x = -half + ix * step
                t = 0.0 if ll == 0 else max(0.0, min(1.0, ((x - x1) * dx + (z - z1) * dz) / ll))
                if (x - x1 - t * dx) ** 2 + (z - z1 - t * dz) ** 2 <= clear * clear:
                    mask[iz * w + ix] = 0


def water(frame, road_xz, cache_dir):
    """Fetch the OpenStreetMap water in a course's terrain square: the mask for scenery.json (empty if there is
    none) and how many grid points are water. A query of its own, so other scenery's cache is unchanged."""
    west, south, east, north = frame.bounds_lonlat()
    data = fetch(water_query(south, west, north, east), cache_dir)
    return water_mask(data.get("elements", []), frame, road_xz)


# --- Golf courses


GOLF_CLEAR = 6.0  # metres: the road and its verges stay as they are where it runs through a golf course
FAIRWAY = {"fairway", "green", "tee", "driving_range"}  # mown short and striped; the rest of a course is light rough


def golf_query(south, west, north, east):
    box = f"({south:.6f},{west:.6f},{north:.6f},{east:.6f})"
    return f"""[out:json][timeout:180];
(
  way["leisure"="golf_course"]{box};
  relation["leisure"="golf_course"]{box};
  way["golf"~"^(fairway|green|tee|driving_range)$"]{box};
);
out geom;"""


def _is_golf(tags):
    return tags.get("leisure") == "golf_course" or tags.get("golf") in FAIRWAY


def _is_fairway(tags):
    return tags.get("golf") in FAIRWAY


def golf(frame, road_xz, cache_dir):
    """Fetch the OpenStreetMap golf courses in a course's terrain square: the mask of the courses (with their
    fairways, greens, tees and driving ranges), the mask of those fairways and the rest alone, and how many grid
    points are golf. Masks are "" where there is none. A query of its own, so other scenery's cache is unchanged."""
    west, south, east, north = frame.bounds_lonlat()
    elements = fetch(golf_query(south, west, north, east), cache_dir).get("elements", [])
    course, n = area_mask(elements, frame, road_xz, _is_golf, GOLF_CLEAR)
    fairway, _ = area_mask(elements, frame, road_xz, _is_fairway, GOLF_CLEAR)
    return course, fairway, n


def bridge_query(south, west, north, east):
    box = f"({south:.6f},{west:.6f},{north:.6f},{east:.6f})"
    return f"""[out:json][timeout:180];
way["highway"]["bridge"]["bridge"!="no"]{box};
out geom;"""


def bridges(frame, cache_dir):
    """Road bridges in the terrain square, as lines in working coordinates: [[(x, y), ...], ...].

    A DTM is the bare ground, so it has no bridges in it: where a road crosses a valley on one, the DTM's heights
    dip into the valley. The build draws the road straight across instead (road.across_bridges).
    """
    west, south, east, north = frame.bounds_lonlat()
    data = fetch(bridge_query(south, west, north, east), cache_dir)
    to_xy = frame.lonlat()
    return [
        [to_xy.transform(p["lon"], p["lat"], direction="INVERSE") for p in e["geometry"]]
        for e in data.get("elements", [])
        if e.get("type") == "way" and len(e.get("geometry", [])) >= 2
    ]


def scenery(frame, road_xz, cache_dir):
    """Fetch and convert the OpenStreetMap scenery for a course. Returns it, and how current the map data was."""
    west, south, east, north = frame.bounds_lonlat()
    data = fetch(query(south, west, north, east), cache_dir)
    return convert(data.get("elements", []), frame, road_xz), data.get("osm3s", {}).get("timestamp_osm_base")


# --- Street signs


SIGN_CLASSES = {"trunk", "primary", "secondary", "tertiary"}  # streets that get a sign where the route crosses them
NAMED = "^(trunk|primary|secondary|tertiary|unclassified|residential|living_street|cycleway|path|pedestrian)(_link)?$"
SIGN_BEFORE = 8.0  # metres before the crossing, as a sign stands on the near corner
SIGN_ANGLE = math.radians(35)  # a street meeting the route more squarely than this is crossed, not followed
SIGN_APART = 50.0  # metres along the route: the two carriageways of one street are one crossing
SIGN_CORNER = 15.0  # metres along the route: one sign at a corner, where two streets cross the route together
ABBREVIATIONS = {
    "Street": "St", "Avenue": "Ave", "Drive": "Dr", "Road": "Rd", "Boulevard": "Blvd", "Place": "Pl",
    "Parkway": "Pkwy", "Terrace": "Ter", "Lane": "Ln", "Court": "Ct", "Circle": "Cir", "Highway": "Hwy",
    "Square": "Sq", "Northeast": "NE", "Northwest": "NW", "Southeast": "SE", "Southwest": "SW",
}  # fmt: skip


def street_query(south, west, north, east):
    box = f"({south:.6f},{west:.6f},{north:.6f},{east:.6f})"
    return f"""[out:json][timeout:180];
way["highway"~"{NAMED}"]["name"]{box};
out geom;"""


TRACK = (
    "Cycletrack",
    "Cycle Track",
    "Cycleway",
    "Bike Path",
    "Bike Lane",
    "Sidepath",
)  # beside a street, named after it


def short_name(name):
    """A street's name as a sign shows it: "Ohio Drive Southwest" is "Ohio Dr SW", and "1st Street NE Cycletrack"
    (a cycle track beside a street) is "1st St NE"."""
    for t in TRACK:
        if name.endswith(" " + t) and len(name) > len(t) + 1:
            name = name[: -len(t) - 1]
    return " ".join(ABBREVIATIONS.get(w, w) for w in name.split())


def _cross(p, q, a, b):
    """Where segment p-q crosses segment a-b, as (t along p-q, u along a-b), or None."""
    r = (q[0] - p[0], q[1] - p[1])
    s = (b[0] - a[0], b[1] - a[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-9:
        return None
    t = ((a[0] - p[0]) * s[1] - (a[1] - p[1]) * s[0]) / den
    u = ((a[0] - p[0]) * r[1] - (a[1] - p[1]) * r[0]) / den
    return (t, u) if 0 <= t <= 1 and 0 <= u <= 1 else None


def street_signs(elements, frame, road):
    """Where the drawn road (road.json's points, [x, y, z, kind?], a closed loop) crosses or meets a main street:
    [[metres along the road's points to the sign, the crossing street's angle to the road (radians), its name, the
    name of the street ridden (or "")], ...], in order along the road. Streets on bridges or in tunnels pass over or
    under (and so does the route, on a bridge or in a tunnel of its own), and a repeat of road already drawn (kind 2)
    has no signs of its own: the ride shows the first pass's to every pass by that corner."""
    to_xy = frame.lonlat()
    ways, ends = [], {}  # ends: each way end's node, and the ways ending or passing there
    for e in elements:
        tags, geom = e.get("tags", {}), e.get("geometry") or []
        if e.get("type") != "way" or len(geom) < 2 or not tags.get("name"):
            continue
        line = [frame.local(*to_xy.transform(g["lon"], g["lat"], direction="INVERSE")) for g in geom]
        over = tags.get("bridge", "no") != "no" or tags.get("tunnel", "no") != "no" or tags.get("layer", "0") != "0"
        main = tags.get("highway") in SIGN_CLASSES and not over
        keys = [(g["lat"], g["lon"]) for g in geom]
        ways.append((tags["name"], line, main, over, keys[0], keys[-1]))
        for k in keys:
            ends.setdefault(k, []).append((tags["name"], over))

    def free_end(key, name):
        """Does a street end here at a junction with another street at street level (where it meets the route), and
        not at the start of a bridge or tunnel, or where the same street carries on?"""
        others = list(ends.get(key, []))
        others.remove(next(o for o in others if o[0] == name))  # itself, once
        return bool(others) and not any(over or nm == name for nm, over in others)

    n = len(road)
    pts = [(p[0], p[2]) for p in road]
    along = [0.0]
    for k in range(n):
        along.append(along[-1] + math.dist(pts[k], pts[(k + 1) % n]))
    total = along[-1]
    drawn = [k for k in range(n) if (road[k][3:] or [0])[0] != 2 and (road[(k + 1) % n][3:] or [0])[0] != 2]
    cell, grid = 50.0, {}
    for k in drawn:
        a, b = pts[k], pts[(k + 1) % n]
        for gx in range(int(min(a[0], b[0]) // cell), int(max(a[0], b[0]) // cell) + 1):
            for gz in range(int(min(a[1], b[1]) // cell), int(max(a[1], b[1]) // cell) + 1):
                grid.setdefault((gx, gz), set()).add(k)

    def unit(a, b):
        d = math.dist(a, b) or 1.0
        return ((b[0] - a[0]) / d, (b[1] - a[1]) / d)

    def at_along(m):  # the point and direction of the road m metres along it
        m %= total
        k = max(0, min(n - 1, bisect.bisect_right(along, m) - 1))
        a, b = pts[k], pts[(k + 1) % n]
        f = (m - along[k]) / (along[k + 1] - along[k] or 1.0)
        return (a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f), unit(a, b)

    street_grid = {}
    for nm, line, _, over, _, _ in ways:
        for a, b in zip(line, line[1:]):
            for gx in range(int(min(a[0], b[0]) // cell), int(max(a[0], b[0]) // cell) + 1):
                for gz in range(int(min(a[1], b[1]) // cell), int(max(a[1], b[1]) // cell) + 1):
                    street_grid.setdefault((gx, gz), []).append((nm, a, b, over))

    def ridden(m):  # the named street alongside the road at m (a bridge or tunnel?): (name or "", on a bridge?)
        p, t = at_along(m)
        best, name, raised = 12.0, "", False
        gx, gz = int(p[0] // cell), int(p[1] // cell)
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                for nm, a, b, over in street_grid.get((gx + dx, gz + dz), ()):
                    u = unit(a, b)
                    if abs(u[0] * t[0] + u[1] * t[1]) < 0.85:
                        continue
                    ll = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 or 1.0
                    f = max(0.0, min(1.0, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / ll))
                    d = math.hypot(p[0] - a[0] - f * (b[0] - a[0]), p[1] - a[1] - f * (b[1] - a[1]))
                    if d < best:
                        best, name, raised = d, nm, over
        return name, raised

    found = []
    for name, line, main, _, first, last_node in ways:
        if not main:
            continue
        segs = list(zip(line, line[1:]))
        for j, (a, b) in enumerate(segs):
            u = unit(a, b)
            if j == 0 and free_end(first, name):  # a street that ends at the street ridden meets the route there:
                a = (a[0] - u[0] * 10, a[1] - u[1] * 10)  # reach a little past its end, as the route is offset
            if j == len(segs) - 1 and free_end(last_node, name):
                b = (b[0] + u[0] * 10, b[1] + u[1] * 10)
            near = set()
            for gx in range(int(min(a[0], b[0]) // cell), int(max(a[0], b[0]) // cell) + 1):
                for gz in range(int(min(a[1], b[1]) // cell), int(max(a[1], b[1]) // cell) + 1):
                    near |= grid.get((gx, gz), set())
            for k in near:
                p, q = pts[k], pts[(k + 1) % n]
                hit = _cross(p, q, a, b)
                if not hit:
                    continue
                t = unit(p, q)
                cos = t[0] * u[0] + t[1] * u[1]
                if abs(cos) > math.cos(SIGN_ANGLE):
                    continue  # running along the route, not across it
                found.append((along[k] + hit[0] * (along[k + 1] - along[k]), name, u))
    found.sort(key=lambda f: f[0])

    def same(x, y):  # one street: "M St" (a path beside it) is "M St NE"
        a, b = short_name(x).split(), short_name(y).split()
        return bool(a) and bool(b) and (a == b[: len(a)] or b == a[: len(b)])

    kept, last, corner = [], {}, -1e9
    for m, name, u in found:
        if name in last and m - last[name] < SIGN_APART:
            continue
        last[name] = m
        on, raised = ridden(m)
        if raised or m - corner < SIGN_CORNER:
            continue  # the route goes over or under it, or a corner that has its sign
        if same(ridden(m - 15)[0], name) or same(ridden(m + 15)[0], name):
            continue  # turning off it or onto it, or the same street's other carriageway
        corner = m
        before = ridden(m - 15)[0]
        _, t = at_along(m - SIGN_BEFORE)  # the road's direction at the pole, where the blade turns from
        angle = math.atan2(t[0] * u[1] - t[1] * u[0], t[0] * u[0] + t[1] * u[1])
        kept.append((m, name, angle, before))
    while len(kept) > 1:  # across the loop's end: the last crossing may be the first's corner or other carriageway
        (m0, n0, _, _), (m1, n1, _, _) = kept[0], kept[-1]
        gap = m0 + total - m1
        if gap < SIGN_CORNER or (n0 == n1 and gap < SIGN_APART):
            kept.pop()
        else:
            break
    signs = [
        [round((m - SIGN_BEFORE) % total, 1), round(a, 2), short_name(nm), short_name(on)] for m, nm, a, on in kept
    ]
    return sorted(signs)


def streets(frame, road, cache_dir):
    """Fetch the named streets in a course's terrain square and place the street signs (see street_signs)."""
    west, south, east, north = frame.bounds_lonlat()
    return street_signs(fetch(street_query(south, west, north, east), cache_dir).get("elements", []), frame, road)
