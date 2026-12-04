// Smart trainer connection: power in, gradient out.
import { $ } from '../util/dom.js';
import { OPTIONS } from '../options.js';
import { st } from '../state.js';
import { setTarget } from '../ui/controls.js';
import { panel } from '../ui/panels.js';
import { bluetoothHelp } from './bluetooth-help.js';
import { bikeDataCadence, crankCadence, newCrank, takeCadence } from './cadence.js';
import { FEC, FEC_READ, FEC_WRITE, fecCadence, fecGrade, fecWind } from './fec.js';
import {
  FTMS,
  FTMS_BIKE,
  FTMS_POINT,
  OP_CONTROL,
  PEDAL_W,
  ftmsAsk,
  restGrade,
  simParams,
  trainerGrade,
} from './ftms.js';

/* Smart trainer. Power is read from the Cycling Power service. If the trainer also has the Fitness Machine
   Service (FTMS), the game takes control of it and sends the road gradient, so climbs feel harder on the bike.
   Tacx trainers without FTMS take the gradient as ANT+ FE-C messages over Bluetooth instead (fec.js).
   With neither, or if the trainer refuses control, it stays power only. Cadence is read from whichever of
   the Cycling Power crank data, FTMS or FE-C the trainer sends, and shown once it arrives. */

// point: set while a trainer takes the gradient, and write(gradePct) sends it one, by FTMS or by FE-C.
// pedalled: when power last showed someone pedalling. fecDenied: the trainer whose FE-C service the browser refused.
const bike = {
  dev: null,
  known: null,
  point: null,
  write: null,
  busy: false,
  sent: 0,
  at: 0,
  fails: 0,
  timer: 0,
  tries: 0,
  pedalled: 0,
  fecDenied: null,
  crank: newCrank(),
  cad: { src: '', at: 0 },
};
// How much of the road's gradient the trainer is asked to feel. Half by default, like most indoor games,
// so a 10 % climb pedals like 5 %; descents count half again. ?hills=100 gives the full gradient, ?hills=0 none.
const HILLS_KEY = 'golden-hour-ride-hills'; // kept in this browser; ?hills= sets it for one visit
export let HILLS = (() => {
  const q = OPTIONS.hills;
  let n = 50;
  try {
    const k = localStorage.getItem(HILLS_KEY);
    if (k !== null && isFinite(+k)) n = +k;
  } catch {}
  if (q !== null && q !== '' && isFinite(+q)) n = +q;
  return Math.max(0, Math.min(100, n)) / 100;
})();
export const setHills = (pct) => {
  HILLS = Math.max(0, Math.min(100, Math.round(pct / 10) * 10)) / 100;
  try {
    localStorage.setItem(HILLS_KEY, String(Math.round(HILLS * 100)));
  } catch {}
  $('hval').textContent = HILLS ? 'Hills ' + Math.round(HILLS * 100) + ' %' : 'Hills off';
  bike.at = 0; // tell the trainer straight away
};
const TRAINER_KEY = 'golden-hour-ride-trainer'; // the last trainer used: { id, name }, kept in this browser
const lastTrainer = () => {
  try {
    return JSON.parse(localStorage.getItem(TRAINER_KEY)) || null;
  } catch {
    return null;
  }
};
const btLabel = () => {
  const last = lastTrainer();
  const repick = bike.dev && !bike.point && bike.fecDenied === bike.dev;
  $('bt').title = repick
    ? 'This trainer was paired before the ride could send gradient to it. Press, and pick it again from the list, for hills.'
    : bike.dev?.name || '';
  $('bt').textContent = bike.dev
    ? bike.point
      ? 'Trainer: power and gradient'
      : repick
        ? 'Trainer: power only. Pick it again for hills'
        : 'Trainer: power only'
    : bike.known || (last && navigator.bluetooth && navigator.bluetooth.getDevices)
      ? 'Reconnect trainer'
      : 'Connect trainer';
};
$('hless').addEventListener('click', () => setHills(HILLS * 100 - 10));
$('hmore').addEventListener('click', () => setHills(HILLS * 100 + 10));

