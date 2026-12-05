"""The course builder's command line: python -m tools.coursebuilder COMMAND ...

Commands: build, validate, fetch-ea, fetch-hrdem, fetch-sentinel2.
"""

import argparse
import json
import sys
from pathlib import Path

from . import BuildError
from .validate import validate_folder


def _latlon(text):
    try:
        lat, lon = (float(v) for v in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected LAT,LON such as 51.8642,-2.0787, not {text!r}") from None
    return lat, lon


def _ends(text):
    try:
        lat0, lon0, lat1, lon1 = (float(v) for v in text.split(","))
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"expected LAT,LON,LAT,LON (the two ends) such as 38.9216,-76.9963,38.9208,-76.9968, not {text!r}"
        ) from None
    return (lat0, lon0), (lat1, lon1)


def _metres(text):
    """A distance or height: whole numbers stay whole, so course.json says 850, not 850.0."""
    v = float(text)
    return int(v) if v.is_integer() else v


def _span(text):
    """A range such as 2023-2025 or 6-8, or a single value."""
    try:
        parts = [int(v) for v in text.split("-")]
    except ValueError:
        parts = []
    if len(parts) not in (1, 2) or parts[0] > parts[-1]:
        raise argparse.ArgumentTypeError(f"expected FROM-TO such as 6-8, or one number, not {text!r}")
    return parts[0], parts[-1]


def _marker(text):
    """A marker: "TITLE|LAT,LON", or "TITLE|LAT,LON|LAPS" for the start of a loop ridden in laps."""
    parts = [p.strip() for p in text.split("|")]
    try:
        assert len(parts) in (2, 3) and parts[0]
        lat, lon = _latlon(parts[1])
        laps = int(parts[2]) if len(parts) == 3 else None
        assert laps is None or laps > 0
    except (AssertionError, ValueError, argparse.ArgumentTypeError):
        raise argparse.ArgumentTypeError(
            f'expected "TITLE|LAT,LON" or "TITLE|LAT,LON|LAPS" such as "Hains Point loop|38.8785,-77.0296|3", '
            f"not {text!r}"
        ) from None
    return parts[0], lat, lon, laps


def _landmark(text):
    """A landmark: "NAME|LAT,LON[|SHAPE[|HEIGHT]]"."""
    from .landmarks import SHAPES

    parts = [p.strip() for p in text.split("|")]
    try:
        assert 2 <= len(parts) <= 4 and parts[0]
        lat, lon = _latlon(parts[1])
        shape = parts[2] if len(parts) > 2 else "box"
        assert shape in SHAPES
        height = float(parts[3]) if len(parts) > 3 else None
        assert height is None or height > 0
    except (AssertionError, ValueError, argparse.ArgumentTypeError):
        raise argparse.ArgumentTypeError(
            f'expected "NAME|LAT,LON[|SHAPE[|HEIGHT]]", SHAPE one of {", ".join(SHAPES)}, such as '
            f'"Washington Monument|38.88948,-77.0352|obelisk", not {text!r}'
        ) from None
    return parts[0], lat, lon, shape, height


def _credit(text):
    parts = text.split("|")
    if len(parts) not in (2, 3) or not all(p.strip() for p in parts):
        raise argparse.ArgumentTypeError(f'expected "TEXT|LICENCE" or "TEXT|LICENCE|URL", not {text!r}')
    credit = {"text": parts[0].strip(), "licence": parts[1].strip()}
    if len(parts) == 3:
        credit["url"] = parts[2].strip()
    return credit


