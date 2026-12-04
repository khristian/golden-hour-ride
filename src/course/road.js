// The road line: positions and directions along it, and distance from it.
import * as THREE from 'three';
import { real } from './course.js';

const V3 = THREE.Vector3;

const ctrl = [];
if (real) for (const p of real.road) ctrl.push(new V3(p[0], p[1], p[2]));
else
  for (let i = 0; i < 22; i++) {
    const a = (i / 22) * Math.PI * 2;
    const r = 430 + 110 * Math.sin(a * 3 + 0.6) + 60 * Math.sin(a * 5 + 2.1);
    ctrl.push(new V3(Math.cos(a) * r, 40 + 16 * Math.sin(a * 2 + 1) + 4 * Math.sin(a * 5), Math.sin(a) * r));
  }
const curve = new THREE.CatmullRomCurve3(ctrl, true, 'centripetal');
curve.arcLengthDivisions = Math.max(4000, ctrl.length * 12);
export const LEN = curve.getLength();
export const N = Math.floor(LEN / 1.5);
export const P = curve.getSpacedPoints(N).slice(0, N);
export const T = P.map((_, i) => new V3().subVectors(P[(i + 1) % N], P[(i - 1 + N) % N]).normalize());
export const R = T.map((t) => new V3(-t.z, 0, t.x).normalize());

// Metres along road.json's points (a straight line from each to the next, as the builder measures, for markers) to
// metres along the smooth road the ride follows: point k lies at t = k / n on the closed curve.
const SUB = 8,
  ctrlAlong = [0];
for (let k = 0; k < ctrl.length; k++) ctrlAlong.push(ctrlAlong[k] + ctrl[k].distanceTo(ctrl[(k + 1) % ctrl.length]));
const curveAlong = curve.getLengths(ctrl.length * SUB);
export function alongRoad(m) {
  const n = ctrl.length,
    total = ctrlAlong[n];
  m = ((m % total) + total) % total;
  let lo = 0,
    hi = n;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (ctrlAlong[mid] <= m) lo = mid;
    else hi = mid;
  }
  const f = ((m - ctrlAlong[lo]) / (ctrlAlong[lo + 1] - ctrlAlong[lo] || 1)) * SUB,
    j = Math.min(n * SUB - 1, lo * SUB + Math.floor(f));
  const c = curveAlong[j] + (curveAlong[j + 1] - curveAlong[j]) * (f - Math.floor(f));
  return (c * LEN) / curveAlong[n * SUB]; // in the ride's own measure of the whole loop
}

// Shared roads (road points with a fourth number): where the route rides a road both ways, the line runs down the
// right-hand lane and draws only that half of the road (LANE_F 1); where it rides a road again, it isn't drawn at all
// (HIDE 1). Both are 0 on an ordinary course, and ease between over about 40 m.
export const LANE_F = new Float32Array(N),
  HIDE = new Float32Array(N);
export const SHARED = !!real && real.road.some((p) => p.length > 3);
if (SHARED) {
  const lane = new Float32Array(N),
    hide = new Float32Array(N),
    n = ctrl.length;
  for (let i = 0; i < N; i++) {
    const t = curve.getUtoTmapping(i / N) * n,
      a = Math.floor(t) % n,
      b = (a + 1) % n,
      k = t - Math.floor(t),
      ka = real.road[a][3] ?? 0,
      kb = real.road[b][3] ?? 0;
    lane[i] = (ka === 1) * (1 - k) + (kb === 1) * k;
    hide[i] = (ka === 2) * (1 - k) + (kb === 2) * k;
  }
  const W = 13; // samples either side: about 40 m in all, as the builder moves a pass into its lane
  for (let i = 0; i < N; i++) {
    let l = 0,
      h = 0;
    for (let d = -W; d <= W; d++) {
      const j = (i + d + N) % N;
      l += lane[j];
      h += hide[j];
    }
    LANE_F[i] = l / (2 * W + 1);
    HIDE[i] = h / (2 * W + 1);
  }
}
// How far the drawn road reaches either side of the line at sample i (3.5 m: half a two-lane road; 1.75 m: one lane).
export const halfWidth = (i) => 3.5 - 1.75 * LANE_F[i];

