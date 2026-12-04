// The ground: heights, colours, rock and snow.
import * as THREE from 'three';
import { fbm, ridged, smooth } from '../util/noise.js';
import { uSunAmt, uTime } from '../uniforms.js';
import { scene } from '../render/renderer.js';
import { imgGrass, imgGrassN, imgRock, imgTex } from '../render/textures.js';
import { sunDir, sunFlat } from '../render/sky.js';
import { XMAS, course, demH, dir, real } from './course.js';
import { nearRoad } from './road.js';
import { tileIndex } from './terrain-lod.js';
import { onQuality, quality } from '../render/quality.js';
import { FREEZE } from '../options.js';
import { MAX_ANISO } from '../render/renderer.js';
import { SETTINGS } from '../render/quality-levels.js';

function baseH(x, z) {
  if (real) return demH(x, z);
  const r = Math.hypot(x, z) || 1;
  let h = 40 + (fbm(x / 300 + 5, z / 300 + 9) - 0.5) * 110 + (fbm(x / 60, z / 60, 4) - 0.5) * 14;
  const gap = smooth(0.55, 0.95, (x * sunFlat.x + z * sunFlat.z) / r); // valley opens toward the sun
  h += (ridged(x / 120 + 7, z / 120 + 3, 3) - 0.25) * 14; // knolls and hollows on the near hills
  const mtn = smooth(720, 1500, r) * (1 - 0.92 * gap);
  h +=
    mtn *
    (90 +
      fbm(x / 420 + 40, z / 420, 5) * 400 +
      ridged(x / 300 + 11, z / 300 + 5) * 300 +
      ridged(x / 75, z / 75, 3) * 55);
  return h;
}
function terrainH(x, z) {
  const b = baseH(x, z),
    n = nearRoad(x, z);
  if (!n) return b;
  const k = real ? smooth(6, 34, n.d) : smooth(9, 62, n.d); // a real hillside keeps its shape closer to the road
  return (n.y - 0.6) * (1 - k) + b * k;
}
export const TS = real ? real.size : 3200,
  TG = real ? real.cells : 400,
  TC = TS / TG,
  TW = TG + 1;
export const H = new Float32Array(TW * TW);
export const tPos = new Float32Array(TW * TW * 3),
  tUv = new Float32Array(TW * TW * 2),
  tCol = new Float32Array(TW * TW * 3);
for (let iz = 0; iz < TW; iz++)
  for (let ix = 0; ix < TW; ix++) {
    const x = -TS / 2 + ix * TC,
      z = -TS / 2 + iz * TC,
      k = iz * TW + ix,
      h = terrainH(x, z);
    H[k] = h;
    tPos.set([x, h, z], k * 3);
    tUv.set([x / 4, z / 4], k * 2);
  }
const tIdx = new Uint32Array(TG * TG * 6);
for (let iz = 0, q = 0; iz < TG; iz++)
  for (let ix = 0; ix < TG; ix++) {
    const a = iz * TW + ix,
      b = a + TW,
      c = b + 1,
      d = a + 1;
    tIdx[q++] = a;
    tIdx[q++] = b;
    tIdx[q++] = d;
    tIdx[q++] = b;
    tIdx[q++] = c;
    tIdx[q++] = d;
  }
