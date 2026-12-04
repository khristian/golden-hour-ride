import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fecCadence, fecGrade, fecMessage, fecWind } from '../../src/devices/fec.js';

const view = (bytes) => new DataView(Uint8Array.from(bytes).buffer);

test('an FE-C message: sync, length 9, acknowledged data on channel 5, the page, and an XOR checksum', () => {
  const m = [...fecMessage([1, 2, 3, 4, 5, 6, 7, 8])];
  assert.deepEqual(m.slice(0, 12), [0xa4, 0x09, 0x4f, 0x05, 1, 2, 3, 4, 5, 6, 7, 8]);
  assert.equal(m.length, 13);
  assert.equal(
    m.slice(0, 12).reduce((a, b) => a ^ b, 0),
    m[12],
  );
});

test('track resistance (page 51): gradient in 0.01 % from -200 %, little-endian, and rolling resistance', () => {
  // 5 % -> (5 + 200) * 100 = 20500 = 0x5014; Crr 0.004 = 80 in 0.00005 units
  assert.deepEqual([...fecGrade(5)].slice(4, 12), [0x33, 0xff, 0xff, 0xff, 0xff, 0x14, 0x50, 80]);
});

test('a descent is sent below the -200 % offset point, and rounded to 0.01 %', () => {
  const m = fecGrade(-3.456);
  assert.equal(m[9] | (m[10] << 8), 19654); // (-3.456 + 200) * 100 = 19654.4
});

test('wind resistance (page 50): the same drag as FTMS, no wind, no drafting', () => {
  assert.deepEqual([...fecWind()].slice(4, 12), [0x32, 0xff, 0xff, 0xff, 0xff, 19, 127, 100]);
});

test('cadence comes from Specific Trainer Data (page 25), and only from it', () => {
  // sync, length, broadcast, channel, page 25, event count, cadence 87, ...
  assert.equal(fecCadence(view([0xa4, 0x09, 0x4e, 0x05, 0x19, 0x10, 87, 0, 0, 0, 0, 0, 0])), 87);
  assert.equal(fecCadence(view([0xa4, 0x09, 0x4e, 0x05, 0x10, 0x10, 87, 0, 0, 0, 0, 0, 0])), null); // another page
  assert.equal(fecCadence(view([0xa4, 0x09, 0x4e, 0x05, 0x19, 0x10, 0xff, 0, 0, 0, 0, 0, 0])), null); // not known
  assert.equal(fecCadence(view([0xa4, 0x09, 0x4e])), null); // too short
});