def parser():
    p = argparse.ArgumentParser(prog="python -m tools.coursebuilder", description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)

    b = sub.add_parser("build", help="build a course from a GPX route and DTM files")
    b.add_argument("--id", required=True, help="folder name: lower-case letters, digits and hyphens")
    b.add_argument("--name", required=True, help='the course\'s name, such as "Leckhampton Hill loop"')
    b.add_argument("--short-name", help="a short name for the course button and ride log")
    b.add_argument("--description", help="a sentence about the course")
    b.add_argument("--route", required=True, help="the route as a GPX file (a track, or a route)")
    b.add_argument("--dtm", required=True, nargs="+", help="DTM files, or folders of them, in any coordinate system")
    b.add_argument("--heights-credit", required=True, help='credit for the DTM, such as "Heights: ... LiDAR"')
    b.add_argument("--heights-licence", required=True, help="the DTM's licence, such as OGL-UK-3.0")
    b.add_argument("--heights-url", help="where the DTM comes from")
    b.add_argument(
        "--credit",
        type=_credit,
        action="append",
        default=[],
        metavar='"TEXT|LICENCE[|URL]"',
        help="another source to credit, such as where the route came from (repeatable)",
    )
    b.add_argument("--scenery-style", choices=["plain", "pastoral-1800s"], default="plain")
    b.add_argument("--sheep-above", type=_metres, metavar="METRES", help="pastoral: sheep graze above this height")
    b.add_argument(
        "--stooks-below", type=_metres, metavar="METRES", help="pastoral: hay stooks stand below this height"
    )
    b.add_argument(
        "--smoke",
        type=_latlon,
        action="append",
        default=[],
        metavar="LAT,LON",
        help="smoke rises from the steepest ground near here, such as a quarry (repeatable)",
    )
    b.add_argument(
        "--bridge",
        dest="bridges",
        type=_ends,
        action="append",
        default=[],
        metavar="LAT,LON,LAT,LON",
        help="the road crosses a bridge between these two points, along the route: draw it straight across, where "
        "OpenStreetMap has no bridge there or one too far from the route's line (repeatable)",
    )
    b.add_argument(
        "--marker",
        dest="markers",
        type=_marker,
        action="append",
        default=[],
        metavar='"TITLE|LAT,LON[|LAPS]"',
        help="a place on the route to show as the rider reaches it (a banner, a board, a tick on the map), at each "
        "pass going the same way; with LAPS, the passes are numbered: the start of a loop ridden in laps (repeatable)",
    )
    b.add_argument(
        "--buildings",
        action="store_true",
        help="draw the buildings from OpenStreetMap, away from the road (a modern place; off for Leckhampton's 1800s)",
    )
    b.add_argument(
        "--landmark",
        dest="landmarks",
        type=_landmark,
        action="append",
        default=[],
        metavar='"NAME|LAT,LON[|SHAPE[|HEIGHT]]"',
        help="a famous building at this point, drawn from its OpenStreetMap footprint in white stone, near the road "
        "or not, and named in a banner where the route passes nearest (within 1 km; it needs the network, even "
        "with --no-osm). SHAPE: box (the default), obelisk, dome, capitol, "
        "arches; none names a place in a banner only. HEIGHT overrides the map's (repeatable)",
    )
    b.add_argument(
        "--street-signs",
        action="store_true",
        help="a street sign where the route crosses a main street from OpenStreetMap, with the street's name and the "
        "one ridden (a modern place)",
    )
    b.add_argument(
        "--osm",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="buildings, woods and hedges from OpenStreetMap (default: on)",
    )
    b.add_argument("--margin", type=float, default=1300, metavar="METRES", help="terrain around the route (1300)")
    b.add_argument("--close", action="store_true", help="join the route's ends if they're more than 50 m apart")
    b.add_argument(
        "--shared-roads",
        action="store_true",
        help="the route rides some roads more than once (out and back, laps): draw each road once, a lane each way",
    )
    b.add_argument("--start", type=_metres, default=0, metavar="METRES", help="where riders begin, along the loop")
    b.add_argument(
        "--keep-route",
        action="store_true",
        help="copy the GPX into the course as route.gpx, so others can rebuild it (only for a route you're happy to "
        "publish: it shows where the loop goes)",
    )
    b.add_argument(
        "--imagery",
        nargs="+",
        metavar="FILE",
        help="photos of the ground from above (GeoTIFFs, in any coordinate system), shown in the distance",
    )
    b.add_argument("--imagery-credit", help='credit for the photos, such as "Ground from above: ..."')
    b.add_argument("--imagery-licence", help="the photos' licence, such as CC-BY-4.0")
    b.add_argument("--imagery-url", help="where the photos come from")
    b.add_argument("--courses-dir", default="courses", help=argparse.SUPPRESS)
    b.add_argument("--cache-dir", default="tools/.cache", help=argparse.SUPPRESS)

    v = sub.add_parser("validate", help="check course folders against the format")
    v.add_argument("folders", nargs="*", help="course folders (default: every folder in courses/)")

    e = sub.add_parser("fetch-ea", help="download Environment Agency LiDAR for a route in England")
    e.add_argument("--route", required=True, help="the route as a GPX file")
    e.add_argument("--out", required=True, help="folder for the tiles; pass it to build --dtm")
    e.add_argument("--margin", type=float, default=1300, metavar="METRES", help="terrain around the route (1300)")

    c = sub.add_parser("fetch-hrdem", help="read Natural Resources Canada's HRDEM terrain model for a route in Canada")
    c.add_argument("--route", required=True, help="the route as a GPX file")
    c.add_argument("--out", required=True, help="folder for the tiles; pass it to build --dtm")
    c.add_argument("--margin", type=float, default=1300, metavar="METRES", help="terrain around the route (1300)")

    s = sub.add_parser("fetch-sentinel2", help="read a summer satellite photo of the ground for a route, anywhere")
    s.add_argument("--route", required=True, help="the route as a GPX file")
    s.add_argument("--out", required=True, help="folder for the photo; pass the file to build --imagery")
    s.add_argument("--margin", type=float, default=1300, metavar="METRES", help="terrain around the route (1300)")
    s.add_argument("--years", type=_span, metavar="FROM-TO", help="years to search (default: the last three)")
    s.add_argument(
        "--months", type=_span, default=(6, 8), metavar="FROM-TO", help="months to search (6-8: June to August)"
    )
    s.add_argument("--max-cloud", type=float, default=5, metavar="PERCENT", help="cloudiest scene allowed (5)")
    return p