// about once a second, or sooner when the gradient has moved by more than 0.5 %
async function sendGrade() {
  const now = performance.now(),
    g = restGrade(trainerGrade(st.grade, HILLS), HILLS, now - bike.pedalled),
    wait = now - bike.at;
  if (!bike.point || bike.busy || wait < 250 || (wait < 1000 && Math.abs(g - bike.sent) <= 0.5)) return;
  bike.busy = true;
  bike.at = now;
  const point = bike.point;
  try {
    await bike.write(g);
    bike.sent = g;
    bike.fails = 0;
  } catch {
    // three misses in a row: give up on gradient and carry on with power only
    if (bike.point === point && ++bike.fails >= 3) {
      bike.point = null;
      clearInterval(bike.timer);
      btLabel();
    }
  }
  bike.busy = false;
}

async function fecStart(server) {
  let svc;
  // A trainer paired before FE-C was supported was given no access to that service, and reconnecting keeps the old
  // permission, so the browser refuses with a SecurityError. Note it: the button then asks for the trainer to be picked
  // again from the browser's list, which grants it. Only for a Tacx: any other trainer without FTMS is refused the
  // same way, and picking it again would gain nothing.
  try {
    svc = await server.getPrimaryService(FEC);
  } catch (err) {
    if (err?.name === 'SecurityError' && /tacx/i.test(server.device.name || '')) bike.fecDenied = server.device;
    throw err;
  }
  const ch = await svc.getCharacteristic(FEC_WRITE);
  const send = ch.properties.write ? (b) => ch.writeValueWithResponse(b) : (b) => ch.writeValueWithoutResponse(b);
  await send(fecWind()); // also shows the trainer takes our messages before we say it does
  return { point: ch, write: (g) => send(fecGrade(g)) };
}

async function ftmsStart(server) {
  let got = null;
  try {
    const point = await (await server.getPrimaryService(FTMS)).getCharacteristic(FTMS_POINT);
    await point.startNotifications();
    await ftmsAsk(point, [OP_CONTROL]);
    got = { point, write: (g) => point.writeValueWithResponse(simParams(g)) };
  } catch {
    // no FTMS, or control not given: try FE-C, and with neither it stays power only
    try {
      got = await within(fecStart(server), 5000);
    } catch {}
  }
  if (!got) {
    bike.point = bike.write = null;
    return;
  }
  bike.fecDenied = null;
  Object.assign(bike, got, { busy: false, sent: 0, at: 0, fails: 0 });
  bike.timer = setInterval(sendGrade, 250);
}

// one cadence reading, from one of the ways the trainer sends it
const cadIn = (rpm, src) => {
  const now = performance.now();
  if (rpm === null || !takeCadence(bike.cad, src, now)) return;
  bike.cad = { src, at: now };
  st.cadence = rpm;
  st.cadenceAt = now;
};

// The Cycling Power data may come without crank turns. Then cadence can still come from FTMS's Indoor Bike Data, or
// from the pages a Tacx sends over FE-C. Both are listened to if the trainer has them; nothing is lost if it has neither.
async function cadenceToo(server) {
  for (const [svc, chr, parse, src] of [
    [FTMS, FTMS_BIKE, bikeDataCadence, 'ftms'],
    [FEC, FEC_READ, fecCadence, 'fec'],
  ]) {
    try {
      const c = await within((await within(server.getPrimaryService(svc), 3000)).getCharacteristic(chr), 3000);
      c.addEventListener('characteristicvaluechanged', (e) => cadIn(parse(e.target.value), src));
      await within(c.startNotifications(), 3000);
    } catch {}
  }
}

// give up on a slow Bluetooth step instead of hanging on it
const within = (p, ms) =>
  new Promise((ok, no) => {
    const t = setTimeout(() => no(new Error('timed out')), ms);
    p.then(
      (v) => {
        clearTimeout(t);
        ok(v);
      },
      (e) => {
        clearTimeout(t);
        no(e);
      },
    );
  });
const watched = new WeakSet();

