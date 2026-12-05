"""Building a course: route and DTM in, course folder out."""

import datetime
import hashlib
import math
import shlex
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import rasterio
from pyproj import CRS, Transformer

from . import BuildError, imagery, landmarks, osm
from .course import write, write_json
from .dtm import Dtm
from .frame import choose_crs, crs_name, square_around
from .gpx import read_gpx
from .markers import place
from .road import across_bridges, climb, smooth, steepest, surface_heights
from .route import SPUR, STEP, drop_repeats, folds_back, make_loop, make_out_and_back, make_shared, remove_spurs

ROAD_EVERY = 3  # keep every third 5 m point: the ride's road line has a point every 15 m
SPARSE = 150  # GPX points further apart than this on average are probably turns, not a track


@dataclass
class Options:
    id: str
    name: str
    route: str
    dtm: list
    heights_credit: str
    heights_licence: str
    heights_url: str | None = None
    short_name: str | None = None
    description: str | None = None
    start: float = 0
    scenery_style: str = "plain"
    buildings: bool = False
    street_signs: bool = False
    osm: bool = True
    margin: float = 1300
    close: bool = False
    shared_roads: bool = False
    sheep_above: float | None = None
    stooks_below: float | None = None
    smoke: list = field(default_factory=list)  # [(lat, lon), ...]
    bridges: list = field(default_factory=list)  # [((lat, lon), (lat, lon)), ...]: bridges OpenStreetMap misses
    markers: list = field(default_factory=list)  # [(title, lat, lon, laps or None), ...]: places shown on the way
    landmarks: list = field(default_factory=list)  # [(name, lat, lon, shape, height or None), ...]
    credits: list = field(default_factory=list)  # [{text, licence, url?}, ...]
    keep_route: bool = False
    imagery: list | None = None  # photos of the ground from above
    imagery_credit: str | None = None
    imagery_licence: str | None = None
    imagery_url: str | None = None
    courses_dir: str = "courses"
    cache_dir: str = "tools/.cache"


def shown(path):
    """A path as it may be published: relative to the folder the builder runs in, or just the file's name if it's
    outside it, so a home folder (and the user name in it) never ends up in a course."""
    p = Path(path).resolve()
    try:
        return p.relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return p.name


def _num(v):
    return str(int(v)) if float(v).is_integer() else str(v)


def command_line(o, route):
    """The build as a command line, made from the options, with the route at the given path."""
    a = ["python", "-m", "tools.coursebuilder", "build", "--id", o.id, "--name", o.name]
    if o.short_name:
        a += ["--short-name", o.short_name]
    if o.description:
        a += ["--description", o.description]
    a += ["--route", route, "--dtm", *(shown(p) for p in o.dtm)]
    a += ["--heights-credit", o.heights_credit, "--heights-licence", o.heights_licence]
    if o.heights_url:
        a += ["--heights-url", o.heights_url]
    for c in o.credits:
        a += ["--credit", "|".join([c["text"], c["licence"], *([c["url"]] if c.get("url") else [])])]
    if o.scenery_style != "plain":
        a += ["--scenery-style", o.scenery_style]
    if o.sheep_above is not None:
        a += ["--sheep-above", _num(o.sheep_above)]
    if o.stooks_below is not None:
        a += ["--stooks-below", _num(o.stooks_below)]
    for lat, lon in o.smoke:
        a += ["--smoke", f"{lat},{lon}"]
    for (la0, lo0), (la1, lo1) in o.bridges:
        a += ["--bridge", f"{la0},{lo0},{la1},{lo1}"]
    for title, lat, lon, laps in o.markers:
        a += ["--marker", "|".join([title, f"{lat},{lon}", *([str(laps)] if laps else [])])]
    for name, lat, lon, shape, height in o.landmarks:
        a += ["--landmark", "|".join([name, f"{lat},{lon}", shape, *([_num(height)] if height else [])])]
    if o.buildings:
        a.append("--buildings")
    if o.street_signs:
        a.append("--street-signs")
    if not o.osm:
        a.append("--no-osm")
    if o.margin != 1300:
        a += ["--margin", _num(o.margin)]
    if o.close:
        a.append("--close")
    if o.shared_roads:
        a.append("--shared-roads")
    if o.start:
        a += ["--start", _num(o.start)]
    if o.keep_route:
        a.append("--keep-route")
    if o.imagery:
        a += ["--imagery", *(shown(p) for p in o.imagery)]
        a += ["--imagery-credit", o.imagery_credit, "--imagery-licence", o.imagery_licence]
        if o.imagery_url:
            a += ["--imagery-url", o.imagery_url]
    return shlex.join(a)


