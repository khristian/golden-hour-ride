"""The builder's parts: GPX, route cleaning, coordinate systems, OpenStreetMap conversion, JSON layout."""

import base64
import json
import math
from pathlib import Path

import pytest
from conftest import UTM, square_route, write_gpx
from pyproj import CRS, Transformer

from tools.coursebuilder import BuildError, osm
from tools.coursebuilder.__main__ import _metres
from tools.coursebuilder.course import dumps
from tools.coursebuilder.frame import Frame, choose_crs, crs_name
from tools.coursebuilder.gpx import read_gpx
from tools.coursebuilder.osm import convert, rings, water_mask
from tools.coursebuilder.road import across_bridges, climb, smooth, steepest
from tools.coursebuilder.route import STEP, make_loop, remove_spurs

ROOT = Path(__file__).resolve().parents[2]


# --- GPX


def test_gpx_track_or_route(tmp_path):
    pts = square_route()
    track = read_gpx(write_gpx(tmp_path / "t.gpx", pts, "trk"))
    route = read_gpx(write_gpx(tmp_path / "r.gpx", pts, "rte"))
    assert len(track) == len(route) == len(pts)
    assert track == route


def test_gpx_without_points(tmp_path):
    (tmp_path / "empty.gpx").write_text('<gpx xmlns="http://www.topografix.com/GPX/1/1"><wpt lat="1" lon="2"/></gpx>')
    with pytest.raises(BuildError, match="no track or route"):
        read_gpx(tmp_path / "empty.gpx")
    (tmp_path / "bad.gpx").write_text("<gpx><trk>")
    with pytest.raises(BuildError, match="could not read"):
        read_gpx(tmp_path / "bad.gpx")


# --- route


def test_spur_is_removed():
    # east along a road, a 100 m detour north and back, then on east
    there = [(x, 0.0) for x in range(0, 200, 5)]
    spur = [(200.0, y) for y in range(0, 100, 5)] + [(200.0, y) for y in range(100, -1, -5)]
    on = [(x, 0.0) for x in range(205, 400, 5)]
    cleaned = remove_spurs(there + spur + on)
    assert max(y for _, y in cleaned) == 0


def test_loop_is_evenly_spaced_and_closed():
    line, gap = make_loop(square_route(side=600, step=37))
    assert gap < 1
    gaps = [math.dist(a, b) for a, b in zip(line, line[1:] + line[:1])]
    assert max(gaps) <= STEP + 1e-6 and len(line) == pytest.approx(2400 / STEP, abs=1)


def test_open_route():
    pts = square_route()[:-20]
    with pytest.raises(BuildError, match="400 m apart"):
        make_loop(pts)
    line, gap = make_loop(pts, close=True)
    assert gap == pytest.approx(400, abs=1)
    assert len(line) == pytest.approx(2400 / STEP, abs=1)


# --- road heights


def test_smoothing_wraps_round_the_loop():
    h = [10.0] * 100
    h[0] = 30.0  # a spike at the join
    s = smooth(h)
    assert max(s) == pytest.approx(10.0)  # the median removes it, even at the start of the list
    ramp = [math.sin(2 * math.pi * k / 100) * 20 for k in range(100)]
    assert climb(ramp) == pytest.approx(40, abs=0.5)
    up, down = steepest(ramp, 5)
    assert up == pytest.approx(-down, abs=0.01)


# --- coordinate systems


@pytest.mark.parametrize(
    "dtm, lon, lat, expect",
    [
        ("EPSG:27700", -2.07, 51.87, "EPSG:27700"),  # British National Grid at Cheltenham: true to scale, kept
        ("EPSG:4326", -2.07, 51.87, "EPSG:32630"),  # degrees: UTM instead
        ("EPSG:3979", -75.7, 45.4, "EPSG:32618"),  # Canada Atlas Lambert at Ottawa stretches 0.5 %: UTM instead
        ("EPSG:2950", -73.6, 45.5, "EPSG:2950"),  # Quebec MTM zone 8 at Montreal: kept
        ("EPSG:2193", 172.6, -43.5, "EPSG:2193"),  # New Zealand Transverse Mercator at Christchurch: kept
        (None, 7.4, 46.9, "EPSG:32632"),  # no system given: UTM
    ],
)
def test_working_crs(dtm, lon, lat, expect):
    assert crs_name(choose_crs(dtm and CRS.from_user_input(dtm), lon, lat)) == expect


