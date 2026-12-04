// The road surface and its verges.
import * as THREE from 'three';
import { canvas2d } from '../util/dom.js';
import { makeRandom } from '../util/random.js';
import { uRain, uTime } from '../uniforms.js';
import { MAX_ANISO, scene } from '../render/renderer.js';
import { imgAsphalt, imgAsphaltN, imgGravel, imgTex } from '../render/textures.js';
import { HIDE, LANE_F, LEN, N, P, R, SHARED, halfWidth, onOtherRoad } from '../course/road.js';
import { XMAS } from '../course/course.js';

const rnd = makeRandom('roadway');

const TILES = Math.round(LEN / 12);
// A strip along the road from offA to offB metres right of the line, dyA and dyB above it. Each argument may be a
// function of the sample (for shared roads, whose width changes along them).
function strip(offA, dyA, offB, dyB, uA, uB, vTiles) {
  const pos = new Float32Array((N + 1) * 6),
    uv = new Float32Array((N + 1) * 4),
    idx = new Uint32Array(N * 6),
    args = [offA, dyA, offB, dyB, uA, uB];
  for (let i = 0; i <= N; i++) {
    const j = i % N,
      p = P[j],
      r = R[j];
    [offA, dyA, offB, dyB, uA, uB] = args.map((a) => (typeof a === 'function' ? a(j) : a));
    pos.set([p.x + r.x * offA, p.y + dyA, p.z + r.z * offA, p.x + r.x * offB, p.y + dyB, p.z + r.z * offB], i * 6);
    uv.set([uA, (i / N) * vTiles, uB, (i / N) * vTiles], i * 4);
    if (i < N) idx.set([2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 1, 2 * i + 3, 2 * i + 2], i * 6);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  g.setIndex(new THREE.BufferAttribute(idx, 1));
  g.computeVertexNormals();
  return g;
}
function asphaltTex() {
  const W = 1024,
    Hh = 2048,
    [c, g] = canvas2d(W * 2, Hh * 2);
  g.scale(2, 2);
  for (let x = 0; x < W; x += 439) for (let y = 0; y < Hh; y += 512) g.drawImage(imgAsphalt, x, y, 439, 512); // 3 m scan tiles
  g.fillStyle = 'rgba(8,8,12,0.22)';
  g.fillRect(0, 0, W, Hh); // damp
  for (const x of [0.2, 0.36, 0.64, 0.8]) {
    // darker wheel tracks
    const gr = g.createLinearGradient((x - 0.06) * W, 0, (x + 0.06) * W, 0);
    gr.addColorStop(0, 'rgba(0,0,0,0)');
    gr.addColorStop(0.5, 'rgba(0,0,0,0.17)');
    gr.addColorStop(1, 'rgba(0,0,0,0)');
    g.fillStyle = gr;
    g.fillRect((x - 0.06) * W, 0, 0.12 * W, Hh);
  }
  for (let i = 0; i < 3; i++) {
    // repair patches
    const w = 120 + rnd() * 200,
      h = 200 + rnd() * 400;
    g.fillStyle = 'rgba(18,18,20,0.13)';
    g.fillRect(rnd() * (W - w), rnd() * (Hh - h), w, h);
  }
  g.lineCap = 'round';
  for (let i = 0; i < 14; i++) {
    // cracks
    let x = rnd() * W,
      y = rnd() * Hh,
      a = rnd() * 6.28;
    g.strokeStyle = 'rgba(10,10,12,0.75)';
    g.lineWidth = 1 + rnd() * 2;
    g.beginPath();
    g.moveTo(x, y);
    for (let k = 0, n = 20 + rnd() * 50; k < n; k++) {
      a += (rnd() - 0.5) * 1.1;
      x += Math.cos(a) * 9;
      y += Math.sin(a) * 9;
      g.lineTo(x, y);
    }
    g.stroke();
  }
  g.fillStyle = 'rgba(224,220,206,0.92)'; // paint
  g.fillRect(36, 0, 16, Hh);
  g.fillRect(972, 0, 16, Hh);
  g.fillRect(505, 0, 14, Hh / 3);
  for (let i = 0; i < 6000; i++) {
    // worn paint
    const s = 1 + rnd() * 3;
    g.fillStyle = 'rgba(72,72,76,0.7)';
    g.fillRect([36, 972, 505][i % 3] + rnd() * 16, rnd() * Hh, s, s * (1 + rnd() * 3));
  }
  if (XMAS) {
    // snow ploughed to the edges, slush between the wheel tracks
    for (const [x0, x1] of [
      [0, 150],
      [W, W - 150],
    ]) {
      const gr = g.createLinearGradient(x0, 0, x1, 0);
      gr.addColorStop(0, 'rgba(226,232,242,1)');
      gr.addColorStop(0.45, 'rgba(214,222,234,0.85)');
      gr.addColorStop(1, 'rgba(214,222,234,0)');
      g.fillStyle = gr;
      g.fillRect(Math.min(x0, x1), 0, 150, Hh);
    }
    for (let i = 0; i < 2600; i++) {
      const edge = rnd() < 0.7,
        x = edge ? (rnd() < 0.5 ? rnd() * 190 : W - rnd() * 190) : 440 + rnd() * 150,
        r = 3 + rnd() * (edge ? 16 : 9);
      g.fillStyle = `rgba(222,229,240,${edge ? 0.5 : 0.22})`;
      g.beginPath();
      g.ellipse(x, rnd() * Hh, r, r * (1.5 + rnd() * 2.5), 0, 0, 6.283);
      g.fill();
    }
  }
  const t = new THREE.CanvasTexture(c);
  t.wrapT = THREE.RepeatWrapping;
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = MAX_ANISO;
  return t;
}
function wetTex() {
  // roughness: mostly damp, with glassy standing water in the ruts and at the edges
  const S = 512,
    [c, g] = canvas2d(S, S);
  g.fillStyle = '#bdbdbd';
  g.fillRect(0, 0, S, S);
  for (let i = 0; i < 26; i++) {
    const edge = rnd() < 0.7,
      x = (edge ? (rnd() < 0.5 ? 0.04 + rnd() * 0.2 : 0.76 + rnd() * 0.2) : rnd()) * S;
    const y = 70 + rnd() * (S - 140),
      r = 8 + rnd() * 20;
    const gr = g.createRadialGradient(x, y, 0, x, y, r);
    gr.addColorStop(0, 'rgba(70,70,70,0.9)');
    gr.addColorStop(0.4, 'rgba(70,70,70,0.6)');
    gr.addColorStop(1, 'rgba(70,70,70,0)');
    g.fillStyle = gr;
    g.fillRect(x - r, y - r, r * 2, r * 2);
  }
  const t = new THREE.CanvasTexture(c);
  t.wrapT = THREE.RepeatWrapping;
  t.anisotropy = MAX_ANISO;
  t.repeat.set(1, Math.round(TILES / 3) / TILES);
  return t;
}
const asphaltMap = asphaltTex();
const asphaltNormal = imgTex(imgAsphaltN);
asphaltNormal.repeat.set(7 / 3, 4);
// Shared roads: one lane draws the right half of the road (the texture from u 0.5), so the two directions meet at the
// centre line; a road ridden again draws nothing (no width), the first pass having drawn it.
const shown = (i) => 1 - HIDE[i];
const roadGeo = SHARED
  ? strip(
      (i) => -halfWidth(i) * shown(i),
      0,
      (i) => halfWidth(i) * shown(i),
      0,
      (i) => 0.5 * LANE_F[i],
      1,
      TILES,
    )
  : strip(-3.5, 0, 3.5, 0, 0, 1, TILES);
if (SHARED) {
  // how much of a lane each vertex is: the shader paints the centre line solid there, as the two directions' dashes
  // wouldn't line up
  const lane = new Float32Array((N + 1) * 2);
  for (let i = 0; i <= N; i++) lane.fill(LANE_F[i % N], i * 2, i * 2 + 2);
  roadGeo.setAttribute('lane', new THREE.BufferAttribute(lane, 1));
}
export const road = new THREE.Mesh(
  roadGeo,
  new THREE.MeshStandardMaterial({
    map: asphaltMap,
    roughnessMap: wetTex(),
    roughness: 1,
    metalness: 0,
    normalMap: asphaltNormal,
    normalScale: new THREE.Vector2(1.2, 1.2),
    envMapIntensity: 1,
  }),
);
road.receiveShadow = true;
scene.add(road);
road.material.onBeforeCompile = (s) => {
  // rain rings: each small cell of road gets a ripple that spreads and fades
  s.uniforms.uTime = uTime;
  s.uniforms.uRain = uRain;
  s.vertexShader =
    (SHARED ? 'attribute float lane; varying float vLane;\n' : '') +
    'varying vec3 vWp;\n' +
    s.vertexShader.replace(
      '#include <begin_vertex>',
      '#include <begin_vertex>\n vWp = (modelMatrix * vec4(transformed, 1.)).xyz;' + (SHARED ? ' vLane = lane;' : ''),
    );
  if (SHARED)
    s.fragmentShader =
      'varying float vLane;\n' +
      s.fragmentShader.replace(
        '#include <map_fragment>',
        `#include <map_fragment>
    if (vLane > 0.5 && vMapUv.x < 0.507) diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.75, 0.72, 0.64), 0.92);`,
      );
  s.fragmentShader =
    `uniform float uTime, uRain; varying vec3 vWp;
    vec2 rip(vec2 p, float t){
      vec2 i = floor(p), f = fract(p) - 0.5;
      float h1 = fract(sin(dot(i, vec2(127.1, 311.7))) * 43758.5453), h2 = fract(h1 * 57.31 + 0.37);
      float life = fract(t * (0.7 + h2 * 0.6) + h1 * 7.);
      vec2 d = f - (vec2(h1, h2) - 0.5) * 0.24; float r = length(d) + 1e-4, R = life * 0.36;
      return d / r * sin((r - R) * 60.) * exp(-pow((r - R) * 14., 2.)) * (1. - life);
    }
  ` +
    s.fragmentShader.replace(
      '#include <normal_fragment_maps>',
      `#include <normal_fragment_maps>
    if (uRain > 0.01) {
      vec2 rp = rip(vWp.xz * 3.2, uTime) + rip(vWp.xz * 2.1 + 13.7, uTime * 0.9 + 3.);
      normal = normalize(normal + (viewMatrix * vec4(rp.x, 0., rp.y, 0.)).xyz * 0.5 * uRain * smoothstep(40., 8., length(vViewPosition)));
    }`,
    );
};

function shoulderTex() {
  const [c, g] = canvas2d(512, 512);
  g.drawImage(imgGravel, 0, 0, 512, 512);
  const gr = g.createLinearGradient(0, 0, 512, 0); // gravel at the road edge, overgrown further out
  gr.addColorStop(0, 'rgba(40,38,28,0.35)');
  gr.addColorStop(0.3, 'rgba(46,58,24,0.8)');
  gr.addColorStop(1, 'rgba(44,62,22,1)');
  g.fillStyle = gr;
  g.fillRect(0, 0, 512, 512);
  if (XMAS) {
    // a snowbank
    g.fillStyle = '#b4bccb';
    g.fillRect(0, 0, 512, 512);
    for (let i = 0; i < 1500; i++) {
      const l = (168 + rnd() * 40) | 0;
      g.fillStyle = `rgba(${l},${l + 5},${l + 16},0.5)`;
      g.fillRect(rnd() * 512, rnd() * 512, 2 + rnd() * 10, 2 + rnd() * 6);
    }
  }
  const t = new THREE.CanvasTexture(c);
  t.wrapT = THREE.RepeatWrapping;
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = MAX_ANISO;
  return t;
}
const shoulderMat = new THREE.MeshStandardMaterial({ map: shoulderTex(), roughness: 1 });
// Shared roads: the verges follow the road's edge; the left one goes where the line runs in a lane (the other lane is
// there), and both go where the road is drawn by another pass.
// How much of a verge 3.3 m wide, from `from` metres right of the line (left if side is -1), is clear of another
// stretch's road: where two stretches meet, the verge stops short of the other road instead of lying across it.
const VERGE = 3.3;
const clear = (side, from) => {
  const out = new Float32Array(N);
  for (let i = 0; i < N; i++) {
    let w = 0;
    for (; w < VERGE; w += 0.5) {
      const d = from(i) + w;
      if (onOtherRoad(P[i].x + R[i].x * side * d, P[i].z + R[i].z * side * d, i, 0)) break;
    }
    out[i] = Math.min(w, VERGE) / VERGE; // the share of the verge drawn
  }
  return out;
};
const clearR = clear(1, (i) => (SHARED ? halfWidth(i) : 3.5)),
  clearL = clear(-1, (i) => (SHARED ? halfWidth(i) : 3.5));
const right = SHARED
  ? strip(
      (i) => halfWidth(i) * shown(i),
      0.005,
      (i) => (halfWidth(i) + VERGE * clearR[i]) * shown(i),
      (i) => -0.72 * clearR[i] * shown(i),
      0,
      (i) => clearR[i],
      LEN / 5,
    )
  : strip(
      3.5,
      0.005,
      (i) => 3.5 + VERGE * clearR[i],
      (i) => -0.72 * clearR[i],
      0,
      (i) => clearR[i],
      LEN / 5,
    );
const leftShown = (i) => shown(i) * (1 - LANE_F[i]) * clearL[i];
const left = SHARED
  ? strip(
      (i) => -halfWidth(i) - VERGE * leftShown(i),
      (i) => -0.72 * leftShown(i),
      (i) => -halfWidth(i),
      0.005,
      (i) => clearL[i],
      0,
      LEN / 5,
    )
  : strip(
      (i) => -3.5 - VERGE * clearL[i],
      (i) => -0.72 * clearL[i],
      -3.5,
      0.005,
      (i) => clearL[i],
      0,
      LEN / 5,
    );
for (const g of [left, right]) {
  const m = new THREE.Mesh(g, shoulderMat);
  m.receiveShadow = true;
  scene.add(m);
}
