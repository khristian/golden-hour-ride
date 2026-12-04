// The Units button: km/h and km, or mph and miles. It also sets the HUD's unit labels.
import { $ } from '../util/dom.js';
import { labels, onUnits, setMetric, units } from '../units.js';

const btn = $('units');
const label = () => {
  const l = labels();
  btn.textContent = 'Units: ' + (units.metric ? 'km' : 'miles');
  $('h-sp-u').textContent = l.speed;
  $('h-di-u').textContent = l.distance;
};
btn.addEventListener('click', () => setMetric(!units.metric));
onUnits(label);
label();