def test_compound_crs_uses_its_horizontal_part():
    compound = CRS.from_user_input("EPSG:27700+5701")  # British National Grid + Newlyn heights
    assert crs_name(choose_crs(compound, -2.07, 51.87)) == "EPSG:27700"


# --- OpenStreetMap


def _square(lon0, lat0, d):
    return [{"lat": lat0 + dy, "lon": lon0 + dx} for dx, dy in ((0, 0), (d, 0), (d, d), (0, d), (0, 0))]


def test_osm_conversion():
    frame = Frame(CRS.from_user_input(UTM), 500_000, 5_700_000, 1000)
    to_ll = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)
    lon0, lat0 = to_ll.transform(500_000, 5_700_000)  # the square's centre
    road = [(x, 0.0) for x in range(-500, 501, 10)]  # local: a road east-west through the middle
    near = lat0 - 0.0003  # about 33 m south of the road (local z positive is south)
    elements = [
        {"type": "way", "tags": {"building": "house"}, "geometry": _square(lon0, near, 0.0001)},
        {"type": "way", "tags": {"building": "church"}, "geometry": _square(lon0 + 0.001, near, 0.0002)},
        {"type": "way", "tags": {"building": "house"}, "geometry": _square(lon0, lat0 - 0.00004, 0.00008)},  # on it
        {"type": "node", "tags": {"natural": "tree"}, "lat": near, "lon": lon0},
        {"type": "node", "tags": {"natural": "tree"}, "lat": lat0, "lon": lon0},  # in the road
        {"type": "way", "tags": {"barrier": "hedge"}, "geometry": [{"lat": near, "lon": lon0 - 0.001},
                                                                    {"lat": near, "lon": lon0 + 0.001}]},
        {"type": "way", "tags": {"natural": "wood"}, "geometry": _square(lon0 - 0.003, lat0 + 0.001, 0.002)},
    ]  # fmt: skip
    sc = convert(elements, frame, road)
    assert len(sc["buildings"]) == 2  # the one on the road is left out
    house, church = sorted(sc["buildings"], key=lambda b: b[5])
    assert house[5] == 5.6 and house[6] == 1 and church[5] == 13.0
    assert house[1] == pytest.approx(28, abs=3)  # local z: south of the road
    assert len(sc["trees"]) == 1
    assert len(sc["lines"]) >= 20 and all(line[4] == 0 for line in sc["lines"])  # ~140 m of hedge in 6 m pieces
    bits = base64.b64decode(sc["woods"])
    woods = sum(bin(b).count("1") for b in bits)
    assert woods == pytest.approx(140 * 220 / 100, rel=0.25)  # a wood about 140 m × 220 m, one bit per 10 m cell
    assert len(bits) == math.ceil(101**2 / 8)


def test_tall_buildings_are_kept_far_from_the_road():
    frame = Frame(CRS.from_user_input(UTM), 500_000, 5_700_000, 2000)
    to_ll = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)
    road = [(x, 0.0) for x in range(-100, 101, 10)]  # a short road in the middle
    lon, lat = to_ll.transform(500_850, 5_700_000)  # 750 m east of its end
    tall = {"type": "way", "tags": {"building": "office", "height": "40"}, "geometry": _square(lon, lat, 0.0002)}
    low = {"type": "way", "tags": {"building": "house"}, "geometry": _square(lon, lat - 0.001, 0.0001)}
    sc = convert([tall, low], frame, road)
    assert [b[5] for b in sc["buildings"]] == [40.0]  # the office tower shows over the horizon; the house wouldn't


def test_rings_join_ways_in_either_direction():
    a, b, c, d = (0, 0), (1, 0), (1, 1), (0, 1)
    assert rings([[a, b], [c, b], [c, d, a]]) == [[c, d, a, b, c]]  # three pieces, one of them backwards
    assert rings([[a, b, c]]) == []  # never closes