def terrain_at(frame, grid, x, y):
    """The terrain grid's height at a point in working coordinates (bilinear)."""
    c, n = frame.cell, frame.cells
    fx = min(n - 1e-6, max(0.0, (x - (frame.cx - frame.half)) / c))
    fy = min(n - 1e-6, max(0.0, ((frame.cy + frame.half) - y) / c))
    ix, iy = int(fx), int(fy)
    u, v = fx - ix, fy - iy
    g = grid
    return float(
        (g[iy, ix] * (1 - u) + g[iy, ix + 1] * u) * (1 - v) + (g[iy + 1, ix] * (1 - u) + g[iy + 1, ix + 1] * u) * v
    )


def round5(v):
    return float(round(v / 5) * 5)


def build(o, log=print):
    """Build a course. Returns a summary of what was built; raises BuildError if the inputs won't do."""
    if o.imagery and not (o.imagery_credit and o.imagery_licence):
        raise BuildError("imagery needs a credit and a licence (--imagery-credit, --imagery-licence)")
    if o.street_signs and not o.osm:
        raise BuildError("--street-signs needs OpenStreetMap: leave out --no-osm")
    latlon = read_gpx(o.route)
    log(f"route: {len(latlon)} points from {o.route}")

    dtm = Dtm(o.dtm)
    try:
        lat = sum(p[0] for p in latlon) / len(latlon)
        lon = sum(p[1] for p in latlon) / len(latlon)
        crs = choose_crs(CRS.from_wkt(dtm.first_crs().to_wkt()), lon, lat)
        dtm.crs = crs.to_wkt()
        log(f"DTM: {len(dtm.sources)} files; working in {crs_name(crs)} ({crs.name})")
        dtm_files = sorted(Path(s.name).name for s in dtm.sources)

        to_xy = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
        raw = [to_xy.transform(lo, la) for la, lo in latlon]
        spacing = sum(math.dist(a, b) for a, b in zip(raw, raw[1:])) / max(1, len(raw) - 1)
        if spacing > SPARSE:
            log(
                f"warning: the GPX's points are {spacing:.0f} m apart on average, so the road is drawn straight "
                "between them: is it a list of turns (a route) rather than a track? Export the track if you can."
            )
        if o.shared_roads:
            if o.close:
                raise BuildError("--close can't be used with --shared-roads: the route must finish where it started")
            # a short dead end ridden in and out goes first: its legs would be taken for a road ridden both ways
            pts = drop_repeats(remove_spurs(drop_repeats(raw), look=SPUR))
            if folds_back(pts):  # out and back: turning circles at each end, at the real turnaround (not clipped)
                line, kind, level, dense = make_out_and_back(raw)
            else:
                line, kind, level, dense = make_shared(pts)
            log(
                f"shared roads: {kind.count(1) * STEP / 1000:.1f} km in lanes (ridden both ways), "
                f"{kind.count(2) * STEP / 1000:.1f} km ridden again (drawn once)"
            )
        else:
            line, gap = make_loop(raw, close=o.close)
            kind, level, dense = [0] * len(line), [(-1, 0.0)] * len(line), [False] * len(line)
            if gap > STEP:
                log(f"the route's ends were {gap:.0f} m apart; joined")
        frame = square_around(line, crs, o.margin)
        log(f"loop: {len(line) * STEP / 1000:.2f} km; terrain {frame.size} m square, {frame.cells} cells")

        dtm.load_fine(line)
        heights = surface_heights(line, dtm.fine)
        grid, filled = dtm.terrain(frame)
        if filled:
            log(f"terrain: filled {filled} grid points that had no data")
        missing = [k for k, h in enumerate(heights) if h is None]
        if len(missing) == len(heights):
            raise BuildError("the DTM files don't cover the road at all: are they the right area?")
        for k in missing:  # no fine data here (a gap, or water): use the terrain grid
            heights[k] = terrain_at(frame, grid, *line[k])
        if missing:
            log(f"road: {len(missing)} of {len(heights)} points had no fine heights and use the 10 m terrain")
    finally:
        dtm.close()

    if o.osm:
        heights, crossed = across_bridges(line, heights, osm.bridges(frame, o.cache_dir))
        if crossed:
            log(f"road: drawn straight across {crossed} bridge{'s' if crossed > 1 else ''} (from OpenStreetMap)")
    if o.bridges:  # bridges given on the command line: a line drawn along the route itself, so matched closely
        given = [[to_xy.transform(lo, la) for la, lo in ends] for ends in o.bridges]
        heights, crossed = across_bridges(line, heights, given, near=15)
        log(f"road: drawn straight across {crossed} given bridge{'s' if crossed != 1 else ''} (--bridge)")
        if crossed < len(given):
            raise BuildError("a --bridge isn't along the route: give two points on the route's line, either end of it")
    heights = smooth(heights)
    for k, (j, w) in enumerate(level):  # a road ridden again is as high as the first time, from lane to lane
        if j >= 0:
            heights[k] += (heights[j] - heights[k]) * w
    up, down = steepest(heights, STEP)
    log(
        f"road: {min(heights):.1f} to {max(heights):.1f} m; climbing {climb(heights):.0f} m; "
        f"steepest {up:.1f}% up, {down:.1f}% down"
    )

    road = []
    for k in range(len(line)):
        own = level[k][0] if level[k][1] >= 1 else k  # a later pass keeps the points the first keeps: the same curve
        if own % ROAD_EVERY and not dense[k]:  # and every point round a turning circle, so the curve can follow it
            continue
        x, z = frame.local(*line[k])
        road.append([round(x, 2), round(heights[k], 2), round(z, 2)] + ([kind[k]] if o.shared_roads else []))

    credits = [{"text": o.heights_credit, "licence": o.heights_licence}]
    if o.heights_url:
        credits[0]["url"] = o.heights_url
    credits += o.credits
    if o.imagery:
        credits.append(
            {
                "text": o.imagery_credit,
                "licence": o.imagery_licence,
                **({"url": o.imagery_url} if o.imagery_url else {}),
            }
        )

    course = {
        "format": 1,
        "id": o.id,
        "name": o.name,
        **({"shortName": o.short_name} if o.short_name else {}),
        **({"description": o.description} if o.description else {}),
        "kind": "survey",
        "loop": True,
        "start": o.start,
        "origin": {"crs": crs_name(crs), "x": frame.cx, "y": frame.cy},
        "terrain": {"file": "terrain.bin", "size": frame.size, "cells": frame.cells},
        "road": "road.json",
    }
    marks = []
    road_xz = [(p[0], p[2]) for p in road]
    if o.markers:
        marks += [
            m
            for title, lat, lon, laps in o.markers
            for m in place(road_xz, title, frame.local(*to_xy.transform(lon, lat)), laps)
        ]
    sights = []
    if o.landmarks:
        sights, named = landmarks.fetch_all(o.landmarks, frame, road_xz, o.cache_dir)
        marks += named
        log("landmarks: " + ", ".join(f"{lm['name']} ({lm['shape']})" for lm in sights))
    if marks:
        course["markers"] = sorted(marks, key=lambda m: m["at"])
        log(
            "markers: "
            + "; ".join(
                f"{m['title']}{' (' + m['detail'] + ')' if 'detail' in m else ''} at {m['at']:.0f} m"
                for m in course["markers"]
            )
        )
    folder = Path(o.courses_dir) / o.id
    if o.imagery:
        course["imagery"] = imagery.bake(o.imagery, frame, folder, log)
    elif (folder / imagery.FILE).exists():
        (folder / imagery.FILE).unlink()  # an earlier build's photo: this course no longer has one
        log(f"removed the earlier {shown(folder / imagery.FILE)} (built without --imagery)")

    scenery = osm_as_of = None
    options = {}
    if o.scenery_style == "pastoral-1800s":
        options["sheepAbove"] = o.sheep_above if o.sheep_above is not None else round5(np.percentile(heights, 65))
        options["stooksBelow"] = o.stooks_below if o.stooks_below is not None else round5(np.percentile(heights, 35))
    if o.buildings:
        options["buildings"] = True
    if o.smoke:
        options["smoke"] = [[round(v, 1) for v in frame.local(*to_xy.transform(lo, la))] for la, lo in o.smoke]
    if o.osm:
        log("scenery: fetching OpenStreetMap features (cached after the first time)")
        road_xz = [(p[0], p[2]) for p in road]
        scenery, osm_as_of = osm.scenery(frame, road_xz, o.cache_dir)
        log(
            f"scenery: {len(scenery['buildings'])} buildings, {len(scenery['trees'])} single trees, "
            f"{len(scenery['lines'])} hedge and wall pieces"
        )
        water, wet = osm.water(frame, road_xz, o.cache_dir)
        if wet:
            scenery["water"] = water
            log(f"scenery: water over {wet * (frame.size / frame.cells) ** 2 / 1e6:.2f} km²")
        if o.street_signs:
            scenery["signs"] = osm.streets(frame, road, o.cache_dir)
            log(f"scenery: {len(scenery['signs'])} street signs")
        golf, fairway, greens = osm.golf(frame, road_xz, o.cache_dir)
        credits.append(dict(osm.CREDIT))
        if greens:
            scenery["golf"], scenery["fairway"] = golf, fairway
            credits[-1]["text"] = osm.GOLF_CREDIT
            log(f"scenery: golf courses over {greens * (frame.size / frame.cells) ** 2 / 1e6:.2f} km²")
    if sights:  # the landmarks, in place of the ordinary buildings on their footprints
        scenery = scenery if scenery is not None else {}
        scenery["landmarks"] = sights
        scenery["buildings"] = [
            b for b in scenery.get("buildings", []) if not any(landmarks.covers(lm, b[0], b[1]) for lm in sights)
        ]
        if not any(c.get("url") == osm.CREDIT["url"] for c in credits):  # (built with --no-osm)
            credits.append({**osm.CREDIT, "text": "Landmarks © OpenStreetMap contributors."})
    if scenery is not None or o.scenery_style != "plain" or options:
        course["scenery"] = {
            **({"file": "scenery.json"} if scenery is not None else {}),
            "style": o.scenery_style,
            "options": options,
        }
    course["credits"] = credits

    problems = write(o.courses_dir, course, grid, road, scenery)
    if problems:
        raise BuildError("the course was written but doesn't validate: " + "; ".join(problems))
    write_provenance(o, folder, crs_name(crs), dtm_files, osm_as_of, log)
    km = sum(math.dist((a[0], a[2]), (b[0], b[2])) for a, b in zip(road, road[1:] + road[:1])) / 1000
    log(f"wrote {o.courses_dir}/{o.id}/: {km:.1f} km")
    return {"course": course, "road": road, "heights": heights, "line": line, "frame": frame}


