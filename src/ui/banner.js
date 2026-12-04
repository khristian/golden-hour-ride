// The banner: a marker's name (course.json's markers), and its lap, shown for a few seconds as the rider reaches it.
import { course } from '../course/course.js';
import { LEN, alongRoad } from '../course/road.js';
import { reached } from '../markers.js';

const LEAD = 40, // metres: shown as the board beside the road comes into view
  SHOW = 6; // seconds
const marks = (course.markers ?? []).map((m) => ({ ...m, s: alongRoad(m.at) }));
const ats = marks.map((m) => m.s);
const box = document.createElement('div'),
  title = document.createElement('b'),
  detail = document.createElement('span');
box.id = 'banner';
box.append(title, detail);
if (marks.length) document.body.append(box);

let last = NaN,
  until = 0;
export function updateBanner(s, now) {
  if (!marks.length) return;
  if (!Number.isNaN(last)) {
    const k = reached(last, s, ats, LEN, LEAD);
    if (k >= 0) {
      title.textContent = marks[k].title; // text, not HTML: course files are contributed
      detail.textContent = marks[k].detail ?? '';
      box.classList.add('on');
      until = now + SHOW;
    }
  }
  last = s;
  if (until && now > until) {
    box.classList.remove('on');
    until = 0;
  }
}