def test_water_mask():
    frame = Frame(CRS.from_user_input(UTM), 500_000, 5_700_000, 1000)
    to_ll = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)

    def ll(x, z):  # local metres (z positive south) to an Overpass point
        lon, lat = to_ll.transform(500_000 + x, 5_700_000 - z)
        return {"lat": lat, "lon": lon}

    road = [(x, 0.0) for x in range(-500, 501, 10)]  # east-west through the middle
    # a river 400 m wide south of the road, drawn as a multipolygon of two open ways, with a 100 m island
    north, south = [ll(x, 100) for x in range(-500, 501, 100)], [ll(x, 500) for x in range(500, -501, -100)]
    island = [ll(-50, 250), ll(50, 250), ll(50, 350), ll(-50, 350), ll(-50, 250)]
    river = {
        "type": "relation",
        "tags": {"natural": "water", "water": "river"},
        "members": [
            {"type": "way", "role": "outer", "geometry": north + [south[0]]},
            {"type": "way", "role": "outer", "geometry": south + [north[0]]},
            {"type": "way", "role": "inner", "geometry": island},
        ],
    }
    pond = {"type": "way", "tags": {"natural": "water"}, "geometry": [ll(-30, -25), ll(30, -25), ll(30, 25),
                                                                      ll(-30, 25), ll(-30, -25)]}  # fmt: skip
    mask, n = water_mask([river], frame, road)
    expected = 41 * 101 - 11 * 11  # rows z = 100..500 (41) across the square, less the island
    assert n == pytest.approx(expected, rel=0.05)
    bits = base64.b64decode(mask)

    def wet(x, z):
        i = round((z + 500) / 10) * 101 + round((x + 500) / 10)
        return bool(bits[i >> 3] >> (i & 7) & 1)

    assert wet(0, 200) and not wet(0, 300) and not wet(0, 50)  # the river, the island, the bank
    # a pond across the road: kept clear of the road and 8 m either side
    mask, n = water_mask([pond], frame, road)
    bits = base64.b64decode(mask)
    assert not wet(0, 0) and not wet(0, 5) and wet(0, 20) and wet(0, -20)
    assert water_mask([], frame, road) == ("", 0)


def test_golf_masks(monkeypatch):
    """A golf course is one mask, its fairways, greens, tees and driving ranges another; bunkers and the rest of the
    course are rough, and the road through it stays clear."""
    frame = Frame(CRS.from_user_input(UTM), 500_000, 5_700_000, 1000)
    to_ll = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)

    def way(tags, x0, z0, x1, z1):
        corners = [(x0, z0), (x1, z0), (x1, z1), (x0, z1), (x0, z0)]
        geom = [dict(zip(("lon", "lat"), to_ll.transform(500_000 + x, 5_700_000 - z))) for x, z in corners]
        return {"type": "way", "tags": tags, "geometry": geom}

    elements = [
        way({"leisure": "golf_course", "name": "Links"}, -300, -300, 300, 100),  # the road runs through it at z = 0
        way({"golf": "fairway"}, -200, -250, 200, -150),
        way({"golf": "green"}, 220, -250, 260, -210),
        way({"golf": "bunker"}, -100, -100, -60, -60),
    ]
    monkeypatch.setattr(osm, "fetch", lambda q, cache_dir: {"elements": elements})
    road = [(x, 0.0) for x in range(-500, 501, 10)]
    course, fairway, n = osm.golf(frame, road, "unused")
    assert n == pytest.approx(61 * 41 - 61 * 1, rel=0.05)  # the course, less the road's row
    c, f = base64.b64decode(course), base64.b64decode(fairway)

    def on(bits, x, z):
        i = round((z + 500) / 10) * 101 + round((x + 500) / 10)
        return bool(bits[i >> 3] >> (i & 7) & 1)

    assert on(c, 0, -50) and on(c, 0, -200) and not on(c, 0, 0) and not on(c, 0, -350)  # the course; the road; outside
    assert on(f, 0, -200) and on(f, 240, -230) and not on(f, 0, -50) and not on(f, -80, -80)  # fairway, green; rough
    monkeypatch.setattr(osm, "fetch", lambda q, cache_dir: {"elements": []})
    assert osm.golf(frame, road, "unused") == ("", "", 0)


