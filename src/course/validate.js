// Checks a course against format 1 (docs/refactor-plan.md, "Course format, version 1").
// Each function returns a list of problems, empty when all is well. No DOM and no Three.js, so the unit tests
// can run it over every course in courses/.
// tools/coursebuilder/validate.py is its Python twin; tests/course-cases.json keeps the two in step.

export const FORMAT = 1;
export const GENERATORS = ['valley'];
export const SCENERY_STYLES = ['pastoral-1800s', 'plain'];

const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
const isText = (v) => typeof v === 'string' && v.trim() !== '';
const isObj = (v) => typeof v === 'object' && v !== null && !Array.isArray(v);
const isPoint = (p, n) => Array.isArray(p) && p.length === n && p.every(isNum);
// strict base64: groups of four characters, padded with = only at the end, so atob() in the loader can't fail
const isBase64 = (s) => /^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(s);

// course.json. id is the folder name, which the course's own id must match.
export function validateCourse(c, id) {
  if (!isObj(c)) return ['course.json must be an object'];
  const bad = [];
  const need = (ok, problem) => ok || bad.push(problem);

  need(c.format === FORMAT, `format must be ${FORMAT}`);
  need(c.id === id, `id must be "${id}", the name of the course's folder`);
  need(typeof id === 'string' && /^[a-z0-9][a-z0-9-]*$/.test(id), 'id must be lower-case letters, digits and hyphens');
  need(isText(c.name), 'name is required');
  need(c.shortName === undefined || isText(c.shortName), 'shortName must be text');
  need(c.description === undefined || typeof c.description === 'string', 'description must be text');
  need(c.loop === true, 'loop must be true: format 1 supports loops only');
  need(c.start === undefined || (isNum(c.start) && c.start >= 0), 'start must be a distance in metres, 0 or more');
  need(
    c.markers === undefined ||
      (Array.isArray(c.markers) &&
        c.markers.every(
          (m) =>
            isObj(m) && isNum(m.at) && m.at >= 0 && isText(m.title) && (m.detail === undefined || isText(m.detail)),
        )),
    'markers must be a list of { at, title, detail } (metres along the road, and text)',
  );

  need(Array.isArray(c.credits), 'credits must be a list');
  if (Array.isArray(c.credits))
    c.credits.forEach((cr, i) => {
      need(isObj(cr) && isText(cr.text), `credits[${i}].text is required`);
      need(isObj(cr) && isText(cr.licence), `credits[${i}].licence is required`);
      need(!isObj(cr) || cr.url === undefined || isText(cr.url), `credits[${i}].url must be text`);
    });

  if (c.kind === 'procedural') {
    need(GENERATORS.includes(c.generator), `generator must be one of: ${GENERATORS.join(', ')}`);
  } else if (c.kind === 'survey') {
    need(
      !Array.isArray(c.credits) || c.credits.length > 0, // (a missing list is reported above)
      'credits must name the sources of the data and their licences',
    );
    const o = c.origin;
    need(isObj(o) && isText(o.crs) && isNum(o.x) && isNum(o.y), 'origin needs crs, x and y');
    const t = c.terrain;
    if (!isObj(t)) bad.push('terrain is required');
    else {
      need(isText(t.file), 'terrain.file is required');
      need(isNum(t.size) && t.size > 0, 'terrain.size must be a width in metres');
      need(Number.isInteger(t.cells) && t.cells > 0, 'terrain.cells must be a whole number');
      need(isNum(t.min) && isNum(t.max) && t.min < t.max, 'terrain.min and terrain.max must be heights, min below max');
    }
    need(isText(c.road), 'road must name the road file');
    const s = c.scenery;
    if (s !== undefined) {
      if (!isObj(s)) bad.push('scenery must be an object');
      else {
        need(s.file === undefined || isText(s.file), 'scenery.file must be text');
        need(SCENERY_STYLES.includes(s.style), `scenery.style must be one of: ${SCENERY_STYLES.join(', ')}`);
        const op = s.options ?? {};
        need(isObj(op), 'scenery.options must be an object');
        need(op.sheepAbove === undefined || isNum(op.sheepAbove), 'scenery.options.sheepAbove must be a height');
        need(op.stooksBelow === undefined || isNum(op.stooksBelow), 'scenery.options.stooksBelow must be a height');
        need(
          op.buildings === undefined || typeof op.buildings === 'boolean',
          'scenery.options.buildings must be true or false',
        );
        need(
          op.smoke === undefined || (Array.isArray(op.smoke) && op.smoke.every((p) => isPoint(p, 2))),
          'scenery.options.smoke must be a list of [x, z] points',
        );
      }
    }
    const im = c.imagery;
    if (im !== undefined) {
      if (!isObj(im)) bad.push('imagery must be an object');
      else {
        need(isText(im.file), 'imagery.file is required');
        need(Number.isInteger(im.size) && im.size > 0, 'imagery.size must be a whole number of pixels');
      }
    }
  } else bad.push('kind must be "survey" or "procedural"');
  return bad;
}