// connect to one trainer and start reading its power (and sending gradient, if it allows)
async function useTrainer(dev) {
  let server;
  try {
    server = await within(dev.gatt.connect(), 8000);
  } catch (err) {
    try {
      dev.gatt.disconnect();
    } catch {}
    throw err;
  }
  const svc = await server.getPrimaryService('cycling_power');
  const ch = await svc.getCharacteristic('cycling_power_measurement');
  await ch.startNotifications();
  bike.crank = newCrank();
  bike.cad = { src: '', at: 0 };
  ch.addEventListener('characteristicvaluechanged', (e) => {
    const d = e.target.value,
      w = d.getInt16(2, true),
      now = performance.now();
    st.trainer = true;
    if (w >= PEDAL_W) bike.pedalled = now;
    cadIn(crankCadence(bike.crank, d, now), 'power');
    setTarget(w);
  });
  if (!watched.has(dev)) {
    watched.add(dev);
    dev.addEventListener('gattserverdisconnected', () => {
      st.trainer = false;
      st.cadenceAt = 0;
      clearInterval(bike.timer);
      bike.dev = bike.point = null;
      btLabel();
      rejoin(dev);
    });
  }
  bike.dev = bike.known = dev;
  bike.tries = 0;
  try {
    localStorage.setItem(TRAINER_KEY, JSON.stringify({ id: dev.id, name: dev.name || '' }));
  } catch {}
  await ftmsStart(server);
  await cadenceToo(server);
  if (dev.gatt.connected) btLabel();
}

// the trainer dropped out (out of range, asleep, a blip): try it again a few times before giving up
async function rejoin(dev) {
  while (!bike.dev && bike.known === dev && bike.tries < 6) {
    bike.tries++;
    $('bt').textContent = 'Reconnecting…';
    await new Promise((r) => setTimeout(r, 2500));
    if (bike.dev || bike.known !== dev) return;
    try {
      await useTrainer(dev);
      return;
    } catch {
      clearInterval(bike.timer);
      bike.dev = bike.point = null;
    }
  }
  btLabel();
}

// trainers this browser already has permission for, the one used last first
async function knownTrainers() {
  const list = bike.known ? [bike.known] : [],
    last = lastTrainer();
  if (navigator.bluetooth.getDevices) {
    try {
      for (const d of await navigator.bluetooth.getDevices())
        if (!list.includes(d)) last && d.id === last.id ? list.unshift(d) : list.push(d);
    } catch {}
  }
  return list;
}

// Without Web Bluetooth, the button explains why instead: Chrome on Linux, for one, has it but switched off.
const noBluetooth = bluetoothHelp({
  bluetooth: navigator.bluetooth,
  secure: window.isSecureContext,
  userAgent: navigator.userAgent,
  brave: !!navigator.brave,
});
if (noBluetooth) {
  const box = $('bthelp');
  $('bt').title = noBluetooth.title;
  panel($('bt'), box, () => {
    box.replaceChildren();
    const h = document.createElement('h3');
    h.textContent = noBluetooth.title;
    box.append(h);
    for (const step of noBluetooth.steps) {
      const p = document.createElement('p');
      p.textContent = step;
      box.append(p);
    }
  });
}

$('bt').addEventListener('click', async () => {
  if (noBluetooth) return;
  if (bike.busyJoin) return;
  bike.busyJoin = true;
  bike.tries = 99; // a click takes over from any automatic retry
  try {
    if (!bike.dev) {
      for (const dev of await knownTrainers()) {
        $('bt').textContent = 'Reconnecting…';
        try {
          await useTrainer(dev);
          return;
        } catch {
          clearInterval(bike.timer);
          bike.dev = bike.point = null;
        }
      }
    }
    // nothing remembered, or it did not answer: show the browser's list of trainers nearby
    btLabel();
    const dev = await navigator.bluetooth.requestDevice({
      filters: [{ services: ['cycling_power'] }, { services: [FTMS] }, { services: [FEC] }],
      optionalServices: ['cycling_power', FTMS, FEC],
    });
    $('bt').textContent = 'Connecting…';
    if (bike.dev && bike.dev !== dev) {
      const old = bike.dev;
      bike.known = dev;
      try {
        old.gatt.disconnect();
      } catch {}
    }
    await useTrainer(dev);
  } catch {
    if (!bike.dev) {
      clearInterval(bike.timer);
      bike.point = null;
    }
    btLabel();
  } finally {
    bike.busyJoin = false;
  }
});
if (noBluetooth) $('bt').textContent = noBluetooth.label;
else btLabel();
setHills(HILLS * 100);
