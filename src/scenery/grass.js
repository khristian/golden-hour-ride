// Grass along the verge, built in patches; only the patches near the rider are drawn.
import * as THREE from 'three';
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js';
import { canvas2d } from '../util/dom.js';
import { makeRandom } from '../util/random.js';
import { uTime } from '../uniforms.js';
import { scene } from '../render/renderer.js';
import { HIDE, LANE_F, N, P, R, T, halfWidth, onOtherRoad } from '../course/road.js';
import { meshH } from '../course/terrain.js';
import { XMAS, real } from '../course/course.js';
import { onQuality } from '../render/quality.js';

const V3 = THREE.Vector3;
const rnd = makeRandom('grass');

function grassTex() {
  const [c, g] = canvas2d(256, 256);
  for (let i = 0; i < 36; i++) {
    const x = 20 + rnd() * 216,
      h = 110 + rnd() * 140,
      lean = (rnd() - 0.5) * 90,
      w = 5 + rnd() * 5;
    const gr = g.createLinearGradient(0, 256, 0, 256 - h);
    gr.addColorStop(0, '#23360f');
    gr.addColorStop(0.6, '#5b7824');
    gr.addColorStop(1, rnd() < 0.45 ? '#cdb968' : '#90a43c');
    g.fillStyle = gr;
    g.beginPath();
    g.moveTo(x - w / 2, 256);
    g.quadraticCurveTo(x + lean * 0.3, 256 - h * 0.6, x + lean, 256 - h);
    g.quadraticCurveTo(x + lean * 0.3 + w * 0.4, 256 - h * 0.6, x + w / 2, 256);
    g.fill();
  }
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}
export const tuftGeo = (() => {
  const parts = [0, 1, 2, 3].map((k) => new THREE.PlaneGeometry(1, 1).translate(0, 0.5, 0).rotateY((k * Math.PI) / 2));
  const g = mergeGeometries(parts),
    n = g.attributes.normal;
  for (let i = 0; i < n.count; i++) n.setXYZ(i, 0, 1, 0); // light it like the ground it grows from
  return g;
})();
export const grassMat = new THREE.MeshStandardMaterial({ map: grassTex(), alphaTest: 0.45, roughness: 1 });
grassMat.onBeforeCompile = (s) => {
  s.uniforms.uTime = uTime;
  s.vertexShader =
    'uniform float uTime;\n' +
    s.vertexShader.replace(
      '#include <begin_vertex>',
      `#include <begin_vertex>
    #ifdef USE_INSTANCING
      vec4 wp = instanceMatrix * vec4(0., 0., 0., 1.);
      float w = sin(uTime * 1.7 + wp.x * 0.35 + wp.z * 0.27) * 0.16 + sin(uTime * 3.3 + wp.x * 1.3) * 0.05;
      transformed.x += w * uv.y; transformed.z += w * 0.6 * uv.y;
    #endif`,
    );
};
export const chunks = [];
{
  const PER = 40,
    COUNT = 7000,
    m4 = new THREE.Matrix4(),
    q = new THREE.Quaternion(),
    up = new V3(0, 1, 0),
    sc = new V3(),
    ps = new V3(),
    col = new THREE.Color();
  const build = (c0) => {
    const rnd = makeRandom(`grass patch ${c0}`); // seeded by where the patch is, not when it is built
    const mesh = new THREE.InstancedMesh(tuftGeo, grassMat, COUNT);
    for (let k = 0; k < COUNT; k++) {
      const i = c0 + Math.floor(rnd() * PER),
        side = rnd() < 0.5 && LANE_F[i] < 0.5 ? -1 : 1, // in a lane of a shared road, the other lane is on the left
        hw = halfWidth(i),
        d = hw + 0.05 + Math.pow(rnd(), 1.6) * 12.5,
        j = (rnd() - 0.5) * 1.5;
      const x = P[i].x + R[i].x * side * d + T[i].x * j,
        z = P[i].z + R[i].z * side * d + T[i].z * j;
      let y = meshH(x, z);
      if (d < hw + 3.3) y = Math.max(y, P[i].y + T[i].y * j - (0.72 * (d - hw)) / 3.3);
      const mown = real?.hasGolf && real.golf(x, z), // a golf course: short grass by the road
        tall = (0.28 + rnd() * 0.5 + (d > 5 ? rnd() * 0.25 : 0)) * (mown ? 0.3 : 1);
      ps.set(x, y - 0.03, z);
      q.setFromAxisAngle(up, rnd() * 6.283);
      sc.set(0.5 + rnd() * 0.5, tall, 0.5 + rnd() * 0.5);
      // none on water, where another pass draws the verge, or on another stretch's road (at a junction, a crossing)
      if ((real?.hasWater && real.water(x, z)) || HIDE[i] > 0.5 || onOtherRoad(x, z, i)) sc.setScalar(0);
      mesh.setMatrixAt(k, m4.compose(ps, q, sc));
      mesh.setColorAt(k, col.setHSL(0.19 + rnd() * 0.07, 0.25 + rnd() * 0.25, 0.5 + rnd() * 0.25));
    }
    mesh.computeBoundingSphere(); // a patch is 60 m of verge: skipped when it's out of view
    mesh.count = Math.round(COUNT * share); // the tufts were placed at random, so the first ones are spread evenly
    mesh.receiveShadow = true;
    scene.add(mesh);
    return mesh;
  };
  if (!XMAS)
    for (let c0 = 0; c0 + PER <= N; c0 += PER) chunks.push({ c: P[c0 + PER / 2], mesh: null, build: () => build(c0) });
  // lower quality draws fewer tufts in each patch
  let share = 1;
  onQuality((q) => {
    share = q.vergeDensity;
    for (const c of chunks) if (c.mesh) c.mesh.count = Math.round(COUNT * share);
  });
}
