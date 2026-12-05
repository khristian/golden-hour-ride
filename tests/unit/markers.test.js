import { test } from 'node:test';
import assert from 'node:assert/strict';
import { places, reached, reachedAll } from '../../src/markers.js';

test('a marker is reached when the rider passes it, less the lead', () => {
  const ats = [100, 500];
  assert.equal(reached(0, 50, ats, 1000), -1);
  assert.equal(reached(50, 101, ats, 1000), 0);
  assert.equal(reached(101, 102, ats, 1000), -1); // only once
  assert.equal(reached(400, 470, ats, 1000, 40), 1); // 40 m before it
  assert.equal(reached(470, 480, ats, 1000, 40), -1);
});

test('across the end of the loop, and not on a jump back or half way round', () => {
  assert.equal(reached(990, 15, [10], 1000), 0);
  assert.equal(reached(5, 990, [10], 1000), -1); // backwards
  assert.equal(reached(0, 600, [100], 1000), -1); // too far to be riding
  assert.equal(reached(200, 200, [200], 1000), -1);
});

test('one board for each way into a place', () => {
  // the first lap comes in heading east; the later ones come round heading north
  const pos = (at) => (at < 500 ? { x: 0, z: 0, tx: 1, tz: 0 } : { x: 3, z: 0, tx: 0, tz: -1 });
  const ps = places(
    [
      { at: 0, title: 'Loop' },
      { at: 1000, title: 'Loop' },
      { at: 2000, title: 'Loop' },
    ],
    pos,
  );
  assert.deepEqual(
    ps.map((p) => p.at),
    [0, 1000],
  );
});

test('one place for the passes of a lap', () => {
  const pos = (at) => ({ x: at % 1000 < 10 ? 0 : at, z: 0 }); // 0, 1000 and 2000 m are the same spot
  const ps = places(
    [
      { at: 0, title: 'Loop', detail: 'Lap 1 of 2' },
      { at: 500, title: 'Bridge' },
      { at: 1000, title: 'Loop', detail: 'Lap 2 of 2' },
      { at: 2000, title: 'Loop', detail: 'Done' },
    ],
    pos,
  );
  assert.deepEqual(
    ps.map((p) => [p.title, p.at]),
    [
      ['Loop', 0],
      ['Bridge', 500],
    ],
  );
});

test('every marker passed in one step is reached, in order', () => {
  assert.deepEqual(reachedAll(90, 130, [120, 100, 100, 500], 1000), [1, 2, 0]);
  assert.deepEqual(reachedAll(990, 15, [10, 995], 1000), [1, 0]); // across the loop's end
  assert.deepEqual(reachedAll(5, 990, [10], 1000), []); // backwards
  assert.deepEqual(reachedAll(0, 50, [100], 1000), []);
});
