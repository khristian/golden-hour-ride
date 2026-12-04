// Street signs (scenery.json's signs): a pole on the near corner where the road crosses a main street, with two green
// blades, the crossing street's name along that street and the name of the street ridden along the road. Only the
// signs near the rider on the ground are built, so a loop ridden in laps meets the same signs each lap (the builder
// places them on the road the first lap draws); those left behind are taken down.
import * as THREE from 'three';
import { canvas2d } from '../util/dom.js';
import { scene } from '../render/renderer.js';
import { real } from '../course/course.js';
import { LEN, N, alongRoad, at, halfWidth, mkPose } from '../course/road.js';
import { meshH } from '../course/terrain.js';

const NEAR = 250, // metres on the ground: built this close to the rider
  FAR = 350, // and taken down beyond this
  BLADE_W = 1.5, // half as big again as a real sign, so it can be read on a screen
  BLADE_H = 0.3;
const signs = (real?.signs ?? []).map(([m, angle, street, on]) => ({ s: alongRoad(m), angle, street, on, obj: null }));
const rider = mkPose();
for (const sign of signs) {
  at(sign.s, rider);
  sign.x = rider.p.x;
  sign.z = rider.p.z;
}

function blade(text) {
  const [c, g] = canvas2d(512, 108);
  g.fillStyle = '#0b6b3a';
  g.fillRect(0, 0, 512, 108);
  g.strokeStyle = '#f4f4ee';
  g.lineWidth = 5;
  g.strokeRect(7, 7, 498, 94);
  g.fillStyle = '#f4f4ee';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  let size = 66;
  do g.font = `600 ${size}px Helvetica, Arial, sans-serif`;
  while (g.measureText(text).width > 470 && (size -= 4) > 24);
  g.fillText(text, 256, 57);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return new THREE.MeshStandardMaterial({ map: t, roughness: 0.55 });
}
const metal = new THREE.MeshStandardMaterial({ color: 0x8a8f93, roughness: 0.45, metalness: 0.6 }),
  green = new THREE.MeshStandardMaterial({ color: 0x0b6b3a, roughness: 0.55 }),
  poleGeo = new THREE.CylinderGeometry(0.045, 0.05, 3.6, 8),
  bladeGeo = new THREE.BoxGeometry(BLADE_W, BLADE_H, 0.02),
  pose = mkPose();

function build(sign) {
  at(sign.s, pose);
  const i = Math.round((((sign.s % LEN) + LEN) % LEN) / (LEN / N)) % N,
    off = halfWidth(i) + 1.4, // just off the road's edge, on the right
    x = pose.p.x + pose.r.x * off,
    z = pose.p.z + pose.r.z * off,
    g = new THREE.Group(),
    pole = new THREE.Mesh(poleGeo, metal);
  pole.position.y = 1.8;
  g.add(pole);
  const tx = pose.t.x,
    tz = pose.t.z,
    c = Math.cos(sign.angle),
    sn = Math.sin(sign.angle);
  // the blades: the crossing street's on top, along that street; the street ridden below it, along the road
  const blades = [[sign.street, tx * c - tz * sn, tx * sn + tz * c, 3.4]];
  if (sign.on) blades.push([sign.on, tx, tz, 3.06]);
  for (const [text, dx, dz, y] of blades) {
    const face = blade(text),
      b = new THREE.Mesh(bladeGeo, [green, green, green, green, face, face]); // the name on both sides
    b.position.set(0, y, 0);
    b.rotation.y = Math.atan2(-dz, dx); // its length along (dx, dz)
    g.add(b);
  }
  g.position.set(x, meshH(x, z) - 0.05, z);
  g.traverse((o) => o.isMesh && (o.castShadow = true));
  scene.add(g);
  return g;
}
function takeDown(g) {
  scene.remove(g);
  g.traverse((o) => {
    if (o.isMesh && Array.isArray(o.material))
      for (const m of new Set(o.material)) if (m !== green) (m.map?.dispose(), m.dispose());
  });
}

let next = 0;
export function updateStreetSigns(s, now) {
  if (!signs.length || now < next) return;
  next = now + 0.5;
  at(s, rider);
  for (const sign of signs) {
    const d = Math.hypot(sign.x - rider.p.x, sign.z - rider.p.z);
    if (!sign.obj && d < NEAR) sign.obj = build(sign);
    else if (sign.obj && d > FAR) {
      takeDown(sign.obj);
      sign.obj = null;
    }
  }
}