// Exact height of the rendered mesh (so grass and trees sit on it, not near it).
export function meshH(x, z) {
  const fx = (x + TS / 2) / TC,
    fz = (z + TS / 2) / TC;
  const ix = Math.min(TG - 1, Math.max(0, Math.floor(fx))),
    iz = Math.min(TG - 1, Math.max(0, Math.floor(fz)));
  const u = fx - ix,
    v = fz - iz,
    a = H[iz * TW + ix],
    b = H[(iz + 1) * TW + ix],
    c = H[(iz + 1) * TW + ix + 1],
    d = H[iz * TW + ix + 1];
  return u + v <= 1 ? a + (d - a) * u + (b - a) * v : c + (b - c) * (1 - u) + (d - c) * (1 - v);
}
export const tGeo = new THREE.BufferGeometry();
tGeo.setAttribute('position', new THREE.BufferAttribute(tPos, 3));
tGeo.setAttribute('uv', new THREE.BufferAttribute(tUv, 2));
tGeo.setIndex(new THREE.BufferAttribute(tIdx, 1));
tGeo.computeVertexNormals();
{
  const nrm = tGeo.attributes.normal.array,
    col = new THREE.Color();
  const gA = new THREE.Color(0.8, 0.95, 0.7),
    gB = new THREE.Color(1.3, 1.15, 0.75),
    white = new THREE.Color(1, 1, 1),
    tMix = new Float32Array(TW * TW * 2);
  for (let k = 0; k < TW * TW; k++) {
    const x = tPos[k * 3],
      h = tPos[k * 3 + 1],
      z = tPos[k * 3 + 2],
      ny = nrm[k * 3 + 1];
    const rk = smooth(0.86, 0.66, ny),
      sn = XMAS ? smooth(0.42, 0.72, ny) * 1.25 : smooth(330, 430, h) * smooth(0.5, 0.75, ny);
    col
      .copy(gA)
      .lerp(gB, smooth(0.3, 0.7, fbm(x / 45, z / 45, 3)))
      .lerp(white, rk); // tint the grass, leave rock alone
    if (XMAS) {
      const d = 0.9 + 0.2 * fbm(x / 30, z / 30, 3);
      col.setRGB(d, d, d * 1.04);
    } // drifts: faint light and shade across the snow
    tCol.set([col.r, col.g, col.b], k * 3);
    tMix.set([rk, sn], k * 2);
  }
  tGeo.setAttribute('color', new THREE.BufferAttribute(tCol, 3));
  tGeo.setAttribute('aMix', new THREE.BufferAttribute(tMix, 2));
  // Relief that reads from far away: gullies darker, crests lighter, and ridges casting long shadows across distant slopes.
  const shade = new Float32Array(TW * TW);
  for (let iz = 0; iz < TW; iz++)
    for (let ix = 0; ix < TW; ix++) {
      const k = iz * TW + ix,
        x = tPos[k * 3],
        h = H[k],
        z = tPos[k * 3 + 2];
      const around =
        H[iz * TW + Math.max(ix - 1, 0)] +
        H[iz * TW + Math.min(ix + 1, TG)] +
        H[Math.max(iz - 1, 0) * TW + ix] +
        H[Math.min(iz + 1, TG) * TW + ix];
      const cav = Math.min(1.2, Math.max(0.6, 1 - (around - 4 * h) * 0.06));
      tCol[k * 3] *= cav;
      tCol[k * 3 + 1] *= cav;
      tCol[k * 3 + 2] *= cav;
      let lit = 1,
        far = smooth(450, 650, Math.hypot(x, z));
      if (real) {
        const nr = nearRoad(x, z);
        far = smooth(120, 220, nr ? nr.d : 999);
      } // on a real course the road goes everywhere: bake wherever the live shadows can't reach
      if (far > 0)
        for (let t = 20; t < 1400; t += 22) {
          // walk toward the sun; does a ridge get in the way?
          const px = x + sunDir.x * t,
            pz = z + sunDir.z * t;
          if (Math.abs(px) > TS / 2 || Math.abs(pz) > TS / 2) break;
          lit = Math.min(lit, ((h + 3 + sunDir.y * t - meshH(px, pz)) / t) * 10);
          if (lit <= 0) {
            lit = 0;
            break;
          }
        }
      shade[k] = 1 - far * 0.58 * (1 - lit);
    }
  tGeo.setAttribute('aShade', new THREE.BufferAttribute(shade, 1));
}
// Woodland, per grid point, softened over its neighbours: from a distance wooded ground is drawn as a canopy, so a
// forested hillside reads as forest even where the trees are too few to cover it.
{
  const raw = new Float32Array(TW * TW),
    wood = new Float32Array(TW * TW);
  if (real) for (let k = 0; k < TW * TW; k++) raw[k] = real.wood(tPos[k * 3], tPos[k * 3 + 2]) ? 1 : 0;
  for (let iz = 0; iz < TW; iz++)
    for (let ix = 0; ix < TW; ix++) {
      let sum = 0,
        n = 0;
      for (let dz = -1; dz <= 1; dz++)
        for (let dx = -1; dx <= 1; dx++) {
          const jx = ix + dx,
            jz = iz + dz;
          if (jx < 0 || jz < 0 || jx > TG || jz > TG) continue;
          sum += raw[jz * TW + jx];
          n++;
        }
      wood[iz * TW + ix] = sum / n;
    }
  tGeo.setAttribute('aWood', new THREE.BufferAttribute(wood, 1));
}
// A mask from scenery.json per grid point, softened over its neighbours like the woods.
function softMask(at) {
  const raw = new Float32Array(TW * TW),
    out = new Float32Array(TW * TW);
  for (let k = 0; k < TW * TW; k++) raw[k] = at(tPos[k * 3], tPos[k * 3 + 2]) ? 1 : 0;
  for (let iz = 0; iz < TW; iz++)
    for (let ix = 0; ix < TW; ix++) {
      let sum = 0,
        n = 0;
      for (let dz = -1; dz <= 1; dz++)
        for (let dx = -1; dx <= 1; dx++) {
          const jx = ix + dx,
            jz = iz + dz;
          if (jx < 0 || jz < 0 || jx > TG || jz > TG) continue;
          sum += raw[jz * TW + jx];
          n++;
        }
      out[iz * TW + ix] = sum / n;
    }
  return new THREE.BufferAttribute(out, 1);
}
// Water (scenery.json's mask: lakes and rivers). It is drawn on the ground itself, which in a DTM is the water's flat
// surface: dark, smooth and still, so it mirrors the sky and the sun's glint, with a light ripple. Courses without
// water draw the ground exactly as before.
const WATER = !!real?.hasWater;
if (WATER) tGeo.setAttribute('aWater', softMask(real.water));
// Golf courses: mown grass, a fresher and more even green than the meadow, with the fairways, greens and tees mown
// shorter still, in stripes. Courses without golf draw the ground exactly as before.
const GOLF = !!real?.hasGolf;
if (GOLF) {
  tGeo.setAttribute('aGolf', softMask(real.golf));
  tGeo.setAttribute('aFair', softMask(real.fairway));
}
const rockMap = imgTex(imgRock, true);

