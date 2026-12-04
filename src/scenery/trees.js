// Trees: pines in the valley (a trunk plus whorls of needle cards), broadleaf on real courses.
import * as THREE from 'three';
import { canvas2d } from '../util/dom.js';
import { makeRandom } from '../util/random.js';
import { fbm } from '../util/noise.js';
import { uTime } from '../uniforms.js';
import { scene } from '../render/renderer.js';
import { XMAS, real } from '../course/course.js';
import { N, P, R, T, nearRoad } from '../course/road.js';
import { TS, meshH } from '../course/terrain.js';
import { XL_COLS, chalets, xl } from './chalets.js';
import { onQuality } from '../render/quality.js';

const V3 = THREE.Vector3;
const rnd = makeRandom('trees');

// tree tiles, and how far away crowns and trunks are drawn (quality.js): see nearTrees
const crownTiles = [],
  trunkTiles = [];
let crownFar = Infinity,
  trunkFar = Infinity,
  treeShare = 1;
onQuality((q) => {
  crownFar = q.trees;
  trunkFar = q.trunks;
  // and draws fewer of each tile's trees at lower quality: the first ones, spread evenly since they were placed at random
  treeShare = XMAS ? 1 : q.treeDensity; // at Christmas every tree near the road carries lights: keep them all
  for (const t of [...crownTiles, ...trunkTiles]) t.count = Math.ceil(t.userData.all * treeShare);
});
const within = (m, cam, far) => m.boundingSphere.center.distanceTo(cam) - m.boundingSphere.radius < far;
// every frame, from the ride loop: show the tiles within reach of the camera. Beyond it, distant woodland is still
// there as the ground's canopy colour (terrain.js).
export function nearTrees(cam) {
  for (const t of crownTiles) t.visible = within(t, cam, crownFar);
  for (const t of trunkTiles) t.visible = within(t, cam, trunkFar);
}

