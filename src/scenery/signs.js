// Boards beside the road at course.json's markers: a brown park sign with the place's name, on the right, a little
// before it, facing the rider. One board for each place and each way the road comes in: a loop ridden in laps is
// passed once a lap, but its first lap may arrive by another road.
import * as THREE from 'three';
import { canvas2d } from '../util/dom.js';
import { scene } from '../render/renderer.js';
import { course } from '../course/course.js';
import { LEN, N, alongRoad, at, halfWidth, mkPose } from '../course/road.js';
import { meshH } from '../course/terrain.js';
import { places } from '../markers.js';

const BEFORE = 15, // metres before the place
  W = 3.2, // the board, metres
  H = 1.1,
  UP = 0.9; // its lower edge above the ground

function face(text) {
  const [c, g] = canvas2d(1024, 352);
  g.fillStyle = '#4b3220';
  g.fillRect(0, 0, 1024, 352);
  g.strokeStyle = '#e9dfc6';
  g.lineWidth = 10;
  g.strokeRect(22, 22, 980, 308);
  g.fillStyle = '#efe6cf';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  let size = 130;
  do g.font = `600 ${size}px Georgia, 'Times New Roman', serif`;
  while (g.measureText(text).width > 900 && (size -= 6) > 40);
  g.fillText(text, 512, 182);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

const pose = mkPose(),
  posts = new THREE.MeshStandardMaterial({ color: 0x3a2a1c, roughness: 0.9 }),
  back = new THREE.MeshStandardMaterial({ color: 0x3b2818, roughness: 0.9 }),
  post = new THREE.BoxGeometry(0.11, UP + H, 0.11),
  board = new THREE.BoxGeometry(W, H, 0.06);
const markers = (course.markers ?? []).map((m) => ({ ...m, s: alongRoad(m.at) }));
for (const p of places(
  markers.map((m) => ({ ...m, at: m.s })),
  (s) => (at(s - BEFORE, pose), { x: pose.p.x, z: pose.p.z, tx: pose.t.x, tz: pose.t.z }),
)) {
  at(p.at - BEFORE, pose);
  const i = Math.round(((((p.at - BEFORE) % LEN) + LEN) % LEN) / (LEN / N)) % N,
    off = halfWidth(i) + 2.6,
    x = pose.p.x + pose.r.x * off,
    z = pose.p.z + pose.r.z * off,
    y = meshH(x, z);
  const sign = new THREE.Group(),
    front = new THREE.MeshStandardMaterial({ map: face(p.title), roughness: 0.75 }),
    b = new THREE.Mesh(board, [back, back, back, back, front, back]); // the face toward the rider
  b.position.y = UP + H / 2;
  sign.add(b);
  for (const dx of [-W * 0.36, W * 0.36]) {
    const m = new THREE.Mesh(post, posts);
    m.position.set(dx, (UP + H) / 2, -0.06);
    sign.add(m);
  }
  sign.position.set(x, y - 0.05, z);
  // facing back down the road, turned a little toward the rider's line
  sign.rotation.y = Math.atan2(-pose.t.x - pose.r.x * 0.35, -pose.t.z - pose.r.z * 0.35);
  sign.traverse((o) => o.isMesh && (o.castShadow = o.receiveShadow = true));
  scene.add(sign);
}