// terrain.bin: (cells + 1)² little-endian uint16 heights.
export function validateTerrain(c, byteLength) {
  const want = (c.terrain.cells + 1) ** 2 * 2;
  return byteLength === want ? [] : [`${c.terrain.file} is ${byteLength} bytes; ${want} expected`];
}

// road.json: [[x, y, z], ...] in metres, inside the terrain.
export function validateRoad(c, road) {
  if (!Array.isArray(road) || road.length < 4) return [`${c.road} must list at least 4 points`];
  const half = c.terrain.size / 2;
  // [x, y, z], or [x, y, z, kind] on a course with shared roads: 0 the whole road, 1 one lane of a road ridden both
  // ways, 2 a repeat of road already drawn
  const i = road.findIndex((p) => !(isPoint(p, 3) || (isPoint(p, 4) && [0, 1, 2].includes(p[3]))));
  if (i >= 0) return [`${c.road}: point ${i} must be [x, y, z] in metres, or [x, y, z, kind] with kind 0, 1 or 2`];
  const out = road.findIndex(([x, , z]) => Math.abs(x) > half || Math.abs(z) > half);
  return out >= 0 ? [`${c.road}: point ${out} is outside the terrain`] : [];
}

// scenery.json: buildings, trees, lines, street signs and the woodland, water and golf masks, all optional.
export const LANDMARK_SHAPES = ['box', 'obelisk', 'dome', 'capitol', 'arches', 'none'];

export function validateScenery(c, sc) {
  if (!isObj(sc)) return [`${c.scenery.file} must be an object`];
  const bad = [];
  for (const [key, n] of [
    ['buildings', 7],
    ['trees', 2],
    ['lines', 5],
  ])
    if (sc[key] !== undefined && !(Array.isArray(sc[key]) && sc[key].every((p) => isPoint(p, n))))
      bad.push(`${c.scenery.file}: ${key} must be a list of ${n}-number entries`);
  const sign = (s) =>
    Array.isArray(s) &&
    s.length === 4 &&
    isNum(s[0]) &&
    s[0] >= 0 &&
    isNum(s[1]) &&
    isText(s[2]) &&
    typeof s[3] === 'string';
  if (sc.signs !== undefined && !(Array.isArray(sc.signs) && sc.signs.every(sign)))
    bad.push(`${c.scenery.file}: signs must be a list of [metres along the road, angle, street, street ridden]`);
  const landmark = (l) =>
    isObj(l) &&
    isText(l.name) &&
    LANDMARK_SHAPES.includes(l.shape) &&
    isNum(l.x) &&
    isNum(l.z) &&
    (l.shape === 'none' || (['w', 'd', 'h'].every((k) => isNum(l[k]) && l[k] > 0) && isNum(l.ang)));
  if (sc.landmarks !== undefined && !(Array.isArray(sc.landmarks) && sc.landmarks.every(landmark)))
    bad.push(
      `${c.scenery.file}: landmarks must be a list of { name, shape (${LANDMARK_SHAPES.join(', ')}), x, z, w, d, ang, h }`,
    );
  const chars = 4 * Math.ceil(Math.ceil((c.terrain.cells + 1) ** 2 / 8) / 3);
  for (const key of ['woods', 'water', 'golf', 'fairway']) {
    const m = sc[key];
    if (m !== undefined && (typeof m !== 'string' || (m !== '' && (m.length !== chars || !isBase64(m)))))
      bad.push(`${c.scenery.file}: ${key} must be ${chars} characters of base64 (one bit per terrain point)`);
  }
  return bad;
}
