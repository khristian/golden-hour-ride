// Reading cadence from the ways a trainer may send it. Pure, unit-tested; FE-C's own page is in fec.js.

// Cycling Power Measurement: a flags word and the power, then optional fields in a fixed order. Crank revolution data
// (flag bit 5) is a count of crank turns and the time of the last one, in 1/1024 s. Cadence is the turns between two
// packets over the time between them, so it needs the previous packet: `crank` keeps that, and is changed in place.
// A packet with no new turn keeps the last cadence until three seconds without one says the pedals have stopped.
// Returns null when the packet has no crank data.
export const newCrank = () => ({ n: -1, t: 0, at: 0, rpm: 0 });
export function crankCadence(crank, d, now) {
  if (d.byteLength < 4) return null;
  const f = d.getUint16(0, true);
  if (!(f & 0x20)) return null;
  let o = 4; // after flags and instantaneous power
  if (f & 0x01) o += 1; // pedal power balance
  if (f & 0x04) o += 2; // accumulated torque
  if (f & 0x10) o += 6; // wheel revolution data
  if (o + 4 > d.byteLength) return null;
  const n = d.getUint16(o, true),
    t = d.getUint16(o + 2, true);
  if (crank.n >= 0) {
    const dn = (n - crank.n) & 0xffff,
      dt = (t - crank.t) & 0xffff;
    if (dn && dt) {
      const r = (dn * 60 * 1024) / dt;
      if (r < 250) crank.rpm = r; // anything faster is a glitch
      crank.at = now;
    } else if (now - crank.at > 3000) crank.rpm = 0;
  } else crank.at = now;
  crank.n = n;
  crank.t = t;
  return crank.rpm;
}

// FTMS Indoor Bike Data: cadence (flag bit 2) in half revolutions a minute, after the speed (there when bit 0 is clear)
// and the average speed (bit 1). Null when this packet has no cadence.
export function bikeDataCadence(d) {
  if (d.byteLength < 2) return null;
  const f = d.getUint16(0, true);
  if (!(f & 0x04)) return null;
  let o = 2;
  if (!(f & 0x01)) o += 2;
  if (f & 0x02) o += 2;
  return o + 2 <= d.byteLength ? d.getUint16(o, true) / 2 : null;
}

// A trainer may send cadence more than one way at once. The first way heard keeps it, unless it goes quiet for three
// seconds, so the number doesn't flick between two slightly different readings. Returns whether to take this reading.
export const takeCadence = (cur, src, now) => !cur.src || src === cur.src || now - cur.at >= 3000;