def test_street_signs():
    """A sign where the drawn road crosses or meets a main street, with the street ridden: none for minor streets,
    bridges, streets running alongside, or road drawn by another pass."""
    frame = Frame(CRS.from_user_input(UTM), 500_000, 5_700_000, 1000)
    to_ll = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)

    def way(name, kind, *pts, **tags):
        geom = [dict(zip(("lon", "lat"), to_ll.transform(500_000 + x, 5_700_000 - z))) for x, z in pts]
        return {"type": "way", "tags": {"name": name, "highway": kind, **tags}, "geometry": geom}

    # a loop: east along z = 0, north, west along z = -200 (drawn by another pass in its middle), and back south
    road = [[x, 0, 0, 0] for x in range(-300, 300, 10)] + [[300, 0, z, 0] for z in range(0, -200, -10)]
    road += [[x, 0, -200, 2 if -100 <= x <= 100 else 0] for x in range(300, -300, -10)]
    road += [[-300, 0, z, 0] for z in range(-200, 0, 10)]
    elements = [
        way("Main Street", "primary", (0, 60), (0, -60)),
        way("Long Avenue Northeast", "primary", (-300, 6), (-150, 6), (300, 6)),  # alongside: the street ridden
        way("Side Road", "residential", (100, 30), (100, -30)),
        way("High Street", "primary", (200, 40), (200, -40), bridge="yes"),
        way("End Street", "secondary", (-150, 50), (-150, 6)),  # stops short of the road: meets it
        way("Hidden Way", "tertiary", (0, -150), (0, -250)),
        way("Dead End", "secondary", (-50, 40), (-50, 7)),  # stops short of the road, at no junction
        way("Rail Path", "cycleway", (210, -3), (260, -3), bridge="yes"),  # the route crosses Low Street on a bridge
        way("Low Street", "primary", (235, 30), (235, -30)),
        # turning onto a main street: the route's west side runs up Turn Street, which it turns onto from the south
        way("Turn Street", "primary", (-297, -60), (-297, -260)),  # crossed at the corner, then followed
        way("Short Cut", "tertiary", (-340, -100), (-260, -100)),  # crosses the route on Turn Street: a sign
    ]
    signs = osm.street_signs(elements, frame, road)
    assert [s[2:] for s in signs] == [["End St", "Long Ave NE"], ["Main St", "Long Ave NE"], ["Short Cut", "Turn St"]]
    assert [s[0] for s in signs[:2]] == pytest.approx([142, 292], abs=0.5)  # 8 m before each
    assert signs[1][1] == pytest.approx(-math.pi / 2, abs=0.02)  # Main Street crosses square to the road
    assert osm.short_name("1st Street Northeast Cycletrack") == "1st St NE"
    assert osm.short_name("Ohio Drive Southwest") == "Ohio Dr SW"


def test_landmark_footprints():
    """A landmark is the building whose outline holds its point (a way, or a multipolygon's outer ring), or else the
    nearest; its box gives the size and direction, and it covers the ordinary buildings on it."""
    from tools.coursebuilder import landmarks

    frame = Frame(CRS.from_user_input(UTM), 500_000, 5_700_000, 1000)
    to_ll = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)

    def ring(x0, z0, x1, z1):
        return [dict(zip(("lon", "lat"), to_ll.transform(500_000 + x, 5_700_000 - z)))
                for x, z in [(x0, z0), (x1, z0), (x1, z1), (x0, z1), (x0, z0)]]  # fmt: skip

    hall = {"type": "way", "tags": {"building": "yes", "height": "30"}, "geometry": ring(-60, -15, 60, 15)}
    shed = {"type": "way", "tags": {"building": "shed"}, "geometry": ring(25, 20, 31, 26)}  # nearer the point's centre
    temple = {"type": "relation", "tags": {"building": "yes"}, "members": [
        {"type": "way", "role": "outer", "geometry": ring(200, 200, 240, 240)},
        {"type": "way", "role": "inner", "geometry": ring(215, 215, 225, 225)},
    ]}  # fmt: skip
    lm = landmarks.make([shed, hall], frame, "Hall", (28, 10), "arches")
    assert (lm["w"], lm["d"], lm["h"]) == pytest.approx((120, 30, 30), abs=0.5)  # the hall holds the point
    assert lm["x"] == pytest.approx(0, abs=0.5) and lm["z"] == pytest.approx(0, abs=0.5)
    assert landmarks.make([hall], frame, "Hall", (0, 0), "box", 45)["h"] == 45  # a height given wins
    t = landmarks.make([temple], frame, "Temple", (220, 205), "dome")
    assert (t["w"], t["d"]) == pytest.approx((40, 40), abs=0.5) and t["x"] == pytest.approx(220, abs=0.5)
    assert landmarks.covers(lm, 50, 10) and not landmarks.covers(lm, 50, 30)
    place = landmarks.make([], frame, "Basin", (5, 6), "none")
    assert place == {"name": "Basin", "shape": "none", "x": 5, "z": 6} and not landmarks.covers(place, 5, 6)
    with pytest.raises(BuildError, match="no OpenStreetMap building"):
        landmarks.make([], frame, "Nothing", (0, 0), "box")


