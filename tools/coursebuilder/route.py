"""Cleaning a route into an evenly spaced loop, in projected metres."""

import math

from . import BuildError

STEP = 5.0  # metres between resampled points
MAX_GAP = 50.0  # a loop's ends may be this far apart; further needs --close


def remove_spurs(points, look=600.0, leave=20.0, back=8.0):
    """Cut out-and-back spurs, such as a router's detour to touch a waypoint.

    From each point, look up to `look` metres ahead. If the path goes at least `leave` metres and then comes back
    within `back` metres of the point, jump to where it came back.
    """
    out, i = [], 0
    while i < len(points):
        out.append(points[i])
        skip, run, j = -1, 0.0, i + 1
        while j < len(points) and run < look:
            run += math.dist(points[j - 1], points[j])
            if run > leave and math.dist(points[i], points[j]) < back:
                skip = j
            j += 1
        i = skip + 1 if skip > 0 else i + 1
    return out


def drop_repeats(points):
    """Remove points that sit on the one before (GPS recorders repeat points while stopped)."""
    out = [points[0]]
    for p in points[1:]:
        if math.dist(p, out[-1]) > 0.01:
            out.append(p)
    return out


def resample(points, step=STEP):
    """Points every `step` metres along the line, starting at its first point."""
    line, carry = [points[0]], 0.0
    for a, b in zip(points, points[1:]):
        length = math.dist(a, b)
        if length == 0:
            continue
        d = step - carry
        while d <= length:
            t = d / length
            line.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
            d += step
        carry = length - (d - step)
    return line


def make_loop(points, close=False, step=STEP):
    """The route as a closed loop of points `step` metres apart, without repeating the first point at the end.

    Format 1 courses are loops. If the ends are more than MAX_GAP apart the route is refused unless close=True, which
    joins them with a straight line.
    """
    points = drop_repeats(remove_spurs(drop_repeats(points)))
    if len(points) < 3:
        raise BuildError("the route has fewer than three distinct points")
    if folds_back(points):
        raise BuildError("the route goes out and comes back the same way: pass --shared-roads")
    gap = math.dist(points[0], points[-1])
    if gap > MAX_GAP and not close:
        raise BuildError(
            f"the route's ends are {gap:.0f} m apart. Courses are loops: finish where you started, or pass --close "
            "to join the ends with a straight line"
        )
    line = resample(points + [points[0]], step)
    if math.dist(line[-1], line[0]) < step / 2:
        line.pop()
    if len(line) < 20:
        raise BuildError(f"the loop is only {len(line) * step:.0f} m long")
    return line, gap


# --- Out and back

LANE = 1.75  # metres from the road's centre to the middle of each lane: riders keep right
BULB = 8.0  # metres: the radius of the turning circle at each end, like a cul-de-sac
FOLD = 50.0  # metres either side of a point compared to find where the route turns back


def folds_back(points, within=15.0):
    """Does the route turn round and come back the way it went? (An out-and-back, which as a plain loop would draw
    the road on top of itself.)"""
    return _fold(points)[1] < within


def turnaround(points):
    """Where an out-and-back route turns back (see _fold)."""
    bi, best = _fold(points)
    if bi is None or best > FOLD:
        raise BuildError("the route doesn't come back the way it went: is it an out-and-back?")
    return bi


