import { test } from 'node:test';
import assert from 'node:assert/strict';
import { bikeDataCadence, crankCadence, newCrank, takeCadence } from '../../src/devices/cadence.js';

// Cycling Power Measurement with crank data: flags, power, [extra bytes], crank turns, last turn time (1/1024 s)
const power = (turns, time, { flags = 0x20, extra = [] } = {}) => {
  const b = [flags & 0xff, flags >> 8, 200, 0, ...extra, turns & 0xff, turns >> 8, time & 0xff, time >> 8];
  return new DataView(Uint8Array.from(b).buffer);
};

test('crank cadence: turns between two packets over the time between them', () => {
  const c = newCrank();
  assert.equal(crankCadence(c, power(10, 0), 0), 0); // the first packet only sets the count
  assert.equal(crankCadence(c, power(11, 683), 670), (60 * 1024) / 683); // one turn in 0.667 s: about 90 rpm
});

test('crank cadence copes with the counters wrapping round', () => {
  const c = newCrank();
  crankCadence(c, power(65535, 65000), 0);
  assert.equal(Math.round(crankCadence(c, power(0, 65000 + 683 - 65536), 670)), 90);
});

test('crank cadence holds between turns, then falls to zero after three seconds without one', () => {
  const c = newCrank();
  crankCadence(c, power(10, 0), 0);
  crankCadence(c, power(11, 683), 670);
  assert.equal(Math.round(crankCadence(c, power(11, 683), 2000)), 90);
  assert.equal(crankCadence(c, power(11, 683), 4000), 0);
});

test('crank cadence skips the optional fields before the crank data', () => {
  const c = newCrank(),
    // balance (1 byte), accumulated torque (2), wheel revolutions (6)
    opts = { flags: 0x20 | 0x01 | 0x04 | 0x10, extra: [50, 1, 2, 1, 2, 3, 4, 5, 6] };
  crankCadence(c, power(10, 0, opts), 0);
  assert.equal(Math.round(crankCadence(c, power(11, 683, opts), 670)), 90);
});

test('a power packet without crank data has no cadence, and a glitch over 250 rpm is ignored', () => {
  assert.equal(crankCadence(newCrank(), power(1, 1, { flags: 0 }), 0), null);
  const c = newCrank();
  crankCadence(c, power(10, 0), 0);
  assert.equal(crankCadence(c, power(20, 10), 10), 0);
});

test('FTMS Indoor Bike Data cadence is in half rpm, after the speed fields that are there', () => {
  const data = (flags, ...words) => {
    const v = new DataView(new ArrayBuffer(2 + words.length * 2));
    v.setUint16(0, flags, true);
    words.forEach((w, i) => v.setUint16(2 + i * 2, w, true));
    return v;
  };
  assert.equal(bikeDataCadence(data(0x04, 2500, 180)), 90); // speed, then cadence
  assert.equal(bikeDataCadence(data(0x04 | 0x02, 2500, 2400, 170)), 85); // speed, average speed, cadence
  assert.equal(bikeDataCadence(data(0x04 | 0x01, 160)), 80); // no speed
  assert.equal(bikeDataCadence(data(0x00, 2500)), null); // no cadence
});

test('the first way cadence arrives keeps it, unless it goes quiet for three seconds', () => {
  assert.equal(takeCadence({ src: '', at: 0 }, 'ftms', 100), true);
  assert.equal(takeCadence({ src: 'power', at: 1000 }, 'power', 1100), true);
  assert.equal(takeCadence({ src: 'power', at: 1000 }, 'ftms', 2000), false);
  assert.equal(takeCadence({ src: 'power', at: 1000 }, 'ftms', 4000), true);
});