// Where the rider rides across the road at distance s, in metres right of the line: `usual` on an ordinary course (the
// ride's own lane); on shared roads, which keep to the right, the right-hand lane: 1.75 m right of a two-lane road's
// middle, and on the line where it runs down a lane.
export function laneAt(s, usual) {
  if (!SHARED) return usual;
  const i = Math.floor(((((s % LEN) + LEN) % LEN) / LEN) * N) % N;
  return 1.75 * (1 - LANE_F[i]);
}

export function at(s, out) {
  const f = ((((s % LEN) + LEN) % LEN) / LEN) * N;
  const i = Math.floor(f) % N,
    j = (i + 1) % N,
    k = f - Math.floor(f);
  out.p.lerpVectors(P[i], P[j], k);
  out.t.lerpVectors(T[i], T[j], k).normalize();
  out.r.set(-out.t.z, 0, out.t.x).normalize();
  return out;
}
export const mkPose = () => ({ p: new V3(), t: new V3(), r: new V3() });

// Spatial hash so "how far is this point from the road" is cheap.
const CELL = 64,
  grid = new Map(),
  gkey = (cx, cz) => cx * 4096 + cz;
P.forEach((p, i) => {
  const k = gkey(Math.floor(p.x / CELL), Math.floor(p.z / CELL));
  (grid.get(k) || grid.set(k, []).get(k)).push(i);
});
const near = { d: 0, y: 0, i: 0, side: 0 };
export function nearRoad(x, z) {
  const cx = Math.floor(x / CELL),
    cz = Math.floor(z / CELL);
  let best = 1e12,
    bi = -1;
  for (let dx = -1; dx <= 1; dx++)
    for (let dz = -1; dz <= 1; dz++) {
      const arr = grid.get(gkey(cx + dx, cz + dz));
      if (!arr) continue;
      for (const i of arr) {
        const ex = x - P[i].x,
          ez = z - P[i].z,
          d2 = ex * ex + ez * ez;
        if (d2 < best) {
          best = d2;
          bi = i;
        }
      }
    }
  if (bi < 0) return null;
  const ex = x - P[bi].x,
    ez = z - P[bi].z;
  near.d = Math.sqrt(best);
  near.i = bi;
  near.y = P[bi].y + T[bi].y * (ex * T[bi].x + ez * T[bi].z);
  near.side = ex * R[bi].x + ez * R[bi].z;
  return near;
}

// Is (x, z) on the drawn road of another stretch: a sample more than 40 m along the loop from sample i (so not the
// stretch it belongs to), drawn (not a repeat), and within its half-width plus `margin`? For keeping the verges and
// their grass off the road where two stretches meet: crossings, junctions, the ends of laps, tight hairpins.
const FINE = 8, // metres: wider than any half-width plus margin, so the 3 × 3 cells round a point hold all it can touch
  fine = new Map(),
  APART = Math.round(40 / (LEN / N));
P.forEach((p, i) => {
  if (HIDE[i] >= 0.5) return;
  const k = gkey(Math.floor(p.x / FINE), Math.floor(p.z / FINE));
  (fine.get(k) || fine.set(k, []).get(k)).push(i);
});
export function onOtherRoad(x, z, i, margin = 0.3) {
  const cx = Math.floor(x / FINE),
    cz = Math.floor(z / FINE);
  for (let dx = -1; dx <= 1; dx++)
    for (let dz = -1; dz <= 1; dz++) {
      const arr = fine.get(gkey(cx + dx, cz + dz));
      if (!arr) continue;
      for (const j of arr) {
        const sep = Math.abs(i - j);
        if (Math.min(sep, N - sep) < APART) continue;
        const ex = x - P[j].x,
          ez = z - P[j].z,
          r = halfWidth(j) + margin;
        if (ex * ex + ez * ez < r * r) return true;
      }
    }
  return false;
}