// The ground from above (course.imagery, a photo covering the terrain square, north at the top): it takes over the
// ground's colour with distance, where the colour rules can't show fields, lakes and towns, and tints the ground near
// the rider a little, so a field that is yellow from afar isn't bright green underfoot. It loads after the ride starts
// and fades in. Courses without one draw the ground exactly as before (the shader has no photo code at all).
const PHOTO = !!course.imagery;
const uPhoto = { value: null },
  uPhotoAmt = { value: 0 }, // 0 until the photo arrives, then fading up to 1
  uPhotoNear = { value: new THREE.Vector2(200, 450) }, // from, to: metres over which the photo takes over
  uPhotoMean = { value: new THREE.Vector3(1, 1, 1) }, // its average colour, for the tint near the rider
  uPhotoGain = { value: 1 }; // brings its brightness to the ground's
let photoState = PHOTO ? 'loading' : 'none',
  photoAt = 0;
onQuality((q) => uPhotoNear.value.set(q.photoFrom, q.photoTo));
const PHOTO_FADE = 1500; // ms
const GROUND_LUM = 0.15; // the drawn ground's typical brightness (linear), which the photo's average is brought to
const toLinear = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
if (PHOTO) {
  const img = new Image();
  img.onload = () => {
    // a smaller copy where graphics memory is tight (photoSize), and the average colour from a tiny one
    const size = Math.min(img.width, SETTINGS[quality.level]?.photoSize ?? 4096);
    let src = img;
    if (size < img.width) {
      const c = document.createElement('canvas');
      c.width = c.height = size;
      c.getContext('2d').drawImage(img, 0, 0, size, size);
      src = c;
    }
    const tiny = document.createElement('canvas');
    tiny.width = tiny.height = 32;
    const g = tiny.getContext('2d', { willReadFrequently: true });
    g.drawImage(img, 0, 0, 32, 32);
    const px = g.getImageData(0, 0, 32, 32).data,
      mean = [0, 0, 0];
    for (let i = 0; i < px.length; i += 4) for (let b = 0; b < 3; b++) mean[b] += toLinear(px[i + b] / 255) / 1024;
    uPhotoMean.value.set(...mean);
    const lum = 0.2126 * mean[0] + 0.7152 * mean[1] + 0.0722 * mean[2];
    uPhotoGain.value = Math.min(2, Math.max(0.7, GROUND_LUM / Math.max(lum, 1e-3)));
    const t = new THREE.Texture(src);
    t.colorSpace = THREE.SRGBColorSpace;
    t.flipY = false; // row 0 is the north edge, at v = 0
    t.anisotropy = Math.min(8, MAX_ANISO);
    t.needsUpdate = true;
    uPhoto.value = t;
    photoState = 'fading';
    photoAt = performance.now();
  };
  img.onerror = () => {
    console.warn(`ride: could not load ${dir + course.imagery.file}; the ground is drawn without it`);
    photoState = 'none';
  };
  img.src = dir + course.imagery.file;
}
// for the frame loop: 1 while the photo is still loading or fading in (so ?freeze waits for it), else 0
export const photoPending = () => (photoState === 'loading' || photoState === 'fading' ? 1 : 0);

