// What speeds, distances and heights are shown in: metric (km/h, km, m) or imperial (mph, mi, ft). Kept in this
// browser; ?units=metric or ?units=imperial sets it for one visit. No DOM, so the unit tests can use it.
import { OPTIONS } from './options.js';

const KEY = 'golden-hour-ride-units'; // 'metric' or 'imperial'
export const MILE = 1609.344,
  FOOT = 0.3048;

export const units = { metric: true };
try {
  const k = globalThis.localStorage?.getItem(KEY);
  if (k) units.metric = k !== 'imperial';
} catch {}
if (OPTIONS.units) units.metric = OPTIONS.units === 'metric';

const listeners = [];
export const onUnits = (f) => listeners.push(f);
export function setMetric(metric) {
  units.metric = metric;
  try {
    globalThis.localStorage?.setItem(KEY, metric ? 'metric' : 'imperial');
  } catch {}
  for (const f of listeners) f();
}

// Each takes the value in SI (m/s or metres) and, optionally, which units to use (the rider's choice by default).
export const speed = (mps, metric = units.metric) => (metric ? mps * 3.6 : (mps * 3600) / MILE);
export const distance = (m, metric = units.metric) => (metric ? m / 1000 : m / MILE);
export const height = (m, metric = units.metric) => (metric ? m : m / FOOT);
export const labels = (metric = units.metric) =>
  metric ? { speed: 'km/h', distance: 'km', height: 'm' } : { speed: 'mph', distance: 'mi', height: 'ft' };
