'use strict';
/* node test_deck.js: the song player sample by sample, and the beat finder on songs whose beat is known. */
const assert = require('assert'), {DeckCore, songTempo, songShape} = require('./ui/deck.js'), G = require('./ui/grooves.js'), S = require('./ui/sounds.js');
const RATE = 8000, N = 128, ramp = (n, f = i => i % 20000) => { const d = new Int16Array(n); for (let i = 0; i < n; i++) d[i] = f(i); return [d, d.slice()]; };
class Rig {
  constructor(pcm = ramp(80000), rate = RATE) { this.said = []; this.t = 0; this.out = []; this.core = new DeckCore(RATE, m => this.said.push(m)); this.do({do: 'load', pcm, rate}); }
  do(c) { this.core.command(c); }
  to(f) { while (this.t < f) { const o = [new Float32Array(N), new Float32Array(N)]; this.core.process(this.t, o, N); for (const v of o[0]) this.out.push(v * 32768); this.t += N; } }
  at(f) { return this.out[f]; }
}
const near = (a, b, w, e = 1) => assert(Math.abs(a - b) <= e, `${w}: ${a} != ${b}`);
/* A song from our own phrases, at another rate, starting somewhere in the middle of nowhere. */
function song(style, bpm, lead, bars = 32) {
  const rate = 11025, bar = 240 / bpm, len = Math.round((lead + bars * bar + 1) * rate), x = new Float32Array(len);
  for (let p = 0; p < 6; p++) { const [l] = G.render(style, p, bar); for (let b = p < 2 ? 0 : 8; b < bars; b += 4) { const at = lead + b * bar; for (let i = 0; i < Math.floor(4 * bar * rate); i++) { const s = i * G.SR / rate, k = Math.floor(s), o = Math.round(at * rate) + i; if (o < len && k + 4 < l.length) x[o] += (l[k] + l[k + 1] + l[k + 2] + l[k + 3]) / 4; } } }
  return [x, rate];
}
const tests = {
  'plays, pauses and starts on the exact frame'() {
    const r = new Rig(); r.do({do: 'play', at: 1000}); r.to(3000); assert.equal(r.at(999), 0); near(r.at(2000), 1000, 'one second in'); r.do({do: 'stop'}); const p = r.core.pos; r.to(4000); assert.equal(r.at(3500), 0); near(r.core.pos, p + 40, 'stops after the fade', 3); assert(r.said.some(m => m.on));
  },
  'another sample rate and another tempo'() { const r = new Rig(ramp(80000), 16000); r.do({do: 'play', at: 0}); r.to(2000); near(r.at(1500), 3000, 'twice as fast'); r.do({do: 'tempo', to: .5}); const p = r.core.pos, t = r.t; r.to(t + 1024); near(r.core.pos - p, 1024, 'half of it', 2); },
  'a loop comes round without losing time'() {
    const r = new Rig(); r.do({do: 'play', at: 0}); r.to(1024); r.do({do: 'loop', from: 1000, to: 3000}); r.to(11000); near(r.at(10500), 1000 + (10500 - 1000) % 2000, 'eighth time round', 2);
    r.do({do: 'loop', to: 0}); const p = r.core.pos; r.to(r.t + 4096); near(r.core.pos, p + 4096, 'goes on', 2);
  },
  'jumping does not click'() { const r = new Rig(ramp(80000, i => i < 40000 ? 12000 : -12000)); r.do({do: 'play', at: 0}); r.to(4096); r.do({do: 'shift', by: 50000}); r.to(8192); let worst = 0; for (let i = 2000; i < 8000; i++) worst = Math.max(worst, Math.abs(r.at(i) - r.at(i - 1))); assert(worst < 800, `step ${worst}`); assert(r.at(6000) < -11000); },
  'the brake slows down, then stops'() { const r = new Rig(); r.do({do: 'play', at: 0}); r.to(1024); r.do({do: 'brake', over: .5}); r.to(1024 + 5000); assert.equal(r.core.on, false); near(r.core.pos, 1024 + 2000, 'half the way of full speed', 60); r.do({do: 'play', spin: .25}); const p = r.core.pos; r.to(r.t + 4096); near(r.core.pos - p, 4096 - 1000, 'spins up', 60); },
  'scratching keeps the song running underneath'() {
    const r = new Rig(); r.do({do: 'play', at: 0}); r.to(4096); r.do({do: 'hold', on: true}); r.to(6144); const still = r.core.pos; r.to(8192); near(r.core.pos, still, 'the hand holds it', 30); near(r.at(8000), 0, 'silent', 200);
    r.do({do: 'push', by: 800}); r.to(9216); near(r.core.pos, still + 800, 'moved by the knob', 60); r.do({do: 'push', by: -800}); r.to(12288); r.do({do: 'hold', on: false}); r.to(13312); near(r.core.pos, 13312, 'back where it would be', 3);
    r.do({do: 'baby', over: .5, turns: 2}); r.to(r.t + 5120); near(r.core.pos, r.t, 'the same after a scratch of its own', 3); assert.equal(r.core.hand, null);
  },
  'a piece of it can be taken'() { const r = new Rig(); r.do({do: 'grab', from: 1000, to: 1500}); const g = r.said.at(-1).grab; assert.deepEqual([g.length, g[0].length, g[0][0], g[1][499]], [2, 500, 1000, 1499]); },
  'the end is reported'() { const r = new Rig(ramp(5000)); r.do({do: 'play', at: 0}); r.to(6144); assert.equal(r.core.on, false); assert(r.said.at(-1).ended); r.do({do: 'play'}); r.to(8192); assert(r.core.on && r.core.pos < 3000); },
  'tempo changes slowly when asked'() { const r = new Rig(); r.do({do: 'play', at: 0}); r.do({do: 'tempo', to: 1.1, over: 1}); r.to(RATE * 1.5); near(r.core.step, 1.1, 'arrived', 1e-6); near(r.core.pos, RATE * 1.05 + (r.t - RATE) * 1.1, 'on the way', 3); },
  'finds the beat of songs it does not know'() {
    for (const [style, bpm, lead] of [['house', 124, .731], ['street', 91.37, 1.9], ['night', 78, .2], ['party', 101.5, 3.21], ['keys', 86, .05], ['trap', 140, .6], ['house', 128.02, 2.2]]) {
      const [x, rate] = song(style, bpm, lead), t = songTempo(x, rate), ratio = t.bpm / bpm, fold = 2 ** Math.round(Math.log2(ratio)), beat = 60 / bpm, off = (((t.first - lead) / beat) % 1 + 1.5) % 1 - .5, bar = (((t.first - lead) / beat / 4) % 1 + 1.5) % 1 - .5;
      if (process.argv[2] === '-v') console.log(style, bpm, '->', t.bpm, 'fold', fold, 'off', (off * beat * 1000).toFixed(1), 'ms, bar', (bar * 4).toFixed(2), 'beats, sure', t.sure, t.cues.map(c => ((c - lead) / beat / 4).toFixed(2)).join());
      assert(Math.abs(ratio / fold - 1) < .0002, `${style} ${bpm}: ${t.bpm}`); assert(style === 'trap' || fold === 1, `${style} ${bpm}: ${t.bpm}`); if (style === 'party') continue; // everything there falls between the beats; the page has a button for such songs
      assert(Math.abs(off * beat) < .012, `${style} beat off by ${off * beat}`); assert(Math.abs(bar) < .02, `${style} bar off by ${bar * 4} beats`);
    }
  },
  'the same speed at every sound card'() { // the first guess is up to a hundredth off here
    const bpm = 124, bar = 240 / bpm, blocks = [[2], [2, 3], [0, 2, 3], [0, 1, 2, 3], [0, 1, 2, 3, 5], [0, 1, 2, 3, 4, 5, 6], [2, 5], [0, 1, 2, 3, 4, 5, 6], [0, 1, 3, 4], [0, 3]], n = Math.round(bar * 4 * G.SR), all = new Float32Array(n * blocks.length), made = {};
    blocks.forEach((parts, b) => { for (const p of parts) { const [l, r] = made[p] = made[p] || G.render('house', p, bar); for (let i = 0; i < n; i++) all[b * n + i] += (l[i] + r[i]) / 2; } });
    for (const rate of [11025, 12000]) { const x = new Float32Array(Math.floor(all.length / G.SR * rate)), w = G.SR / rate; for (let i = 0; i < x.length; i++) { let v = 0; for (let k = 0; k < 4; k++) v += all[Math.floor((i + k / 4) * w)] || 0; x[i] = v / 4; } const t = songTempo(x, rate); assert(Math.abs(t.bpm - bpm) < .01, `${rate}: ${t.bpm}`); assert(Math.abs(t.first % bar) < .03, `${rate}: first beat at ${t.first}`); }
  },
  'silence and noise do not break it'() { const n = new Float32Array(11025 * 20); assert(Number.isFinite(songTempo(n, 11025).bpm)); let s = 1; const t = songTempo(n.map(() => (s = s * 16807 % 2147483647) / 2147483647 - .5), 11025); assert(t.sure < .3, `sure of noise ${t.sure}`); assert.equal(songTempo(new Float32Array(500), 11025).sure, 0); },
  'the picture'() { const l = new Float32Array(44100).map((_, i) => i < 22050 ? .5 : 0), s = songShape(l, l, 44100); assert.equal(s.top.length, 100); assert.equal(s.top[10], 127); assert.equal(s.top[80], 0); },
};
let bad = 0; for (const [name, run] of Object.entries(tests)) { try { run(); } catch (e) { bad++; console.log('FAIL', name, '\n ', String(e.stack).slice(0, 500)); } }
if (bad) process.exit(1); console.log(`deck: ${Object.keys(tests).length} OK`);