def cmd_build(a):
    from .build import Options, build  # imports rasterio, which only build needs

    fields = {k: v for k, v in vars(a).items() if k != "command" and v is not None}
    fields["credits"] = fields.pop("credit")
    build(Options(**fields))
    return 0


def cmd_validate(a):
    folders = [Path(f) for f in a.folders] or sorted(f for f in Path("courses").iterdir() if f.is_dir())
    failed = 0
    for folder in folders:
        index_path = folder.parent / "index.json"
        index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else None
        problems = validate_folder(folder, index)
        print(f"{folder}: {'ok' if not problems else 'problems'}")
        for problem in problems:
            print(f"  - {problem}")
        failed += bool(problems)
    return 1 if failed else 0


def cmd_fetch_hrdem(a):
    from . import hrdem
    from .gpx import read_gpx

    hrdem.fetch(read_gpx(a.route), a.out, a.margin)
    print("Build with:  --dtm", a.out, " ".join(f'"{v}"' if " " in v else v for v in hrdem.CREDIT_ARGS))
    return 0


def cmd_fetch_sentinel2(a):
    import datetime

    from . import sentinel2
    from .gpx import read_gpx

    if a.years:
        years = range(a.years[0], a.years[1] + 1)
    else:  # the last three summers that have finished, or are under way
        now = datetime.date.today()
        last = now.year if now.month > a.months[0] else now.year - 1
        years = range(last - 2, last + 1)
    path, used = sentinel2.fetch(read_gpx(a.route), a.out, a.margin, list(years), a.months, a.max_cloud)
    args = sentinel2.credit_args(used)
    print("Look at it, then build with:  --imagery", path, " ".join(f'"{v}"' if " " in v else v for v in args))
    return 0


def cmd_fetch_ea(a):
    from . import ea
    from .gpx import read_gpx

    ea.fetch(read_gpx(a.route), a.out, a.margin)
    print("Build with:  --dtm", a.out, " ".join(f'"{v}"' if " " in v else v for v in ea.CREDIT_ARGS))
    return 0


def main(argv=None):
    a = parser().parse_args(argv)
    try:
        commands = {
            "build": cmd_build,
            "validate": cmd_validate,
            "fetch-ea": cmd_fetch_ea,
            "fetch-hrdem": cmd_fetch_hrdem,
            "fetch-sentinel2": cmd_fetch_sentinel2,
        }
        return commands[a.command](a)
    except BuildError as ex:
        print(f"error: {ex}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