export const terrainMat = new THREE.MeshStandardMaterial({
  vertexColors: true,
  map: imgTex(imgGrass, true),
  normalMap: imgTex(imgGrassN),
  roughness: 1,
});
terrainMat.onBeforeCompile = (s) => {
  // grass on the flats, rock on the steeps, snow up high; a second, larger sample hides the tiling
  s.uniforms.uRock = { value: rockMap };
  s.uniforms.uSunAmt = uSunAmt;
  Object.assign(s.uniforms, { uPhoto, uPhotoAmt, uPhotoNear, uPhotoMean, uPhotoGain });
  s.vertexShader =
    'attribute vec2 aMix; attribute float aShade, aWood; varying vec2 vMix; varying float vShade, vWood;\n' +
    s.vertexShader.replace(
      '#include <begin_vertex>',
      '#include <begin_vertex>\n vMix = aMix; vShade = aShade; vWood = aWood;' +
        (PHOTO ? `\n vPhotoUv = (position.xz + ${(TS / 2).toFixed(1)}) / ${TS.toFixed(1)};` : ''),
    );
  if (PHOTO) s.vertexShader = 'varying vec2 vPhotoUv;\n' + s.vertexShader;
  if (WATER) {
    s.uniforms.uTime = uTime;
    s.vertexShader =
      'attribute float aWater; varying float vWater; varying vec2 vWaterXz;\n' +
      s.vertexShader.replace(
        '#include <begin_vertex>',
        '#include <begin_vertex>\n vWater = aWater; vWaterXz = position.xz;',
      );
    s.fragmentShader =
      'uniform float uTime; varying float vWater; varying vec2 vWaterXz;\n' +
      s.fragmentShader
        .replace(
          '#include <roughnessmap_fragment>',
          `#include <roughnessmap_fragment>
    float wa = smoothstep(0.3, 0.7, vWater);                                            // a firm bank, not a 20 m blur
    diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.012, 0.022, 0.026), wa);             // deep water: almost all its light is reflected sky
    roughnessFactor = mix(roughnessFactor, 0.07, wa);`,
        )
        .replace(
          '#include <normal_fragment_maps>',
          `#include <normal_fragment_maps>
    vec2 wq = vWaterXz;
    vec2 rip = vec2(sin(wq.x * 0.83 + wq.y * 0.31 + uTime * 1.1) + 0.6 * sin(wq.x * 2.1 - wq.y * 1.7 - uTime * 1.9),
                    sin(wq.y * 0.97 - wq.x * 0.42 + uTime * 0.9) + 0.6 * sin(wq.y * 2.3 + wq.x * 1.3 + uTime * 1.7)) * 0.018;
    vec3 wn = normalize((viewMatrix * vec4(normalize(vec3(rip.x, 1., rip.y)), 0.)).xyz);  // the flat surface, rippled
    normal = normalize(mix(normal, wn, wa));`,
        );
  }
  s.fragmentShader =
    'uniform sampler2D uRock; uniform float uSunAmt; varying vec2 vMix; varying float vShade, vWood;\n' +
    s.fragmentShader.replace(
      '#include <map_fragment>',
      `
    vec3 gc = mix(texture2D(map, vMapUv).rgb, texture2D(map, vMapUv * 0.137).rgb, 0.15);
    gc = mix(gc, vec3(gc.g * 0.6, gc.g * 1.05, gc.g * 0.35), 0.4);                       // lean the bare ground toward the grass colour, so the meadow's edge doesn't show
    vec3 r1 = texture2D(uRock, vMapUv * 0.3).rgb, r2 = texture2D(uRock, vMapUv * 0.041).rgb, r3 = texture2D(uRock, vMapUv * 0.009).rgb;
    float l2 = dot(r2, vec3(0.333)), l3 = dot(r3, vec3(0.333));
    vec3 rc = mix(r1, r2, 0.4) * (0.35 + l2 * 1.2 + l3 * 1.6);                          // light and dark bands across whole rock faces
    float rockAmt = smoothstep(0.3, 0.7, vMix.x + (l2 - 0.3) * 0.9);                     // ragged edges where grass gives way to rock
    float snowAmt = smoothstep(0.35, 0.65, vMix.y + (l3 - 0.3) * 0.8);
    diffuseColor.rgb *= mix(mix(gc, rc, rockAmt), ${XMAS ? 'vec3(0.66, 0.70, 0.78)' : 'vec3(0.92)'}, snowAmt) * mix(1., vShade, uSunAmt);
    float canopy = vWood * smoothstep(150., 450., length(vViewPosition));                 // woodland, seen from afar
    diffuseColor.rgb = mix(diffuseColor.rgb, vec3(0.055, 0.085, 0.035) * (0.7 + l3 * 0.9 + l2 * 0.5), canopy * 0.9);`,
    );
  if (GOLF) {
    s.vertexShader =
      'attribute float aGolf, aFair; varying float vGolf, vFair; varying vec2 vGolfXz;\n' +
      s.vertexShader.replace(
        '#include <begin_vertex>',
        '#include <begin_vertex>\n vGolf = aGolf; vFair = aFair; vGolfXz = position.xz;',
      );
    s.fragmentShader =
      'varying float vGolf, vFair; varying vec2 vGolfXz;\n' +
      s.fragmentShader.replace(
        'canopy * 0.9);', // after the ground's own colour, before the photo's
        `canopy * 0.9);
    float go = smoothstep(0.3, 0.7, vGolf), fw = smoothstep(0.3, 0.7, vFair);
    float sun = mix(1., vShade, uSunAmt);
    vec3 rough = vec3(0.085, 0.17, 0.04) * (0.85 + l2 * 0.35);                          // light rough: mown, still a little uneven
    float stripe = step(0.5, fract(dot(vGolfXz, vec2(0.8, 0.6)) / 14.));                 // the mower's passes, 7 m each way
    vec3 mown = vec3(0.09, 0.22, 0.04) * (0.9 + stripe * 0.16 + l2 * 0.1);
    diffuseColor.rgb = mix(diffuseColor.rgb, rough * sun, go * (1. - canopy));
    diffuseColor.rgb = mix(diffuseColor.rgb, mown * sun, fw * (1. - canopy));`,
      );
  }
  if (PHOTO)
    s.fragmentShader =
      'uniform sampler2D uPhoto; uniform float uPhotoAmt, uPhotoGain; uniform vec2 uPhotoNear; uniform vec3 uPhotoMean;\n' +
      'varying vec2 vPhotoUv;\n' +
      s.fragmentShader.replace(
        '#include <color_fragment>',
        `#include <color_fragment>
    vec3 ph = texture2D(uPhoto, vPhotoUv).rgb;
    float far = uPhotoAmt * smoothstep(uPhotoNear.x, uPhotoNear.y, length(vViewPosition));
    vec3 near = diffuseColor.rgb * mix(vec3(1.), clamp(ph / uPhotoMean, 0.6, 1.6), 0.35 * uPhotoAmt);  // the photo's tint
    float pl = dot(ph, vec3(0.2126, 0.7152, 0.0722));
    vec3 pc = mix(vec3(pl), ph, 0.7) * uPhotoGain * mix(1., vShade, uSunAmt);   // less vivid; the evening shadows on it
    diffuseColor.rgb = mix(near, pc, far * 0.8);                               // the ground's own colour still shows a little, so it sits in the scene`,
      );
};
// The ground is drawn in tiles sharing one set of vertices (8 × 8, or smaller on a large terrain: at most 100 cells
// across), so the camera, and the sun's shadow (which covers only the ground round the rider), can each skip the
// tiles they can't see. Each tile comes at three levels of detail, every grid point, every second or every fourth,
// and terrainDetail picks one by distance each frame (terrain-lod.js keeps their edges whole, so tiles meet).
const terrainTiles = [];
const STEPS = [1, 2, 4];
let detail = [Infinity, Infinity]; // full detail out to detail[0] metres, half to detail[1], quarter beyond
onQuality((q) => (detail = [q.terrainNear, q.terrainMid]));
export function terrainDetail(cam) {
  if (photoState === 'fading') {
    uPhotoAmt.value = FREEZE ? 1 : Math.min(1, (performance.now() - photoAt) / PHOTO_FADE);
    if (uPhotoAmt.value === 1) photoState = 'done';
  }
  for (const t of terrainTiles) {
    const d = t.box.distanceToPoint(cam),
      level = d < detail[0] ? 0 : d < detail[1] ? 1 : 2;
    t.meshes.forEach((m, k) => (m.visible = k === level));
  }
}
{
  const span = Math.min(Math.ceil(TG / 8), 100),
    v = new THREE.Vector3();
  for (let tz = 0; tz < TG; tz += span)
    for (let tx = 0; tx < TG; tx += span) {
      const x1 = Math.min(TG, tx + span),
        z1 = Math.min(TG, tz + span),
        box = new THREE.Box3();
      for (let iz = tz; iz <= z1; iz++)
        for (let ix = tx; ix <= x1; ix++) box.expandByPoint(v.fromArray(tPos, (iz * TW + ix) * 3));
      const sphere = box.getBoundingSphere(new THREE.Sphere());
      const meshes = STEPS.map((step, k) => {
        const g = new THREE.BufferGeometry();
        for (const [name, attr] of Object.entries(tGeo.attributes)) g.setAttribute(name, attr);
        g.setIndex(new THREE.BufferAttribute(tileIndex(TW, tx, tz, x1, z1, step), 1));
        g.boundingBox = box;
        g.boundingSphere = sphere;
        const tile = new THREE.Mesh(g, terrainMat);
        tile.receiveShadow = true;
        tile.castShadow = true;
        tile.visible = k === 0;
        scene.add(tile);
        return tile;
      });
      terrainTiles.push({ box, meshes });
    }
}
