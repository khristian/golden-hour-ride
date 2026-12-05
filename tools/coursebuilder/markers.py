"""Markers: named places on the route, such as where a loop ridden in laps begins. The ride shows each as a banner as
the rider reaches it, with a board beside the road and a tick on the map.

A marker is given as a point near the route. It is placed at every pass of the route by that point going the same way
as the first (a loop ridden in laps passes once a lap). With a number of laps, the passes are numbered: "Lap 1 of 3",
and "Done" the time after the last.
"""

import math

from . import BuildError

NEAR = 15.0  # metres: a pass of the route this close to the given point


def _along(road_xz):
    """Distance along the closed road line at each point, and the whole loop's length."""
    d = [0.0]
    for a, b in zip(road_xz, road_xz[1:] + road_xz[:1]):
        d.append(d[-1] + math.dist(a, b))
    return d[:-1], d[-1]


def passes(road_xz, point, near=NEAR):
    """Each pass of the closed road line within `near` metres of point: (metres along the line at the closest
    approach, the unit direction of travel there, how near it comes), in order along the line."""
    along, total = _along(road_xz)
    n = len(road_xz)
    hits = []  # (segment, distance across, t along it)
    for k in range(n):
        a, b = road_xz[k], road_xz[(k + 1) % n]
        dx, dz = b[0] - a[0], b[1] - a[1]
        ll = dx * dx + dz * dz or 1.0
        t = max(0.0, min(1.0, ((point[0] - a[0]) * dx + (point[1] - a[1]) * dz) / ll))
        d = math.hypot(point[0] - a[0] - t * dx, point[1] - a[1] - t * dz)
        if d < near:
            hits.append((k, d, t))
    groups = []
    for h in hits:  # consecutive segments near the point are one pass
        if groups and h[0] - groups[-1][-1][0] <= 2:
            groups[-1].append(h)
        else:
            groups.append([h])
    if len(groups) > 1 and groups[0][0][0] == 0 and groups[-1][-1][0] >= n - 2:
        groups[0] = groups.pop() + groups[0]  # a pass across the loop's seam
    out = []
    for g in groups:
        k, d, t = min(g, key=lambda h: h[1])
        a, b = road_xz[k], road_xz[(k + 1) % n]
        seg = math.dist(a, b) or 1.0
        out.append((round(along[k] + t * seg, 1), ((b[0] - a[0]) / seg, (b[1] - a[1]) / seg), d))
    return sorted(out)


def place(road_xz, title, point, laps=None):
    """The markers for one place: [{"at", "title", "detail"?}, ...], one per pass the same way as the first."""
    found = passes(road_xz, point)
    if not found:
        raise BuildError(f'the --marker "{title}" isn\'t within {NEAR:.0f} m of the route')
    first = found[0][1]
    same = [at for at, t, _ in found if t[0] * first[0] + t[1] * first[1] > 0]  # not the way back the other way
    out = []
    for n, at in enumerate(same):
        m = {"at": at, "title": title}
        if laps and n < laps:
            m["detail"] = f"Lap {n + 1} of {laps}"
        elif laps and n == laps:
            m["detail"] = "Done"
        out.append(m)
    return out