def _fold(points):
    """The point, in the middle half of the route, at which the path FOLD metres before it and FOLD metres after it
    come closest together, and how close: on a U-turn they all but meet; anywhere else along a road they are about
    2 × FOLD apart."""
    cum = [0.0]
    for a, b in zip(points, points[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    total = cum[-1]
    best, bi = math.inf, None
    j0 = j1 = 0
    for i, c in enumerate(cum):
        if not total * 0.25 <= c <= total * 0.75:
            continue
        while cum[j0] < c - FOLD:
            j0 += 1
        j1 = max(j1, i)
        while j1 < len(cum) - 1 and cum[j1] < c + FOLD:
            j1 += 1
        d = math.dist(points[j0], points[j1])
        if d < best:
            best, bi = d, i
    return bi, best


def _smooth_line(line, span=4):
    """A moving average over up to 2 × span + 1 points, centred (narrower near the ends, so they don't drift along the
    road): steadies GPS wobble so the lanes stay parallel."""
    out = []
    for i in range(len(line)):
        k = min(span, i, len(line) - 1 - i)
        win = line[i - k : i + k + 1]
        out.append((sum(p[0] for p in win) / len(win), sum(p[1] for p in win) / len(win)))
    return out


def _directions(line, i, span=4):
    """The line's direction at point i (over about 2 × span points; one-sided at the ends) and its right-hand normal,
    as unit vectors."""
    a, b = line[max(0, i - span)], line[min(len(line) - 1, i + span)]
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    t = (dx / n, dy / n)
    return t, (t[1], -t[0])  # x east, y north: the right of (dx, dy) is (dy, -dx)


def _bulb(p, t, r, step):
    """A turning circle beyond p: from the right-hand lane, round to the left, back into the other lane."""
    h = math.sqrt(BULB**2 - LANE**2)
    c = (p[0] + t[0] * h, p[1] + t[1] * h)
    a0 = math.atan2(LANE, -h)  # the right-hand lane's end, in (along t, along r) angles about the centre
    sweep = 2 * math.pi - 2 * (math.pi - a0)  # round the far side to the other lane: all but the gap between lanes
    n = max(8, math.ceil(BULB * sweep / step))
    pts = []
    for k in range(1, n):
        a = a0 - sweep * k / n
        u, v = BULB * math.cos(a), BULB * math.sin(a)
        pts.append((c[0] + t[0] * u + r[0] * v, c[1] + t[1] * u + r[1] * v))
    return pts


def make_out_and_back(points, step=STEP):
    """An out-and-back route as a loop: out along the right-hand lane, round a turning circle, back along the other
    lane and round another at the start. Both lanes follow the outbound half, so they stay exactly parallel (two GPS
    tracks would wander across each other). Returns the line, points `step` apart, what each point is, and which of them
    are on the turning circles (the road line keeps all of those, so its curve can follow them), as make_shared."""
    points = drop_repeats(points)
    if len(points) < 3:
        raise BuildError("the route has fewer than three distinct points")
    gap = math.dist(points[0], points[-1])
    if gap > MAX_GAP:
        raise BuildError(f"the route's ends are {gap:.0f} m apart: an out-and-back should finish where it started")
    out = _smooth_line(resample(points[: turnaround(points) + 1], step))
    if len(out) < 10:
        raise BuildError(f"the way out is only {len(out) * step:.0f} m long")
    lane = lambda i, side: (  # noqa: E731
        out[i][0] + _directions(out, i)[1][0] * LANE * side,
        out[i][1] + _directions(out, i)[1][1] * LANE * side,
    )
    there = [lane(i, 1) for i in range(len(out))]
    back = [lane(i, -1) for i in reversed(range(len(out)))]
    t1, r1 = _directions(out, len(out) - 1)
    t0, r0 = _directions(out, 0)
    far = _bulb(out[-1], t1, r1, step)
    home = _bulb(out[0], (-t0[0], -t0[1]), (-r0[0], -r0[1]), step)
    line = there + far + back + home
    on_bulb = [False] * len(there) + [True] * len(far) + [False] * len(back) + [True] * len(home)
    kind = [LANE_ONLY] * len(line)  # the turning circles too: a ring of road round an island
    # the lanes' ends next to the circles count as circle too, so the road line bends into them smoothly
    for k, b in enumerate(list(on_bulb)):
        if b:
            for j in (k - 2, k - 1, (k + 1) % len(line), (k + 2) % len(line)):
                on_bulb[j] = True
    # the way back takes its heights from the way out beside it: a road is level from one lane to the other
    level = [(-1, 0.0)] * len(line)
    b0 = len(there) + len(far)
    for k in range(len(back)):
        level[b0 + k] = (len(there) - 1 - k, 1.0)
    return line, kind, level, on_bulb


# --- Shared roads: stretches ridden more than once

# What each point of the road line is, in road.json's fourth number:
FULL, LANE_ONLY, HIDDEN = 0, 1, 2  # the whole road; one lane of a road ridden both ways; a repeat, not drawn again

SHARE_NEAR = 15.0  # metres: two passes this close, heading the same way or opposite ways, are on the same road
SHARE_APART = 250.0  # metres along the route: points nearer than this are the same pass, not a second one
SHARE_RUN = 60.0  # metres: shorter shared stretches are crossings or junctions, not shared road
SPUR = 250.0  # metres: out-and-back detours this long in all (125 m each way) are dropped, as on a plain loop
RAMP = 40.0  # metres over which a second pass moves onto the first, and a road splits into lanes
LIE_ON = 2.5  # metres: a later pass this close to road already drawn lies well inside that road (7 m wide)


def _runs(mask):
    """(start, end) index pairs, end exclusive, of the runs of True in a list."""
    out, start = [], None
    for i, v in enumerate(list(mask) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i))
            start = None
    return out


def _clean(mask, fill, keep):
    """Close gaps of up to `fill` points between runs, then drop runs shorter than `keep` points."""
    m = list(mask)
    runs = _runs(m)
    for (_, a), (b, _) in zip(runs, runs[1:]):
        if b - a <= fill:
            m[a:b] = [True] * (b - a)
    out = [False] * len(m)
    for a, b in _runs(m):
        if b - a >= keep:
            out[a:b] = [True] * (b - a)
    return out


def _hide_on_drawn(out, kind):
    """Hides each full-road point within LIE_ON of road drawn earlier along the route, more than SHARE_APART back:
    where one lap hands over to the next, or a lap is still easing onto the first. That road already covers it, and
    drawing it again would lay this point's verges and grass over the other's asphalt."""
    along = [0.0]
    for a, b in zip(out, out[1:]):
        along.append(along[-1] + math.dist(a, b))
    cell, grid = 20.0, {}
    key = lambda p: (int(p[0] // cell), int(p[1] // cell))  # noqa: E731
    for k, p in enumerate(out):
        if kind[k] == FULL:
            gx, gy = key(p)
            for j in {j for dx in (-1, 0, 1) for dy in (-1, 0, 1) for j in grid.get((gx + dx, gy + dy), ())}:
                if along[k] - along[j] > SHARE_APART and _to_segment(p, out[j], out[j + 1]) < LIE_ON:
                    kind[k] = HIDDEN
                    break
        if k + 1 < len(out) and kind[k] != HIDDEN:  # the segment k to k+1 is drawn from k
            grid.setdefault(key(p), []).append(k)


def _to_segment(p, a, b):
    """How far p is from the segment a-b."""
    l2 = (b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2 or 1.0
    t = max(0.0, min(1.0, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / l2))
    return math.hypot(p[0] - a[0] - t * (b[0] - a[0]), p[1] - a[1] - t * (b[1] - a[1]))


def make_shared(points, step=STEP):
    """A loop that rides some roads more than once, with each road drawn once.

    A later pass along a road already ridden is moved onto the first: into the other lane if it goes the other way
    (and the first pass into the right-hand lane), exactly onto it if it goes the same way (a second lap), and not
    drawn again. If the loop closes with a U-turn (out and back from the start), a turning circle joins the lanes there.

    Returns the line (points about `step` apart), what each point is (FULL, LANE_ONLY or HIDDEN), where each point of a
    later pass takes its height from (the first pass's point, and how much: 1 once it is on the first pass or in the
    lane beside it, less as it moves across; (-1, 0) for none), and which points the road line must keep (turning
    circle and changes of kind, so the curve follows them). A repeat at weight 1 lies exactly on the point it names.
    """
    # short dead ends ridden in and out (a detour, GPS wandering at a stop) go: their legs would be taken for a road
    # ridden both ways
    points = drop_repeats(remove_spurs(drop_repeats(points), look=SPUR))
    if len(points) < 3:
        raise BuildError("the route has fewer than three distinct points")
    gap = math.dist(points[0], points[-1])
    if gap > MAX_GAP:
        raise BuildError(f"the route's ends are {gap:.0f} m apart: finish where you started")
    line = resample(points + [points[0]], step)
    if math.dist(line[-1], line[0]) < step / 2:
        line.pop()
    n = len(line)
    if n < 20:
        raise BuildError(f"the loop is only {n * step:.0f} m long")
    ext = line[-4:] + line + line[:4]  # smooth round the loop
    P = _smooth_line(ext)[4:-4]
    dirs = [_directions(P[max(0, i - 4) : i + 5], min(i, 4)) for i in range(n)]
    H = [d[0] for d in dirs]
    Rt = [d[1] for d in dirs]
    L = n * step

    # each point's first pass: the nearest earlier point on the same road, from another pass
    cells = {}
    for i, (x, y) in enumerate(P):
        cells.setdefault((int(x // SHARE_NEAR), int(y // SHARE_NEAR)), []).append(i)
    root, rel = [-1] * n, [0] * n
    for i, (x, y) in enumerate(P):
        best = None
        cx, cy = int(x // SHARE_NEAR), int(y // SHARE_NEAR)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in cells.get((cx + dx, cy + dy), ()):
                    if j >= i:
                        continue
                    sep = abs(i - j) * step
                    dot = H[i][0] * H[j][0] + H[i][1] * H[j][1]
                    if (min(sep, L - sep) if dot > 0 else sep) < SHARE_APART:
                        continue  # the same pass (a loop's end runs on into its start; an out-and-back's doesn't)
                    d = math.dist(P[i], P[j])
                    if d <= SHARE_NEAR and abs(dot) > 0.8 and (best is None or d < best[0]):
                        best = (d, j, 1 if dot > 0 else -1)
        if best:
            _, j, sign = best
            root[i], rel[i] = (root[j], rel[j] * sign) if root[j] >= 0 else (j, sign)

    # whole stretches only: no flicker of single points at crossings and junctions
    fill, keep, ramp = round(30 / step), round(SHARE_RUN / step), max(1, round(RAMP / step))
    for sign in (1, -1):
        mask = _clean([rel[i] == sign for i in range(n)], fill, keep)
        for a, b in _runs(mask):  # fill the gaps the cleaning closed, following the first pass along
            known = [k for k in range(a, b) if rel[k] == sign]
            for k in range(a, b):
                if rel[k] != sign:
                    prev = max([q for q in known if q < k], default=None)
                    nxt = min([q for q in known if q > k], default=None)
                    ref = prev if prev is not None else nxt
                    root[k], rel[k] = (
                        (root[ref] + sign * (k - ref)) % n,
                        sign,
                    )
        for k in range(n):
            if rel[k] == sign and not mask[k]:
                root[k], rel[k] = -1, 0

    # the first pass of a road ridden back the other way keeps to its right-hand lane
    lane = [False] * n
    for i in range(n):
        if rel[i] == -1:
            lane[root[i]] = True
    lane = _clean(lane, fill, keep)
    off = []
    for i in range(n):  # how far into its lane: ramps in and out over RAMP
        a, b = max(0, i - ramp), min(n, i + ramp + 1)
        off.append(min(1.0, sum(lane[a:b]) / (b - a) * 1.5) if lane[i] or any(lane[a:b]) else 0.0)

    anchor = [(P[i][0] + Rt[i][0] * LANE * off[i], P[i][1] + Rt[i][1] * LANE * off[i]) for i in range(n)]
    other = [(P[i][0] - Rt[i][0] * LANE * off[i], P[i][1] - Rt[i][1] * LANE * off[i]) for i in range(n)]
    kind_of = lambda r: LANE_ONLY if off[r] >= 0.5 else FULL  # noqa: E731

    # A later pass is replaced by the first pass's own points (so a lap is exactly the lap before, evenly spaced),
    # blended over RAMP from where this pass really was, at each end that isn't the loop's start or end.
    out, kind, level, new = [], [], [], [0] * n
    runs = {}
    for sign in (1, -1):
        for a, b in _runs([rel[i] == sign for i in range(n)]):
            cuts = [a] + [k for k in range(a + 1, b) if abs(root[k] - root[k - 1] - sign) > 10] + [b]  # a new lap
            for c0, c1 in zip(cuts, cuts[1:]):
                runs[c0] = (c1, sign)
    i = 0
    while i < n:
        if i not in runs:
            new[i] = len(out)
            out.append(anchor[i])
            kind.append(kind_of(i))
            level.append((-1, 0.0))
            i += 1
            continue
        b, sign = runs[i]
        r0, r1 = root[i], root[b - 1]
        rs = list(range(r0, r1 + 1)) if sign > 0 else list(range(r0, r1 - 1, -1))
        if not rs:
            rs = [r0]
        m = len(rs)
        for q, r in enumerate(rs):
            own = P[min(b - 1, i + round(q * (b - 1 - i) / max(1, m - 1)))]
            w = min(1.0, (q + 1) / ramp if i > 0 else 1.0, (m - q) / ramp if b < n else 1.0)
            target = anchor[r] if sign > 0 else other[r]
            out.append((own[0] + (target[0] - own[0]) * w, own[1] + (target[1] - own[1]) * w))
            if sign > 0:  # hidden once half in (and sooner if already on its road: see _hide_on_drawn)
                kind.append(HIDDEN if w >= 0.5 else FULL)
            else:
                kind.append(kind_of(r))
            level.append((new[r], w))
        i = b

    _hide_on_drawn(out, kind)
    n2 = len(out)
    dense = [kind[k] != kind[k - 1] or kind[k] != kind[(k + 1) % n2] for k in range(n2)]
    unit = lambda a, b: ((b[0] - a[0]) / (math.dist(a, b) or 1), (b[1] - a[1]) / (math.dist(a, b) or 1))  # noqa: E731
    h0, hn = unit(P[0], P[8]), unit(P[-9], P[-1])  # over the first and last 40 m: the ends wobble at a junction
    if h0[0] * hn[0] + h0[1] * hn[1] < -0.8 and kind[0] == LANE_ONLY and LANE_ONLY in kind[-4:]:
        for j in range(n2 - 4, n2):  # the last few points, into the circle, are the lane too
            kind[j] = LANE_ONLY
        back_t = (-h0[0], -h0[1])  # facing back from the start, and its right-hand side
        circle = _bulb(P[0], back_t, (back_t[1], -back_t[0]), step)  # behind the start
        out += circle
        kind += [LANE_ONLY] * len(circle)  # a ring of road round an island
        level += [(-1, 0.0)] * len(circle)
        dense += [True] * len(circle)
        for j in (0, 1, 2, n2 - 3, n2 - 2, n2 - 1):
            dense[j] = True
    keep = [0] + [k for k in range(1, len(out)) if math.dist(out[k], out[k - 1]) >= 0.5 or level[k][0] >= 0]
    moved = {old: new for new, old in enumerate(keep)}
    out = [out[k] for k in keep]
    kind = [kind[k] for k in keep]
    dense = [dense[k] for k in keep]
    level = [(moved[level[k][0]], level[k][1]) if level[k][0] in moved else (-1, 0.0) for k in keep]
    return out, kind, level, dense
