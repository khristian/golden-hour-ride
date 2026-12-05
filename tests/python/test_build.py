"""Building courses from synthetic DTMs, where the right answer is known."""

import hashlib
import json
import shlex
from pathlib import Path

import numpy as np
import pytest
from conftest import E0, N0, UTM, plane, square_route, write_dtm, write_gpx
from pyproj import Transformer

from tools.coursebuilder import BuildError
from tools.coursebuilder.build import build
from tools.coursebuilder.validate import validate_folder

# A 1400 m square of DTM around the loop, which with a 200 m margin needs a 1000 m terrain square.
WEST, NORTH, SPAN = E0 - 700, N0 + 700, 1400


def read_course(courses, id="test-loop"):
    folder = Path(courses) / id
    course = json.loads((folder / "course.json").read_text())
    road = json.loads((folder / "road.json").read_text())
    t = course["terrain"]
    q = np.frombuffer((folder / "terrain.bin").read_bytes(), dtype="<u2").reshape(t["cells"] + 1, t["cells"] + 1)
    terrain = t["min"] + q / 65535 * (t["max"] - t["min"])
    return course, road, terrain


def world(course, x, z):
    return course["origin"]["x"] + x, course["origin"]["y"] - z


def check_against_plane(course, road, terrain, road_tol, terrain_tol):
    errs = [abs(y - plane(*world(course, x, z))) for x, y, z in road]
    assert max(errs) < road_tol, f"road heights off the plane by up to {max(errs):.3f} m"
    t, half = course["terrain"], course["terrain"]["size"] / 2
    n = np.arange(t["cells"] + 1) * (t["size"] / t["cells"])
    e_grid, n_grid = np.meshgrid(course["origin"]["x"] - half + n, course["origin"]["y"] + half - n)
    diff = np.abs(terrain - plane(e_grid, n_grid))
    assert diff.max() < terrain_tol, f"terrain off the plane by up to {diff.max():.3f} m"


