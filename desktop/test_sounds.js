'use strict';
/* node test_sounds.js: every built-in sound and kit is usable. */
const assert = require('assert');
const S = require('./ui/sounds.js');
const table = [];
for (const s of Object.values(S.LIB)) {
  const x = s.make(), again = s.make();
  let peak = 0, sum = 0, dc = 0;
  for (const v of x) { assert(Number.isFinite(v), s.id); peak = Math.max(peak, Math.abs(v)); sum += v * v; dc += v; }
  assert(peak > .3 && peak <= .96, `${s.id} peak ${peak}`);
  assert(Math.abs(dc / x.length) < .02, `${s.id} dc`);
  assert(x.length >= 480 && x.length <= S.SR * 3, `${s.id} length`);
  assert(Math.abs(x[x.length - 1]) < .001, `${s.id} ends with a click`);
  assert(S.CATS[s.cat], s.id);
  assert.deepStrictEqual(x, again, `${s.id} differs each time`);
  // Drums must answer at once: the loudest moment is near the start.
  if (['KICK', 'SNARE', 'HAT', 'PERC'].includes(s.cat)) { const first = x.findIndex(v => Math.abs(v) > peak * .2); assert(first < S.SR * .015, `${s.id} starts late: ${first}`); }
  let hf = 0; for (let i = 1; i < x.length; i++) hf += (x[i] - x[i - 1]) ** 2;
  table.push([s.id, (x.length / S.SR).toFixed(2), Math.sqrt(sum / x.length).toFixed(3), Math.round(Math.acos(1 - hf / sum / 2) * S.SR / 2 / Math.PI)]);
}
for (const k of S.KITS) {
  assert.strictEqual(k.pads.length, 8);
  for (const p of k.pads) assert(S.LIB[p.snd] && ['shot', 'hold', 'loop'].includes(p.mode), `${k.id} ${p.snd}`);
  for (const [i, row] of Object.entries(k.beat)) assert(+i < 8 && row.length === 32 && /^[xo.]+$/.test(row), `${k.id} ${i} ${row.length}`);
}
if (process.argv[2] === '-v') console.table(table);
console.log(`${table.length} sounds, ${S.KITS.length} kits OK`);