def test_landmarks_are_named_on_their_nearest_passes():
    """A landmark is named at the nearest approach of each pass that comes nearly as near as the nearest: not on the
    far side of a loop."""
    from tools.coursebuilder import landmarks

    # east along z = 50, back west along z = 300: the landmark at the origin is 50 m from one pass, 300 m from the other
    road = [(x, 50.0) for x in range(-3000, 3000, 10)] + [(x, 300.0) for x in range(3000, -3000, -10)]
    lm = {"name": "Hall"}
    assert [m["at"] for m in landmarks.banners(road, lm, (0, 0))] == pytest.approx([3000], abs=1)
    # from the middle, both passes are 125 m away: both are named
    assert len(landmarks.banners(road, lm, (0, 175))) == 2
    assert landmarks.banners(road, lm, (0, 2000)) == []  # too far from either
    # a compact loop, both ways within a kilometre all along: still two passes
    small = [(x, 50.0) for x in range(-400, 400, 10)] + [(x, 300.0) for x in range(400, -400, -10)]
    assert len(landmarks.banners(small, lm, (0, 175))) == 2


# --- JSON layout


@pytest.mark.parametrize("name", ["leckhampton/course.json", "valley/course.json", "index.json"])
def test_json_layout_matches_the_repository(name):
    """course.json and index.json come out laid out as Prettier leaves them, so the format check passes."""
    text = (ROOT / "courses" / name).read_text(encoding="utf-8")
    assert dumps(json.loads(text)) + "\n" == text


def test_whole_metres_stay_whole():
    assert _metres("850") == 850 and isinstance(_metres("850"), int)
    assert _metres("850.0") == 850 and isinstance(_metres("850.0"), int)
    assert _metres("12.5") == 12.5


def rectangle_loop(w=1000, h=200, step=5):
    """A loop round a rectangle, anticlockwise from the south-west corner, a point every `step` metres."""
    pts = [(x, 0.0) for x in range(0, w, step)] + [(float(w), y) for y in range(0, h, step)]
    pts += [(x, float(h)) for x in range(w, 0, -step)] + [(0.0, y) for y in range(h, 0, -step)]
    return [(float(x), float(y)) for x, y in pts]


def test_road_is_drawn_straight_across_a_bridge():
    line = rectangle_loop()
    # a valley under the road at x 490-530 on the south side: the bare-ground DTM dips 4 m there
    heights = [100.0 - (4.0 if y == 0 and 490 <= x <= 530 else 0.0) for x, y in line]
    out, crossed = across_bridges(line, heights, [[(485.0, 2.0), (535.0, 2.0)]])
    assert crossed == 1
    assert max(abs(h - 100.0) for h in out) < 1e-9


def test_road_under_a_bridge_or_beside_one_is_left_alone():
    line = rectangle_loop()
    heights = [100.0 + 0.01 * x for x, _ in line]
    across = [[(300.0, -20.0), (300.0, 20.0)]]  # another road crossing over ours
    beside = [[(600.0, 15.0), (700.0, 15.0)]]  # a bridge on a road 15 m away
    out, crossed = across_bridges(line, heights, across + beside)
    assert crossed == 0 and out == heights


def test_bridge_across_the_start_of_the_loop():
    line = rectangle_loop()
    k = line.index((500.0, 0.0))
    line = line[k:] + line[:k]  # the loop starts and ends at x 500, in the middle of the bridge
    heights = [100.0 - (3.0 if y == 0 and 490 <= x <= 510 else 0.0) for x, y in line]
    out, crossed = across_bridges(line, heights, [[(480.0, 0.0), (520.0, 0.0)]])
    assert crossed == 1
    assert max(abs(h - 100.0) for h in out) < 1e-9
