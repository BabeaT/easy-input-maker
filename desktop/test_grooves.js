'use strict';
/* node test_grooves.js: every phrase loops cleanly at any speed, every lesson can be played. */
const assert = require('assert');
const S = require('./ui/sounds.js'), G = require('./ui/grooves.js');
const rows = []; let phrases = 0;
assert.deepStrictEqual(Object.keys(G.STYLES), S.KITS.map(k => k.id));
for (const kit of S.KITS) {
  const st = G.STYLES[kit.id], bar = 240 / kit.bpm, all = [new Float32Array(Math.round(bar * 4 * G.SR)), new Float32Array(Math.round(bar * 4 * G.SR))]; assert.strictEqual(st.parts.length, 8);
  st.parts.forEach((part, i) => {
    for (const row of part) { if (row.p) assert(S.LIB[row.snd] && [16, 32, 64].includes(row.p.length) && /^[xo.]+$/.test(row.p), `${kit.id} ${i} ${row.snd} ${row.p.length}`); else for (const [at, , len] of row.d) assert(at >= 0 && at < 64 && len > 0, `${kit.id} ${i}`); }
    const x = G.render(kit.id, i, bar); let peak = 0, sum = 0;
    for (const c of [0, 1]) { assert.strictEqual(x[c].length, Math.round(bar * 4 * G.SR)); x[c].forEach((v, k) => { assert(Number.isFinite(v)); peak = Math.max(peak, Math.abs(v)); sum += v * v; all[c][k] += v; }); }
    assert(peak > .08 && peak < 1.3, `${kit.id} ${i} peak ${peak}`); const off = 20 * Math.log10(G.loudness(x)) - G.LEVEL[i]; assert(off < 1.5 && off > -7, `${kit.id} ${i} level ${off}`);
    let steep = 0; for (let k = 1; k < x[0].length; k++) steep = Math.max(steep, Math.abs(x[0][k] - x[0][k - 1]));
    assert(Math.abs(x[0][0] - x[0][x[0].length - 1]) <= steep, `${kit.id} ${i} seam`); // no harder than a drum hit inside
    rows.push([kit.id, G.PARTS[i], peak.toFixed(2), Math.sqrt(sum / x[0].length / 2).toFixed(3)]); phrases++;
  });
  let peak = 0, sum = 0; for (const v of all[0]) { peak = Math.max(peak, Math.abs(v)); sum += v * v; } rows.push([kit.id, '全部', peak.toFixed(2), Math.sqrt(sum / all[0].length).toFixed(3)]);
}
assert.strictEqual(G.render('house', 0, 1.7371)[0].length, Math.round(1.7371 * 4 * G.SR));
for (const l of G.LESSONS) {
  const kit = S.KITS.find(k => k.id === l.kit), steps = G.lessonSteps(l); assert(kit && [8, 16].includes(steps.length), l.id);
  assert(steps.every(k => k === -1 || kit.pads[k]), l.id); assert(steps[0] >= 0, l.id); const loop = G.renderLesson(l, 2)[0]; assert.strictEqual(loop.length, G.SR * steps.length / 4); assert(loop.some(v => Math.abs(v) > .3) && loop.every(v => Math.abs(v) < 2), l.id); assert(l.bpm.length === 3 && l.bpm[0] < l.bpm[2], l.id);
}
if (process.argv[2] === '-v') console.table(rows);
console.log(`${phrases} phrases, ${G.LESSONS.length} lessons OK`);
