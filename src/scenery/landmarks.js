// Landmarks (scenery.json's landmarks): famous buildings in their real place, size and height, in white stone, with a
// simple shape where a box would not be recognised. They stand however near the road (the ordinary buildings keep
// back from it), and the builder leaves out the ordinary buildings on their footprints. Their names come up as
// banners (course.json's markers).
import * as THREE from 'three';
import { canvas2d } from '../util/dom.js';
import { scene } from '../render/renderer.js';
import { real } from '../course/course.js';
import { meshH } from '../course/terrain.js';

const stone = new THREE.MeshStandardMaterial({ color: 0xebe5d8, roughness: 0.72 }),
  shade = new THREE.MeshStandardMaterial({ color: 0xcfc8b8, roughness: 0.8 }); // roofs, plinths: a little darker
const V = THREE.Vector3;

// A facade of tall windows, or of three great arches (Union Station), as a texture across a wall `len` metres long:
// the windows repeat every 45 m or so, and the arches stand once, in the middle.
function facade(arches, len = 45) {
  const [c, g] = canvas2d(1024, 256);
  g.fillStyle = '#ebe5d8';
  g.fillRect(0, 0, 1024, 256);
  g.fillStyle = '#5d5a52';
  if (arches)
    for (const cx of [362, 512, 662]) {
      g.beginPath();
      g.moveTo(cx - 52, 236);
      g.lineTo(cx - 52, 120);
      g.arc(cx, 120, 52, Math.PI, 0);
      g.lineTo(cx + 52, 236);
      g.fill();
    }
  for (let x = 30; x < 1000; x += 46) {
    if (arches && x > 290 && x < 730) continue;
    g.fillRect(x, 70, 18, 46);
    g.fillRect(x, 150, 18, 46);
  }
  g.fillStyle = '#d6cfbf';
  g.fillRect(0, 0, 1024, 18); // the cornice
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  if (!arches) {
    t.wrapS = THREE.RepeatWrapping;
    t.repeat.x = Math.max(1, Math.round(len / 45));
  }
  return new THREE.MeshStandardMaterial({ map: t, roughness: 0.72 });
}
// the materials of a box w long and d across: walls of windows, a darker roof
const walls = (w, d) => [facade(false, d), facade(false, d), shade, stone, facade(false, w), facade(false, w)];

const box = (w, h, d, y, mat = stone) => {
  const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
  m.position.y = y + h / 2;
  return m;
};
const drum = (r, h, y, mat = stone, sides = 32) => {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, sides), mat);
  m.position.y = y + h / 2;
  return m;
};
const dome = (r, h, y) => {
  const m = new THREE.Mesh(new THREE.SphereGeometry(r, 32, 12, 0, Math.PI * 2, 0, Math.PI / 2), stone);
  m.scale.y = h / r;
  m.position.y = y;
  return m;
};
const colonnade = (r, h, y, n) => {
  const g = new THREE.Group(),
    col = new THREE.CylinderGeometry(r * 0.035, r * 0.04, h, 8);
  for (let k = 0; k < n; k++) {
    const a = (k / n) * Math.PI * 2,
      m = new THREE.Mesh(col, stone);
    m.position.set(Math.cos(a) * r, y + h / 2, Math.sin(a) * r);
    g.add(m);
  }
  return g;
};

// Each shape in the landmark's own frame: x along its length w, z across it (d), from the ground up to h.
const SHAPES = {
  box: ({ w, d, h }) => [box(w, h, d, 0, walls(w, d))],
  obelisk: ({ w, d, h }) => {
    const side = Math.min(w, d), // the shaft tapers to six tenths of its base; a pyramid caps it
      shaft = new THREE.Mesh(new THREE.CylinderGeometry(side * 0.6 * 0.707, side * 0.707, h * 0.9, 4), stone),
      cap = new THREE.Mesh(new THREE.ConeGeometry(side * 0.6 * 0.707, h * 0.1, 4), stone);
    shaft.rotation.y = cap.rotation.y = Math.PI / 4;
    shaft.position.y = h * 0.45;
    cap.position.y = h * 0.95;
    return [shaft, cap];
  },
  dome: ({ w, d, h }) => {
    const r = Math.min(w, d) * 0.42; // a ring of columns on steps, round a drum, under a low dome
    return [
      drum(r * 1.18, h * 0.1, 0, shade),
      colonnade(r, h * 0.36, h * 0.1, 26),
      drum(r * 0.82, h * 0.42, h * 0.1),
      drum(r * 1.03, h * 0.06, h * 0.46),
      dome(r * 0.86, h * 0.48, h * 0.52),
    ];
  },
  capitol: ({ w, d, h }) => {
    const r = w * 0.068; // long wings, a raised centre, and a drum of columns under a tall dome
    return [
      box(w, h * 0.27, d * 0.8, 0, walls(w, d * 0.8)),
      box(w * 0.32, h * 0.34, d, 0, walls(w * 0.32, d)),
      drum(r * 1.25, h * 0.04, h * 0.34, shade),
      colonnade(r * 1.15, h * 0.16, h * 0.38, 36),
      drum(r, h * 0.2, h * 0.38),
      drum(r * 0.9, h * 0.06, h * 0.58),
      dome(r * 0.9, h * 0.24, h * 0.64),
      drum(r * 0.16, h * 0.08, h * 0.86),
      drum(r * 0.05, h * 0.06, h * 0.94),
    ];
  },
  arches: ({ w, d, h }) => {
    const front = facade(true),
      ends = facade(false, d); // a long hall with three great arches in its middle, under a raised centre
    return [
      box(w, h * 0.72, d, 0, [ends, ends, shade, stone, front, front]),
      box(w * 0.3, h * 0.28, d * 0.75, h * 0.72, [stone, stone, shade, stone, stone, stone]),
    ];
  },
};

for (const lm of real?.landmarks ?? []) {
  if (lm.shape === 'none' || !SHAPES[lm.shape]) continue;
  const c = Math.cos(lm.ang),
    s = Math.sin(lm.ang);
  let lo = Infinity; // on the lowest ground under its footprint, so no corner floats
  for (const [u, v] of [
    [0, 0],
    [lm.w / 2, lm.d / 2],
    [lm.w / 2, -lm.d / 2],
    [-lm.w / 2, lm.d / 2],
    [-lm.w / 2, -lm.d / 2],
  ])
    lo = Math.min(lo, meshH(lm.x + u * c - v * s, lm.z + u * s + v * c));
  const g = new THREE.Group();
  for (const part of SHAPES[lm.shape](lm)) g.add(part);
  g.add(box(lm.w + 2, 0.6, lm.d + 2, -0.5, shade)); // a plinth, down into the ground
  g.position.copy(new V(lm.x, lo, lm.z));
  g.rotation.y = -lm.ang;
  g.traverse((o) => o.isMesh && (o.castShadow = o.receiveShadow = true));
  scene.add(g);
}
