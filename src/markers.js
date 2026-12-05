// Markers (course.json's markers): named places on the road, shown as a banner as the rider reaches each. Pure: no DOM,
// no Three.js, unit-tested.

// Which marker the rider has just reached, going from s0 to s1 (metres along a loop `len` long, which wraps): the index
// into `ats` (each marker's distance along the road, less `lead` metres, so the banner shows as the board comes up),
// or -1. A jump backwards, or of half the loop or more, reaches nothing.
export function reached(s0, s1, ats, len, lead = 0) {
  return reachedAll(s0, s1, ats, len, lead)[0] ?? -1;
}

// Every marker reached going from s0 to s1, as reached: their indices in the order passed (two markers can stand at
// one spot, such as two landmarks seen from the same corner, and are passed in one step).
export function reachedAll(s0, s1, ats, len, lead = 0) {
  const moved = (((s1 - s0) % len) + len) % len;
  if (moved === 0 || moved >= len / 2) return [];
  const ahead = (k) => (((ats[k] - lead - s0) % len) + len) % len;
  return [...ats.keys()].filter((k) => ahead(k) > 0 && ahead(k) <= moved).sort((a, b) => ahead(a) - ahead(b));
}

// The markers' places: markers of the same name within `near` metres of each other on the ground (a loop's start,
// passed once a lap) are one place, with one tick on the map; and, if `pos` also gives the direction of travel, one
// board for each way the road comes in. `pos(at)` gives { x, z } or { x, z, tx, tz }. Returns [{ at, title, x, z }],
// the first pass of each.
export function places(markers, pos, near = 20) {
  const out = [];
  for (const m of markers) {
    const p = pos(m.at),
      same = (o) =>
        o.title === m.title &&
        Math.hypot(o.x - p.x, o.z - p.z) < near &&
        (p.tx === undefined || o.tx * p.tx + o.tz * p.tz > 0.7);
    if (!out.some(same)) out.push({ at: m.at, title: m.title, x: p.x, z: p.z, tx: p.tx, tz: p.tz });
  }
  return out;
}