{
  const [bc, bg] = canvas2d(256, 256);
  bg.lineCap = 'round';
  bg.strokeStyle = '#2a1d12';
  bg.lineWidth = 5;
  bg.beginPath();
  bg.moveTo(0, 128);
  bg.lineTo(240, 128);
  bg.stroke();
  for (let x = 4; x < 250; x += 2.2) {
    const reach = Math.pow(1 - x / 262, 0.55) * 112 * (0.55 + rnd() * 0.45);
    for (const sgn of [-1, 1]) {
      const l = (18 + rnd() * 30) | 0;
      bg.strokeStyle = `rgb(${(l * 0.75) | 0},${l + 22},${(l * 0.5) | 0})`;
      bg.lineWidth = 1.6 + rnd() * 2.2;
      bg.beginPath();
      bg.moveTo(x, 128);
      bg.quadraticCurveTo(x + reach * 0.25, 128 + sgn * reach * 0.6, x + reach * 0.5 + rnd() * 8, 128 + sgn * reach);
      bg.stroke();
    }
  }
  if (XMAS) {
    // snow lying along each bough, heavier on the upper side, green showing at the tips
    const edge = (x, k) => Math.pow(1 - x / 262, 0.55) * 112 * k;
    for (const [k, al] of [
      [0.62, 0.5],
      [0.46, 0.6],
      [0.3, 0.8],
    ]) {
      bg.fillStyle = `rgba(232,238,250,${al})`;
      bg.beginPath();
      bg.moveTo(0, 128);
      for (let x = 0; x <= 250; x += 5) bg.lineTo(x, 128 - edge(x, k) * (0.85 + rnd() * 0.3));
      for (let x = 250; x >= 0; x -= 5) bg.lineTo(x, 128 + edge(x, k * 0.6) * (0.8 + rnd() * 0.4));
      bg.fill();
    }
    for (let i = 0; i < 260; i++) {
      const x = rnd() * 246;
      bg.fillStyle = 'rgba(236,241,252,0.7)';
      bg.beginPath();
      bg.ellipse(x, 128 + (rnd() - 0.62) * edge(x, 1.5), 2 + rnd() * 5, 2 + rnd() * 4, 0, 0, 6.283);
      bg.fill();
    }
  }
  const boughMap = new THREE.CanvasTexture(bc);
  boughMap.colorSpace = THREE.SRGBColorSpace;
  boughMap.anisotropy = 4;

  const pos = [],
    uv = [],
    nrm = [],
    idx = [];
  const card = (a, y, L, W, droop, vertical) => {
    const ca = Math.cos(a),
      sa = Math.sin(a),
      cd = Math.cos(droop),
      sd = Math.sin(droop),
      base = pos.length / 3;
    for (const [x, w] of [
      [0, -0.5],
      [1, -0.5],
      [1, 0.5],
      [0, 0.5],
    ]) {
      const yy = vertical ? w * W : 0,
        zz = vertical ? 0 : w * W,
        xx = x * L + 0.05;
      const rad = xx * cd + yy * sd,
        upv = -xx * sd + yy * cd;
      pos.push(rad * ca - zz * sa, y + upv, rad * sa + zz * ca);
      uv.push(x, w + 0.5);
      nrm.push(ca * 0.75, 0.66, sa * 0.75); // soft, outward-and-up shading
    }
    idx.push(base, base + 1, base + 2, base, base + 2, base + 3);
  };
  for (let k = 0; k < 15; k++) {
    const t = k / 14,
      y = 2.0 + t * 8.6,
      L = 2.9 * Math.pow(1 - t, 0.85) + 0.4,
      droop = 0.5 - t * 1.1,
      a0 = rnd() * 6.28;
    for (let b = 0; b < 5; b++) {
      const a = a0 + b * 1.2566 + (rnd() - 0.5) * 0.5,
        l = L * (0.8 + rnd() * 0.35);
      card(a, y + (rnd() - 0.5) * 0.3, l, l * 0.62, droop, false);
      card(a, y + (rnd() - 0.5) * 0.3, l, l * 0.5, droop, true);
    }
  }
  let treeMap = boughMap;
  if (real) {
    // English broadleaf: a rounded crown made of leaf cards, in place of the pine boughs
    pos.length = uv.length = nrm.length = idx.length = 0;
    const [lc, lg] = canvas2d(256, 256);
    for (let i = 0; i < 760; i++) {
      const a = rnd() * 6.283,
        r = Math.sqrt(rnd()) * 116,
        l = (20 + rnd() * 42) | 0;
      lg.fillStyle = `rgb(${(l * 0.8) | 0},${l + 30},${(l * 0.42) | 0})`;
      lg.beginPath();
      lg.ellipse(
        128 + Math.cos(a) * r,
        128 + Math.sin(a) * r * 0.88,
        5 + rnd() * 7,
        3 + rnd() * 4,
        rnd() * 3.14,
        0,
        6.283,
      );
      lg.fill();
    }
    treeMap = new THREE.CanvasTexture(lc);
    treeMap.colorSpace = THREE.SRGBColorSpace;
    treeMap.anisotropy = 4;
    const C = new V3(0, 7, 0),
      quad = (corners) => {
        const base = pos.length / 3;
        corners.forEach(([x, y, z], k) => {
          pos.push(x, y, z);
          uv.push(k === 0 || k === 3 ? 0 : 1, k < 2 ? 0 : 1);
          const n = new V3(x, y + 1.5, z).sub(C).normalize();
          nrm.push(n.x, n.y, n.z); // shade it like a ball, not a set of cards
        });
        idx.push(base, base + 1, base + 2, base, base + 2, base + 3);
      };
    for (const a of [0, 1.047, 2.094]) {
      const cx = Math.cos(a) * 4.2,
        cz = Math.sin(a) * 4.2;
      quad([
        [-cx, 3.2, -cz],
        [cx, 3.2, cz],
        [cx, 10.8, cz],
        [-cx, 10.8, -cz],
      ]);
    }
    for (const y of [5.6, 8.2])
      quad([
        [-3.7, y, -3.7],
        [3.7, y, -3.7],
        [3.7, y, 3.7],
        [-3.7, y, 3.7],
      ]);
  }
  const folGeo = new THREE.BufferGeometry();
  folGeo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  folGeo.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  folGeo.setAttribute('normal', new THREE.Float32BufferAttribute(nrm, 3));
  folGeo.setIndex(idx);
  const folMat = new THREE.MeshStandardMaterial({
    map: treeMap,
    alphaTest: 0.4,
    side: THREE.DoubleSide,
    roughness: 0.9,
  });
  folMat.onBeforeCompile = (s) => {
    s.uniforms.uTime = uTime;
    s.vertexShader =
      'uniform float uTime;\n' +
      s.vertexShader.replace(
        '#include <begin_vertex>',
        `#include <begin_vertex>
      #ifdef USE_INSTANCING
        vec4 wp = instanceMatrix * vec4(0., 0., 0., 1.);
        transformed.x += sin(uTime * 1.1 + wp.x * 0.13 + wp.z * 0.09) * 0.022 * position.y;
        transformed.z += sin(uTime * 0.9 + wp.z * 0.11) * 0.016 * position.y;
      #endif`,
      );
    s.fragmentShader = s.fragmentShader.replace(
      '#include <normal_fragment_begin>',
      THREE.ShaderChunk.normal_fragment_begin.replace(/gl_FrontFacing \? 1\.0 : - ?1\.0/, '1.0'),
    );
  };
  const trunkGeo = real
    ? new THREE.CylinderGeometry(0.16, 0.3, 5.2, 6).translate(0, 2.6, 0)
    : new THREE.CylinderGeometry(0.04, 0.25, 10.8, 6).translate(0, 5.4, 0);
  const spots = [];
  const built = new Set(),
    cellKey = (x, z) => Math.floor(x / 10) * 4096 + Math.floor(z / 10);
  if (real) {
    for (const [bx, bz, w] of real.buildings)
      for (let dx = -w / 2 - 4; dx <= w / 2 + 4; dx += 10)
        for (let dz = -w / 2 - 4; dz <= w / 2 + 4; dz += 10) built.add(cellKey(bx + dx, bz + dz));
    for (const [x, z] of real.trees) {
      const nr = nearRoad(x, z);
      if ((!nr || nr.d > 5.5) && !real.water(x, z)) spots.push([x, meshH(x, z), z]);
    } // mapped street and field trees
  }
  // A survey course's trees go where the map says there is woodland. If there's little of it, they cover it
  // densely; if there's a lot (a forest park), the same number spread over it would stand far apart, so they are
  // planted near the road instead, thinning with distance, where riders see them.
  const BUDGET = real ? 26000 : 7000;
  let alongRoad = false;
  if (real) {
    let wooded = 0,
      all = 0;
    for (let x = -TS * 0.39; x < TS * 0.39; x += 50)
      for (let z = -TS * 0.39; z < TS * 0.39; z += 50, all++) if (real.wood(x, z)) wooded++;
    const km2 = (wooded / all) * ((TS * 0.78) / 1000) ** 2;
    alongRoad = km2 > 0 && BUDGET / km2 < 3000; // trees per km² of woodland if spread evenly
  }
  for (let n = 0; alongRoad && n < 600000 && spots.length < BUDGET; n++) {
    const i = Math.floor(rnd() * N),
      side = rnd() < 0.5 ? -1 : 1,
      d = Math.min(1500, 11 - Math.log(1 - rnd()) * 150), // mostly close, sometimes far
      j = (rnd() - 0.5) * 1.5,
      x = P[i].x + R[i].x * side * d + T[i].x * j,
      z = P[i].z + R[i].z * side * d + T[i].z * j;
    if (Math.abs(x) > TS * 0.48 || Math.abs(z) > TS * 0.48) continue;
    const nr = nearRoad(x, z);
    if ((nr && nr.d < 11) || !real.wood(x, z) || real.water(x, z) || built.has(cellKey(x, z))) continue; // another stretch of road
    spots.push([x, meshH(x, z), z]);
  }
  for (let n = 0; !alongRoad && n < (real ? 320000 : 70000) && spots.length < BUDGET; n++) {
    const x = (rnd() - 0.5) * TS * 0.78,
      z = (rnd() - 0.5) * TS * 0.78,
      nr = nearRoad(x, z),
      d = nr ? nr.d : 999;
    if (d < 11) continue;
    if (chalets.some((c) => (c[0] - x) ** 2 + (c[1] - z) ** 2 < 170)) continue;
    const forest = fbm(x / 140 + 3, z / 140 + 7, 3);
    if (real) {
      // trees where the map says there is woodland, and never on a building or in water
      if (!real.wood(x, z) || real.water(x, z) || built.has(cellKey(x, z))) continue;
    } else if (!(forest > 0.53 || (d < 55 && rnd() < (XMAS ? 0.42 : 0.1)))) continue;
    const y = meshH(x, z);
    if (!real && y > 240) continue;
    spots.push([x, y, z]);
  }
  const trunkMat = new THREE.MeshStandardMaterial({ color: 0x33251a, roughness: 1 });
  const m4 = new THREE.Matrix4(),
    q = new THREE.Quaternion(),
    up = new V3(0, 1, 0),
    sc = new V3(),
    ps = new V3(),
    col = new THREE.Color();
  const mats = new Float32Array(spots.length * 16),
    cols = new Float32Array(spots.length * 3);
  spots.forEach(([x, y, z], i) => {
    const s = 0.9 + rnd() * 0.9;
    ps.set(x, y - 0.3, z);
    q.setFromAxisAngle(up, rnd() * 6.283);
    sc.set(s * (0.85 + rnd() * 0.3), s, s * (0.85 + rnd() * 0.3));
    m4.compose(ps, q, sc).toArray(mats, i * 16);
    if (XMAS && xl.p.length < 110000 * 3) {
      // fairy lights wound round the trees beside the road
      const nr = nearRoad(x, z);
      if (nr && nr.d < 70 && (nr.d < 45 || rnd() < 0.6)) {
        const many = rnd() < 0.4,
          a0 = rnd() * 6.283,
          w = (s * (sc.x + sc.z)) / (2 * s);
        for (let k = 0; k < 96; k++) {
          const t = (k + rnd() * 0.6) / 96,
            rad = (2.9 * Math.pow(1 - t, 0.85) + 0.4) * 0.74 * w,
            a = a0 + t * 58;
          xl.p.push(x + Math.cos(a) * rad, y - 0.3 + (2.0 + t * 8.6) * s - 0.25 * rad, z + Math.sin(a) * rad);
          xl.c.push(...(many ? XL_COLS[(rnd() * XL_COLS.length) | 0] : XL_COLS[0]));
        }
      }
    }
    col.setRGB(0.7 + rnd() * 0.3, 0.75 + rnd() * 0.25, 0.6 + rnd() * 0.3).toArray(cols, i * 3);
  });
  // Drawn in tiles (250 m, or larger on a large course), so the camera, and the sun's shadow (which covers only the ground round the rider), can each
  // skip the tiles they can't see. The trees were placed above in the same order as ever; only now are they sorted.
  const TILE = Math.max(250, (TS * 0.78) / 24), // larger on a large course: at most about 24 × 24 tiles
    tiles = new Map();
  spots.forEach(([x, , z], i) => {
    const key = Math.floor(x / TILE) * 4096 + Math.floor(z / TILE);
    if (!tiles.has(key)) tiles.set(key, []);
    tiles.get(key).push(i);
  });
  for (const list of tiles.values()) {
    const fol = new THREE.InstancedMesh(folGeo, folMat, list.length),
      trunk = new THREE.InstancedMesh(trunkGeo, trunkMat, list.length);
    list.forEach((i, k) => {
      m4.fromArray(mats, i * 16);
      fol.setMatrixAt(k, m4);
      trunk.setMatrixAt(k, m4);
      fol.setColorAt(k, col.fromArray(cols, i * 3));
    });
    for (const m of [fol, trunk]) {
      m.computeBoundingSphere();
      m.userData.all = list.length;
      m.castShadow = true;
      m.receiveShadow = true;
      scene.add(m);
    }
    crownTiles.push(fol);
    trunkTiles.push(trunk);
    fol.count = trunk.count = Math.ceil(list.length * treeShare);
  }
}