def test_tilted_plane(options):
    o = options()
    write_dtm(Path(o.dtm[0]) / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    result = build(o, log=lambda *_: None)
    course, road, terrain = read_course(o.courses_dir)

    assert course["origin"]["crs"] == UTM  # the DTM's own system: projected, and true to scale here
    assert course["terrain"]["size"] == 1000 and course["terrain"]["cells"] == 100
    assert course["credits"] == [{"text": "Heights: a test plane", "licence": "CC0-1.0"}]
    assert "scenery" not in course  # plain, without OpenStreetMap
    # Straight sides are exact (see the grade below); the smoothing rounds off the square's corners a little.
    check_against_plane(course, road, terrain, road_tol=0.3, terrain_tol=0.01)

    # Along the south side, heading east, the road climbs at the plane's 3 %.
    h, line = result["heights"], result["line"]
    k = 30  # 150 m from the south-west corner
    grade = (h[k + 4] - h[k]) / (line[k + 4][0] - line[k][0])
    assert grade == pytest.approx(0.03, abs=1e-6)

    index = json.loads((Path(o.courses_dir) / "index.json").read_text())
    assert index == [{"id": "test-loop", "name": "Test loop", "lengthKm": 2.4, "climbM": 24}]
    assert validate_folder(Path(o.courses_dir) / "test-loop", index) == []


def test_hole_is_filled(options):
    o = options()
    hole = (E0 + 450, N0 + 450, E0 + 520, N0 + 520)  # 70 m across, outside the loop
    write_dtm(Path(o.dtm[0]) / "holey.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2, hole=hole)
    messages = []
    build(o, log=messages.append)
    course, road, terrain = read_course(o.courses_dir)
    assert any("filled" in m for m in messages)
    # Filled by interpolating from the edges: on a 3 % slope, within about a metre of the plane across a 70 m hole.
    check_against_plane(course, road, terrain, road_tol=0.3, terrain_tol=1.5)


def test_files_in_different_coordinate_systems(options, tmp_path):
    """The west half in latitude and longitude, the east half in UTM: mosaicked, and UTM chosen to work in."""
    o = options()
    # Geographic first: it can't be worked in (degrees), so the builder falls back to the route's UTM zone.
    write_dtm(Path(o.dtm[0]) / "a-west.tif", "EPSG:4326", -3.012, 51.465, 0.00002, 650, 1350)
    write_dtm(Path(o.dtm[0]) / "b-east.tif", UTM, E0 - 20, NORTH, 2, 370, SPAN // 2)
    build(o, log=lambda *_: None)
    course, road, terrain = read_course(o.courses_dir)
    assert course["origin"]["crs"] == UTM
    check_against_plane(course, road, terrain, road_tol=0.3, terrain_tol=0.1)


def test_finest_file_wins_where_files_overlap(options):
    o = options()
    write_dtm(
        Path(o.dtm[0]) / "coarse.tif",
        UTM,
        WEST,
        NORTH,
        10,
        SPAN // 10,
        SPAN // 10,
        height_at=lambda e, n: plane(e, n) + 50,
    )
    write_dtm(Path(o.dtm[0]) / "fine.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    build(o, log=lambda *_: None)
    course, road, terrain = read_course(o.courses_dir)
    check_against_plane(course, road, terrain, road_tol=0.3, terrain_tol=0.01)


def test_dtm_that_misses_part_of_the_square(options):
    o = options()
    write_dtm(Path(o.dtm[0]) / "half.tif", UTM, WEST, NORTH, 2, 500, SPAN // 2)  # only the western 1000 m
    with pytest.raises(BuildError, match=r"has no DTM data: between latitude .* longitude"):
        build(o, log=lambda *_: None)


def test_dtm_somewhere_else(options):
    o = options()
    write_dtm(Path(o.dtm[0]) / "far.tif", UTM, WEST + 50_000, NORTH, 10, 140, 140)
    with pytest.raises(BuildError, match="don't cover"):
        build(o, log=lambda *_: None)


def test_open_route_is_refused_unless_closed(options, tmp_path):
    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    open_route = write_gpx(tmp_path / "open.gpx", square_route()[:-20])  # stops 400 m short
    with pytest.raises(BuildError, match="--close"):
        build(options(route=str(open_route)), log=lambda *_: None)
    build(options(route=str(open_route), close=True), log=lambda *_: None)


def test_pastoral_options(options, tmp_path):
    lon, lat = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True).transform(E0 + 100, N0 - 50)
    o = options(scenery_style="pastoral-1800s", smoke=[(lat, lon)], short_name="Test")
    write_dtm(Path(o.dtm[0]) / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    build(o, log=lambda *_: None)
    course, _, _ = read_course(o.courses_dir)
    opts = course["scenery"]["options"]
    assert course["scenery"]["style"] == "pastoral-1800s" and "file" not in course["scenery"]
    assert opts["sheepAbove"] > opts["stooksBelow"] and opts["sheepAbove"] % 5 == 0
    assert opts["smoke"][0] == pytest.approx([100, 50], abs=0.1)  # local x east, z south
    assert course["shortName"] == "Test"


def test_rebuild_replaces_index_entry(options):
    o = options()
    write_dtm(Path(o.dtm[0]) / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    index_path = Path(o.courses_dir) / "index.json"
    index_path.parent.mkdir()
    index_path.write_text('[{"id": "valley", "name": "The valley", "lengthKm": 3.3, "climbM": 70}]')
    build(o, log=lambda *_: None)
    build(options(name="Renamed"), log=lambda *_: None)
    index = json.loads(index_path.read_text())
    assert [e["id"] for e in index] == ["valley", "test-loop"]
    assert index[1]["name"] == "Renamed"


def test_build_json_records_the_sources(options, tmp_path, monkeypatch):
    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    monkeypatch.chdir(tmp_path)  # paths in build.json are relative to here
    o = options(start=100, sheep_above=175.0, scenery_style="pastoral-1800s")
    build(o, log=lambda *_: None)
    folder = tmp_path / "courses" / "test-loop"
    info = json.loads((folder / "build.json").read_text())
    assert info["builtWith"] == "tools/coursebuilder"
    assert info["route"] == {
        "file": "route.gpx",
        "sha256": hashlib.sha256(Path(o.route).read_bytes()).hexdigest(),
        "kept": False,
    }
    assert info["dtm"] == {"workingCrs": "EPSG:32630", "files": ["plane.tif"]}
    assert "openStreetMap" not in info  # built without it
    cmd = shlex.split(info["command"])
    assert cmd[:4] == ["python", "-m", "tools.coursebuilder", "build"]
    assert cmd[cmd.index("--route") + 1] == "route.gpx"
    assert cmd[cmd.index("--dtm") + 1] == "dtm"
    assert cmd[cmd.index("--name") + 1] == "Test loop"
    assert cmd[cmd.index("--start") + 1] == "100" and cmd[cmd.index("--sheep-above") + 1] == "175"
    assert "--no-osm" in cmd and "--keep-route" not in cmd
    assert not (folder / "route.gpx").exists()


def test_paths_outside_the_working_folder_become_bare_names(options, tmp_path, monkeypatch):
    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere")
    build(options(), log=lambda *_: None)
    info = json.loads((tmp_path / "courses" / "test-loop" / "build.json").read_text())
    cmd = shlex.split(info["command"])
    assert cmd[cmd.index("--route") + 1] == "route.gpx"
    assert str(tmp_path) not in info["command"]


def test_keep_route_copies_the_gpx_and_rebuilds_from_it(options, tmp_path, monkeypatch):
    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    monkeypatch.chdir(tmp_path)
    o = options(keep_route=True)
    build(o, log=lambda *_: None)
    folder = tmp_path / "courses" / "test-loop"
    assert (folder / "route.gpx").read_bytes() == Path(o.route).read_bytes()
    info = json.loads((folder / "build.json").read_text())
    cmd = shlex.split(info["command"])
    assert cmd[cmd.index("--route") + 1] == "courses/test-loop/route.gpx" and "--keep-route" in cmd
    assert info["route"]["kept"] is True

    # rebuilding from the course's own copy, with or without --keep-route, keeps it
    build(options(route=str(folder / "route.gpx")), log=lambda *_: None)
    assert (folder / "route.gpx").exists()
    assert json.loads((folder / "build.json").read_text())["route"]["kept"] is True

    # rebuilding from another GPX without --keep-route removes the old copy
    build(options(), log=lambda *_: None)
    assert not (folder / "route.gpx").exists()


def test_sparse_gpx_gets_a_warning(options, tmp_path):
    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    sparse = write_gpx(tmp_path / "turns.gpx", square_route(step=300))  # a point every 300 m: corners and middles
    logged = []
    build(options(route=str(sparse)), log=logged.append)
    assert any(line.startswith("warning: the GPX's points are") for line in logged)
    logged.clear()
    build(options(), log=logged.append)
    assert not any(line.startswith("warning") for line in logged)


def _out_and_back(e=E0, n=N0, length=500.0, step=10.0):
    """An L-shaped road: 300 m east, then north, and back the same way."""
    out = [(e - 250 + x, n - 150) for x in np.arange(0, 300, step)]
    out += [(e + 50, n - 150 + y) for y in np.arange(0, length - 300 + step, step)]
    return out + out[-2::-1]


def test_out_and_back(options, tmp_path):
    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    route = write_gpx(tmp_path / "oab.gpx", _out_and_back())
    with pytest.raises(BuildError, match="--shared-roads"):  # as a plain loop it would draw the road on itself
        build(options(route=str(route)), log=lambda *_: None)
    result = build(options(route=str(route), shared_roads=True), log=lambda *_: None)
    course, road, terrain = read_course(options().courses_dir)
    line = result["line"]
    loop = sum(np.hypot(a[0] - b[0], a[1] - b[1]) for a, b in zip(line, line[1:] + line[:1]))
    assert 1000 < loop < 1120  # twice the 500 m road, plus two turning circles
    assert {p[3] for p in road} == {1}  # one lane each way, and round the turning circles (a ring round an island)
    # out along the south side in the right-hand lane (south of the road), back in the other, 3.5 m apart
    xs = [(x, z) for x, _, z, _ in road if abs(x - (E0 - 100 - course["origin"]["x"])) < 8]
    assert len(xs) >= 2 and abs(abs(xs[0][1] - xs[-1][1]) - 3.5) < 0.3
    check_against_plane(course, [p[:3] for p in road], terrain, road_tol=0.3, terrain_tol=0.01)
    command = json.loads((Path(options().courses_dir) / "test-loop" / "build.json").read_text())["command"]
    assert "--shared-roads" in command


def test_shared_roads_on_a_plain_loop_change_nothing(options, tmp_path):
    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    build(options(shared_roads=True), log=lambda *_: None)
    course, road, terrain = read_course(options().courses_dir)
    assert {p[3] for p in road} == {0}
    check_against_plane(course, [p[:3] for p in road], terrain, road_tol=0.3, terrain_tol=0.01)


def test_two_laps_draw_the_road_once(options, tmp_path):
    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    lap = square_route()
    wobble = [(x + 3, y - 2) for x, y in lap]  # the second lap a few metres off, as GPS is
    route = write_gpx(tmp_path / "laps.gpx", lap[:-1] + wobble)
    build(options(route=str(route), shared_roads=True), log=lambda *_: None)
    _, road, _ = read_course(options().courses_dir)
    kinds = [p[3] for p in road]
    assert kinds.count(2) > len(road) * 0.35  # most of the second lap isn't drawn again
    hidden = [p for p in road if p[3] == 2]
    first = [q for q in road if q[3] == 0]
    exact = 0
    for x, y, z, _ in hidden:  # each repeat lies on the first lap (exactly, but where it eases onto it), at its height
        exact += min(np.hypot(x - q[0], z - q[2]) for q in first) < 1e-6
        d, h = min(_to_segment((x, z), a, b) for a, b in zip(first, first[1:] + first[:1]))
        assert d < 2 and abs(y - h) < 0.05
    assert exact > len(hidden) * 0.9


def test_lap_joins_draw_no_road_on_road(options, tmp_path):
    """Where the laps join, and where a lap is still easing onto the first, points already on its road are hidden, so
    no road (with its verges and grass) is drawn on top of another. Where the road in leaves the loop, the roads are
    a few metres apart: that's a junction, and the ride keeps grass and verges off the other road there."""
    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    lap = square_route()
    x0, y0 = lap[0]
    road_in = [(x0 - 200 + 20 * k, y0 - 0.5) for k in range(10)]  # ridden in from the west, and back out at the end
    laps = lap[:-1] + [(x + 1.2, y - 0.8) for x, y in lap[:-1]] + [(x - 0.9, y + 1.1) for x, y in lap]
    route = road_in + laps + [(x, y + 7) for x, y in road_in[::-1]]
    build(options(route=str(write_gpx(tmp_path / "laps.gpx", route)), shared_roads=True), log=lambda *_: None)
    _, road, _ = read_course(options().courses_dir)
    # how far along the drawn road (a hidden lap adds nothing: the road drawn either side of it is continuous)
    steps = [np.hypot(b[0] - a[0], b[2] - a[2]) * (a[3] != 2 or b[3] != 2) for a, b in zip(road, road[1:])]
    along = np.concatenate([[0], np.cumsum(steps)])
    total = along[-1]
    drawn = [k for k, p in enumerate(road) if p[3] != 2 and k + 1 < len(road)]
    for k, p in enumerate(road):
        if p[3] != 0:
            continue
        for j in drawn:
            apart = abs(along[j] - along[k])
            if min(apart, total - apart) > 300:  # another stretch of road, not this one
                d, _ = _to_segment((p[0], p[2]), road[j], road[j + 1])
                assert d > 1.75, f"road drawn {d:.1f} m from another stretch at {along[k]:.0f} m"


def _to_segment(p, a, b):
    """Distance across from p to the segment a-b (road points [x, y, z, ...]), and the height there."""
    ax, az, bx, bz = a[0], a[2], b[0], b[2]
    L2 = (bx - ax) ** 2 + (bz - az) ** 2 or 1
    t = min(1, max(0, ((p[0] - ax) * (bx - ax) + (p[1] - az) * (bz - az)) / L2))
    return np.hypot(p[0] - ax - t * (bx - ax), p[1] - az - t * (bz - az)), a[1] + t * (b[1] - a[1])


def test_shared_roads_drop_short_spurs(options, tmp_path):
    """A short dead end ridden into and out of on each lap (a detour, or GPS wandering at a stop) isn't drawn: its
    two legs would be taken for a road ridden both ways, and the lanes would cross."""
    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    lap = square_route()[:-1]
    k = len(lap) // 8  # halfway along the south side
    x, y = lap[k]
    spur = [(x, y - d) for d in (10, 20, 30, 40, 50, 60, 50, 40, 30, 20, 10)]  # 60 m south and back
    one = lap[: k + 1] + spur + lap[k:]
    route = write_gpx(tmp_path / "spur.gpx", one + [(px + 2, py - 1) for px, py in one] + [one[0]])
    build(options(route=str(route), shared_roads=True), log=lambda *_: None)
    course, road, _ = read_course(options().courses_dir)
    assert {p[3] for p in road} == {0, 2}  # the first lap, and the second on it: no lanes
    assert min(world(course, x, z)[1] for x, _, z, _ in road) > N0 - 310  # and no spur


def _ditch(e, n):
    """The plane, with an 8 m deep ditch 50 m wide running north to south through the middle of the loop."""
    return plane(e, n) - np.where(np.abs(e - E0) < 25, 8.0, 0.0)


def test_a_bridge_given_on_the_command_line(options, tmp_path):
    write_dtm(tmp_path / "dtm" / "ditch.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2, height_at=_ditch)
    to_ll = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)
    lon0, lat0 = to_ll.transform(E0 - 60, N0 - 300)  # across the ditch on the south side only
    lon1, lat1 = to_ll.transform(E0 + 60, N0 - 300)
    logs = []
    build(options(bridges=[((lat0, lon0), (lat1, lon1))]), log=logs.append)
    assert "road: drawn straight across 1 given bridge (--bridge)" in logs
    course, road, _ = read_course(options().courses_dir)
    south = [(world(course, x, z), y) for x, y, z in road if abs(world(course, x, z)[1] - (N0 - 300)) < 5]
    north = [(world(course, x, z), y) for x, y, z in road if abs(world(course, x, z)[1] - (N0 + 300)) < 5]
    over = lambda side: max(plane(e, n) - y for (e, n), y in side if abs(e - E0) < 15)  # noqa: E731
    assert over(south) < 0.5  # straight across
    assert over(north) > 4  # down into the ditch and up again
    command = json.loads((Path(options().courses_dir) / "test-loop" / "build.json").read_text())["command"]
    assert f"--bridge {lat0},{lon0},{lat1},{lon1}" in command


def test_a_bridge_off_the_route_is_refused(options, tmp_path):
    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    to_ll = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)
    lon0, lat0 = to_ll.transform(E0 - 60, N0)  # through the middle of the loop, nowhere near the road
    lon1, lat1 = to_ll.transform(E0 + 60, N0)
    with pytest.raises(BuildError, match="isn't along the route"):
        build(options(bridges=[((lat0, lon0), (lat1, lon1))]), log=lambda *_: None)


def test_bridge_on_the_command_line():
    from tools.coursebuilder.__main__ import parser

    a = parser().parse_args(
        ["build", "--id", "x", "--name", "X", "--route", "r.gpx", "--dtm", "d", "--heights-credit", "H",
         "--heights-licence", "L", "--bridge", "38.92166,-76.99624,38.92067,-76.99679"]
    )  # fmt: skip
    assert a.bridges == [((38.92166, -76.99624), (38.92067, -76.99679))]
    with pytest.raises(SystemExit):
        parser().parse_args(["build", "--bridge", "38.9,-77.0"])


def test_markers_number_the_laps(options, tmp_path):
    """A marker at the start of a loop ridden in laps is placed at each lap's pass going the same way, numbered, and
    "Done" the time after the last; it is kept in build.json's command, and a marker off the route is refused."""
    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    lap = square_route()
    x0, y0 = lap[0]
    road_in = [(x0 - 200 + 20 * k, y0 - 0.5) for k in range(10)]
    laps = lap[:-1] + [(x + 1.2, y - 0.8) for x, y in lap[:-1]] + [(x - 0.9, y + 1.1) for x, y in lap]
    route = write_gpx(tmp_path / "laps.gpx", road_in + laps + [(x, y + 7) for x, y in road_in[::-1]])
    to_ll = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)
    lon, lat = to_ll.transform(x0 + 100, y0)  # on the loop's south side, ridden east each lap
    build(options(route=str(route), shared_roads=True, markers=[("The loop", lat, lon, 2)]), log=lambda *_: None)
    course, _, _ = read_course(options().courses_dir)
    marks = course["markers"]
    assert [m.get("detail") for m in marks] == ["Lap 1 of 2", "Lap 2 of 2", "Done"]
    assert {m["title"] for m in marks} == {"The loop"}
    gaps = [b["at"] - a["at"] for a, b in zip(marks, marks[1:])]
    assert all(abs(g - 2400) < 60 for g in gaps)  # a lap apart: 4 × 600 m
    words = shlex.split(json.loads((Path(options().courses_dir) / "test-loop" / "build.json").read_text())["command"])
    assert words[words.index("--marker") + 1] == "The loop|" + f"{lat},{lon}|2"
    lon, lat = to_ll.transform(x0 + 100, y0 + 120)  # 120 m inside the loop
    with pytest.raises(BuildError, match="isn't within"):
        build(options(route=str(route), shared_roads=True, markers=[("Nowhere", lat, lon, None)]), log=lambda *_: None)


def test_marker_on_the_command_line():
    from tools.coursebuilder.__main__ import parser

    base = ["build", "--id", "x", "--name", "X", "--route", "r.gpx", "--dtm", "d", "--heights-credit", "H",
            "--heights-licence", "L"]  # fmt: skip
    a = parser().parse_args(
        base + ["--marker", "Hains Point loop|38.8785,-77.0296|3", "--marker", "Tidal Basin|38.88,-77.04"]
    )
    assert a.markers == [("Hains Point loop", 38.8785, -77.0296, 3), ("Tidal Basin", 38.88, -77.04, None)]
    assert parser().parse_args(base + ["--street-signs"]).street_signs and not a.street_signs

    for bad in ("No point", "|38.8,-77.0", "Loop|38.8,-77.0|0", "Loop|38.8|2"):
        with pytest.raises(SystemExit):
            parser().parse_args(base + ["--marker", bad])


def test_street_signs_need_openstreetmap(options):
    with pytest.raises(BuildError, match="--street-signs needs OpenStreetMap"):
        build(options(street_signs=True, osm=False), log=lambda *_: None)


def test_landmarks(options, tmp_path, monkeypatch):
    """A landmark is drawn from the OpenStreetMap building at its point and named in a banner where the route passes
    near; a place with no shape only in a banner. OpenStreetMap is credited even without --osm's scenery."""
    from tools.coursebuilder import osm

    write_dtm(tmp_path / "dtm" / "plane.tif", UTM, WEST, NORTH, 2, SPAN // 2, SPAN // 2)
    to_ll = Transformer.from_crs(UTM, "EPSG:4326", always_xy=True)
    ring = [to_ll.transform(E0 + x, N0 + y) for x, y in [(-20, -10), (20, -10), (20, 10), (-20, 10), (-20, -10)]]
    hall = {"type": "way", "tags": {"building": "yes"}, "geometry": [{"lon": lo, "lat": la} for lo, la in ring]}
    monkeypatch.setattr(osm, "fetch", lambda q, cache_dir: {"elements": [hall]})
    lon, lat = to_ll.transform(E0, N0)  # the middle of the loop
    blon, blat = to_ll.transform(E0, N0 - 320)  # just outside its south side
    lms = [("Big Hall", lat, lon, "capitol", 60.0), ("Basin", blat, blon, "none", None)]
    build(options(landmarks=lms), log=lambda *_: None)
    course, _, _ = read_course(options().courses_dir)
    scenery = json.loads((Path(options().courses_dir) / "test-loop" / "scenery.json").read_text())
    big, basin = scenery["landmarks"]
    assert (big["name"], big["shape"], big["h"]) == ("Big Hall", "capitol", 60.0)
    assert (big["w"], big["d"]) == pytest.approx((40, 20), abs=0.5)
    assert basin == {"name": "Basin", "shape": "none", "x": pytest.approx(0, abs=0.5), "z": pytest.approx(320, abs=1)}
    assert {m["title"] for m in course["markers"]} == {"Big Hall", "Basin"}
    assert any("OpenStreetMap" in c["text"] for c in course["credits"])
    words = shlex.split(json.loads((Path(options().courses_dir) / "test-loop" / "build.json").read_text())["command"])
    assert words[words.index("--landmark") + 1] == f"Big Hall|{lat},{lon}|capitol|60"


def test_landmark_on_the_command_line():
    from tools.coursebuilder.__main__ import parser

    base = ["build", "--id", "x", "--name", "X", "--route", "r.gpx", "--dtm", "d", "--heights-credit", "H",
            "--heights-licence", "L"]  # fmt: skip
    a = parser().parse_args(
        base + ["--landmark", "Washington Monument|38.88948,-77.0352|obelisk", "--landmark", "Union Station|38.8974,"
                "-77.0062|arches|30", "--landmark", "Hall|38.9,-77.0"]
    )  # fmt: skip
    assert a.landmarks == [
        ("Washington Monument", 38.88948, -77.0352, "obelisk", None),
        ("Union Station", 38.8974, -77.0062, "arches", 30.0),
        ("Hall", 38.9, -77.0, "box", None),
    ]
    for bad in ("Hall", "Hall|38.9,-77.0|spire", "Hall|38.9,-77.0|box|-3", "|38.9,-77.0"):
        with pytest.raises(SystemExit):
            parser().parse_args(base + ["--landmark", bad])
