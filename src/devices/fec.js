// ANT+ FE-C over Bluetooth: how Tacx trainers without FTMS (the NEO 2 Smart, Flux, Vortex and others) take the gradient
// and report their data. Each Bluetooth write or notification carries one ANT message. Pure, unit-tested.
import { CRR, DRAG } from '../physics.js';

export const FEC = '6e40fec1-b5a3-f393-e0a9-e50e24dcca9e', // the service
  FEC_READ = '6e40fec2-b5a3-f393-e0a9-e50e24dcca9e', // the trainer's data pages arrive here
  FEC_WRITE = '6e40fec3-b5a3-f393-e0a9-e50e24dcca9e'; // and commands are written here

// sync byte, length 9, Acknowledged Data (0x4F), channel 5, an 8-byte data page, then the XOR of everything before it
export const fecMessage = (page) => {
  const m = [0xa4, 0x09, 0x4f, 0x05, ...page];
  m.push(m.reduce((a, b) => a ^ b, 0));
  return Uint8Array.from(m);
};

// Data page 51, Track Resistance: gradient in 0.01 % from -200 %, rolling resistance in 0.00005, matching the ride's physics
export function fecGrade(gradePct) {
  const g = Math.round((gradePct + 200) * 100);
  return fecMessage([0x33, 0xff, 0xff, 0xff, 0xff, g & 0xff, g >> 8, Math.round(CRR / 0.00005)]);
}

// Data page 50, Wind Resistance: drag in 0.01 kg/m, wind speed in km/h from -127, drafting factor in 0.01.
// Sent once on connecting, so the trainer's drag is the same as the FTMS one rather than FE-C's heavier default.
export const fecWind = () => fecMessage([0x32, 0xff, 0xff, 0xff, 0xff, Math.round(DRAG / 0.01), 127, 100]);

// Page 25 (0x19), Specific Trainer Data, carries cadence in rpm in its third byte (0xFF: not known). Null for any other message.
export const fecCadence = (d) =>
  d.byteLength >= 7 && d.getUint8(0) === 0xa4 && d.getUint8(4) === 0x19 && d.getUint8(6) !== 0xff
    ? d.getUint8(6)
    : null;
