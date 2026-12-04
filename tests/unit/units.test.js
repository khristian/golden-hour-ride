import { test } from 'node:test';
import assert from 'node:assert/strict';
import { distance, height, labels, speed, units } from '../../src/units.js';

const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-6, `${a} is not ${b}`);

test('metric by default, outside a browser', () => {
  assert.equal(units.metric, true);
  assert.deepEqual(labels(), { speed: 'km/h', distance: 'km', height: 'm' });
});

test('speeds, distances and heights in either units', () => {
  near(speed(10, true), 36);
  near(speed(10, false), 22.369362920544);
  near(distance(1609.344, false), 1);
  near(distance(2500, true), 2.5);
  near(height(30.48, false), 100);
  near(height(42, true), 42);
  assert.deepEqual(labels(false), { speed: 'mph', distance: 'mi', height: 'ft' });
});