def imagery_file(path):
    """A photo as build.json records it: its name, and the scenes it was made from if the fetch noted them."""
    entry = {"file": Path(path).name}
    with rasterio.open(path) as src:  # (bake has read it already)
        scenes = src.tags().get("scenes")
    if scenes:
        entry["scenes"] = scenes.split()
    return entry


def write_provenance(o, folder, working_crs, dtm_files, osm_as_of, log=print):
    """build.json: where the course came from and how to build it again. The app doesn't read it. With keep_route,
    the GPX is copied in as route.gpx and the recorded command uses the copy."""
    kept = folder / "route.gpx"
    digest = hashlib.sha256(Path(o.route).read_bytes()).hexdigest()
    in_course = kept.exists() and kept.samefile(o.route)  # rebuilding from the course's own copy
    if o.keep_route and not in_course:
        shutil.copyfile(o.route, kept)
    elif not o.keep_route and kept.exists() and not in_course:
        kept.unlink()  # an earlier build's copy: build.json would no longer describe it
        log(f"removed the earlier {shown(kept)} (pass --keep-route to keep the route with the course)")
    has_copy = o.keep_route or in_course
    route = shown(kept) if has_copy else shown(o.route)
    info = {
        "builtWith": "tools/coursebuilder",
        "date": datetime.date.today().isoformat(),
        "command": command_line(o, route),
        "route": {
            "file": Path(route).name,
            "sha256": digest,
            "kept": has_copy,
        },
        "dtm": {"workingCrs": working_crs, "files": dtm_files},
        **({"openStreetMap": {"dataAsOf": osm_as_of}} if osm_as_of else {}),
        **({"imagery": {"files": [imagery_file(p) for p in o.imagery]}} if o.imagery else {}),
    }
    write_json(folder / "build.json", info)
