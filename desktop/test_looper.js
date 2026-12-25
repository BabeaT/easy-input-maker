'use strict';
/* node test_looper.js: the loop recorder, sample by sample. */
const assert = require('assert'), {LoopCore, MixTap, Gate, chirp, findDelay, firstLoop} = require('./ui/looper.js');
const RATE = 1000 * 8, N = 128, near = (a, b, why, e = 1e-4) => assert(Math.abs(a - b) < e, `${why}: ${a} != ${b}`);
const buf = (s = 60) => [new Float32Array(RATE * s + 800), new Float32Array(RATE * s + 800)];

/* A page and its clock: hits are single-sample clicks, results are read back per frame. */
class Rig {
  constructor() { this.out = [[], [], [], [], []]; this.clicks = new Map(); this.voice = new Map(); this.said = []; this.core = new LoopCore(RATE, m => this.said.push(m)); this.tap = new MixTap(m => this.said.push(m)); this.t = 0; }
  hit(at, v = 1) { this.clicks.set(at, (this.clicks.get(at) || 0) + v); }
  sing(at, v = 1) { this.voice.set(at + MIC, v); } // arrives late
  to(frame) {
    while (this.t < frame) {
      const L = new Float32Array(N), M = new Float32Array(N); for (let k = 0; k < N; k++) { L[k] = this.clicks.get(this.t + k) || 0; M[k] = this.voice.get(this.t + k) || 0; }
      const outs = this.out.map(() => [new Float32Array(N), new Float32Array(N)]);
      this.core.process(this.t, [L, L], [M], outs, N); this.tap.process(this.t, outs[0], N);
      outs.forEach((o, q) => { for (let k = 0; k < N; k++) if (Math.abs(o[0][k]) > 1e-6) this.out[q][this.t + k] = o[0][k]; });
      this.t += N;
    }
  }
  heard(q, from, to) { return Object.keys(this.out[q]).map(Number).filter(f => f >= from && f < to); }
  state(q) { return this.core.tracks[q].state; }
  do(c) { this.core.command(c); }
}
const MIC = 900, BAR = RATE * 2; // 120 BPM
const first = (r, hits = [0, 4000, 8000]) => { // one bar starting at 16000
  r.do({do: 'rec', i: 0, at: 16000, buf: buf(), first: true}); for (const h of hits) r.hit(16000 + h); r.to(16000 + BAR - 1000);
  r.do({do: 'close', i: 0, end: r.t, len: BAR, hits: hits.map(h => 16000 + h)});
};
const tests = {
  'a track is handed over as it sounds, layer included'() {
    const r = new Rig(); first(r); r.to(16000 + BAR + 1000); const l = [new Float32Array(BAR), new Float32Array(BAR)]; r.do({do: 'dub', i: 0, at: r.t, nudge: 0, buf: l}); const at = r.t + 2000; r.hit(at, 2.5); r.to(at + 200); r.do({do: 'play', i: 0}); r.to(r.t + 200);
    const read = () => { r.said = []; r.do({do: 'dump', i: 0}); r.to(r.t + N * 40); const p = r.said.filter(m => m.dump === 0); assert(p.at(-1).last); const a = p.flatMap(m => [...m.pcm]); assert.equal(a.length, BAR * 2); return a; };
    const p = (at - 16000) % BAR, a = read(); near(a[p * 2] / 8192, 2.5, 'the new hit', .01); near(a[8000 * 2] / 8192, 1, 'the old one', .01); r.do({do: 'undo', i: 0}); assert.equal(read()[p * 2], 0);
    r.said = []; r.do({do: 'dump', i: 3}); r.to(r.t + N); assert.deepEqual([r.said[0].dump, r.said[0].pcm.length, r.said[0].last], [3, 0, true]);
  },
  'a loop made elsewhere keeps the bars'() {
    const r = new Rig(); first(r); r.to(16000 + BAR + 500); const b = [new Float32Array(BAR), new Float32Array(BAR)]; b[0][6000] = b[1][6000] = 1;
    r.do({do: 'load', i: 2, buf: b, anchor: 16000, play: true}); r.to(16000 + 3 * BAR); assert.deepEqual(r.heard(2, 0, 16000 + 3 * BAR), [16000 + BAR + 6000, 16000 + 2 * BAR + 6000]);
    const e = new Rig(); e.to(1000); e.do({do: 'load', i: 0, buf: b.map(d => d.slice()), anchor: 0, master: {start: 0, len: BAR}, play: false}); assert.equal(e.state(0), 'stop'); assert.equal(e.said.at(-1).master.len, BAR);
    e.do({do: 'dub', i: 0, at: e.t, nudge: 0, buf: [new Float32Array(BAR), new Float32Array(BAR)]}); assert.equal(e.state(0), 'dub');
  },
  'an early press records to the end of the bar, then repeats exactly'() {
    const r = new Rig(); first(r); assert.equal(r.state(0), 'rec'); r.hit(16000 + BAR - 200, .5); r.to(16000 + 3 * BAR);
    assert.equal(r.state(0), 'play'); const e = 16000 + BAR;
    assert.deepEqual(r.heard(0, e + 60, e + BAR), [4000, 8000, BAR - 200].map(h => e + h)); assert(r.heard(0, e + BAR, e + BAR + 1).length); near(r.out[0][e + BAR + 4000], 1, 'level');
  },
  'a late press joins in time'() {
    const r = new Rig(); r.do({do: 'rec', i: 0, at: 16000, buf: buf(), first: true}); r.hit(20000); r.to(16000 + BAR + 1500);
    r.do({do: 'close', i: 0, end: r.t, len: BAR, hits: [20000]}); r.to(16000 + 2 * BAR); assert.deepEqual(r.heard(0, 0, r.t), [20000 + BAR]);
  },
  'an early first beat is kept, at the end of the loop'() {
    const r = new Rig(); first(r, [-100, 4000]); r.to(16000 + 3 * BAR); assert.deepEqual(r.heard(0, 16000 + BAR + 60, 16000 + 2 * BAR), [4000, BAR - 100].map(h => 16000 + BAR + h));
  },
  'without a rhythm the attack before the command arrived is not lost'() {
    const r = new Rig(); r.hit(5000); r.to(5120); r.do({do: 'rec', i: 0, at: 5000, buf: buf(), first: true}); r.hit(9000); r.to(17000);
    r.do({do: 'close', i: 0, end: 17000, len: 12000, hits: [5000, 9000]}); r.to(17000 + 24000); assert.deepEqual(r.heard(0, 20000, 32000), [21000, 29000]);
  },
  'later tracks lock to the first, over several rounds, whatever moment they start'() {
    const r = new Rig(); first(r); const e = 16000 + BAR; r.to(e + 10000);
    r.do({do: 'rec', i: 1, at: r.t, buf: buf()}); const hits = [e + BAR - 50, e + BAR + 3000, e + 2 * BAR + 5000]; hits.forEach(h => r.hit(h)); r.to(e + 3 * BAR + 300);
    r.do({do: 'close', i: 1, end: r.t, hits}); r.to(e + 7 * BAR); assert.equal(r.core.tracks[1].len, 2 * BAR);
    assert.deepEqual(r.heard(1, e + 3 * BAR + 400, e + 5 * BAR), [3000, BAR + 5000, 2 * BAR - 50].map(h => e + 3 * BAR + h));
  },
  'overdub, undo, redo, and a second overdub keeping the first'() {
    const r = new Rig(); first(r, [4000]); const e = 16000 + BAR; r.to(e + 128); r.do({do: 'dub', i: 0, buf: buf(2)}); r.hit(e + 6000, .5); r.to(e + BAR);
    r.do({do: 'play', i: 0}); r.to(e + 2 * BAR); assert.deepEqual(r.heard(0, e + BAR, e + 2 * BAR), [4000, 6000].map(h => e + BAR + h));
    r.do({do: 'undo', i: 0}); r.to(e + 3 * BAR); assert.deepEqual(r.heard(0, e + 2 * BAR + 100, e + 3 * BAR), [e + 2 * BAR + 4000]);
    r.do({do: 'undo', i: 0}); r.do({do: 'dub', i: 0, buf: buf(2)}); r.hit(e + 3 * BAR + 9000, .25); r.to(e + 4 * BAR); r.do({do: 'play', i: 0}); r.to(e + 5 * BAR);
    assert.deepEqual(r.heard(0, e + 4 * BAR, e + 5 * BAR), [4000, 6000, 9000].map(h => e + 4 * BAR + h)); near(r.out[0][e + 4 * BAR + 6000], .5, 'merged once');
    r.do({do: 'undo', i: 0}); r.to(e + 6 * BAR); assert.deepEqual(r.heard(0, e + 5 * BAR + 100, e + 6 * BAR), [4000, 6000].map(h => e + 5 * BAR + h));
  },
  'what rings over the end is heard at the start, a new hit is not'() {
    const r = new Rig(); first(r, [4000]); const e = 16000 + BAR; for (let k = -500; k < 800; k++) r.hit(e + k, .1); r.hit(e + 1000); r.to(e + 1024); r.do({do: 'cut', at: e + 1000}); r.hit(e + 1500); r.to(e + 2 * BAR);
    near(r.out[0][e + BAR + 300], .1, 'tail'); for (const h of [1000, 1500]) assert.equal(r.out[0][e + BAR + h], undefined);
  },
  'stop, play, clear and restore stay in time'() {
    const r = new Rig(); first(r, [4000]); const e = 16000 + BAR; r.to(e + 100); r.do({do: 'stop', i: 0}); r.to(e + BAR); assert.deepEqual(r.heard(0, e + 200, e + BAR), []);
    r.do({do: 'play'}); r.to(e + 2 * BAR); assert.deepEqual(r.heard(0, e + BAR, e + 2 * BAR), [e + BAR + 4000]);
    r.do({do: 'clear', i: 0}); r.to(e + 3 * BAR); assert.deepEqual(r.heard(0, e + 2 * BAR + 100, e + 3 * BAR), []); assert.equal(r.said.at(-1).tracks[0].state, 'empty');
    r.do({do: 'undo', i: 0}); r.to(e + 4 * BAR); assert.deepEqual(r.heard(0, e + 3 * BAR, e + 4 * BAR), [e + 3 * BAR + 4000]);
  },
  'tape stop and back lands on the beat again'() {
    const r = new Rig(); first(r, [4000]); const e = 16000 + BAR; r.to(e + 100); r.do({do: 'speed', i: 0, to: 0}); r.to(e + 4 * BAR); assert.deepEqual(r.heard(0, e + 3 * BAR, e + 4 * BAR), []);
    r.do({do: 'speed', i: 0, to: 1}); r.to(e + 8 * BAR); assert.deepEqual(r.heard(0, e + 7 * BAR, e + 8 * BAR), [e + 7 * BAR + 4000]);
  },
  'an overdub keeps the attack that came before its command'() {
    const r = new Rig(); first(r, [4000]); const e = 16000 + BAR; r.hit(e + 6000); r.to(e + 6144); r.do({do: 'cut', at: e + 6000}); r.do({do: 'dub', i: 0, buf: buf(2), at: e + 6000}); r.to(e + BAR); r.do({do: 'play', i: 0}); r.to(e + 2 * BAR);
    assert.deepEqual(r.heard(0, e + BAR, e + 2 * BAR), [4000, 6000].map(h => e + BAR + h)); near(r.out[0][e + BAR + 6000], 1, 'once');
  },
  'overdubs can be moved earlier'() {
    const r = new Rig(); first(r, [4000]); const e = 16000 + BAR; r.to(e + 128); r.do({do: 'dub', i: 0, buf: buf(2), nudge: 400}); r.hit(e + 8400); r.to(e + BAR); r.do({do: 'play', i: 0}); r.to(e + 2 * BAR);
    assert.deepEqual(r.heard(0, e + BAR, e + 2 * BAR), [4000, 8000].map(h => e + BAR + h));
  },
  'a new first track forgets the old ones; giving up leaves nothing'() {
    const r = new Rig(); first(r); r.to(40000); r.do({do: 'clear', i: 0}); r.do({do: 'rec', i: 2, at: 48000, buf: buf(), first: true}); assert.equal(r.core.master, null); assert.equal(r.core.tracks[0].base, null);
    r.do({do: 'undo', i: 2}); assert.equal(r.state(2), 'empty'); r.to(60000);
  },
  'export takes exactly the frames asked for'() {
    const r = new Rig(); first(r, [4000]); const e = 16000 + BAR; r.tap.command({do: 'tap', from: e + BAR, frames: BAR}); r.to(e + 3 * BAR); const w = r.said.filter(m => m.wav), all = w.flatMap(m => [...m.wav]);
    assert.equal(all.length, BAR * 2); assert.equal(all[8000], 32767); assert.deepEqual(w.map(m => m.last), [...Array(w.length - 1).fill(false), true]);
  },
  'the microphone closes by itself, on the beat, with pads in the same take'() {
    const r = new Rig(), at = 16000, e = at + BAR; r.do({do: 'rec', i: 0, at, buf: buf(), first: true, len: BAR, mic: MIC});
    r.sing(at - 200); r.sing(at - 2000); r.sing(at + 500); r.hit(at + 4000); r.sing(e - 100); r.sing(e + 300); r.to(e + 2 * BAR); assert.equal(r.state(0), 'play'); assert.deepEqual(r.core.master, {start: at, len: BAR});
    assert.deepEqual(r.heard(0, e + BAR, e + 2 * BAR), [500, 4000, BAR - 200, BAR - 100].map(h => e + BAR + h)); assert.deepEqual(r.heard(0, e + 60, e + 600), [e + 500]);
  },
  'a sung track and a sung overdub on running loops'() {
    const r = new Rig(); first(r, [4000]); const e = 16000 + BAR; r.to(e + 5000); r.do({do: 'rec', i: 3, at: e + BAR, buf: buf(), len: 2 * BAR, mic: MIC}); r.sing(e + BAR + 700); r.sing(e + 2 * BAR + 800); r.to(e + 4 * BAR);
    assert.equal(r.core.tracks[3].len, 2 * BAR); assert.deepEqual(r.heard(3, e + 3 * BAR, e + 4 * BAR), [e + 3 * BAR + 700]); r.do({do: 'dub', i: 0, at: e + 5 * BAR, len: BAR, mic: MIC, buf: buf(2)}); r.sing(e + 5 * BAR + 900); r.sing(e + 6 * BAR - 100); r.sing(e + 6 * BAR + 1200);
    r.to(e + 6 * BAR); assert.equal(r.state(0), 'play'); r.to(e + 8 * BAR); assert.deepEqual(r.heard(0, e + 7 * BAR, e + 8 * BAR), [900, 4000, BAR - 100].map(h => e + 7 * BAR + h)); assert.equal(r.said.at(-1).tracks[0].state, 'play');
  },
  'throwing a sung take away'() {
    const r = new Rig(); first(r, [4000]); const e = 16000 + BAR; r.to(e + 100); r.do({do: 'dub', i: 0, at: e + BAR, len: BAR, mic: MIC, buf: buf(2)}); r.sing(e + BAR + 900); r.to(e + BAR + 3000); r.do({do: 'drop', i: 0}); r.to(e + 4 * BAR);
    assert.deepEqual(r.heard(0, e + 3 * BAR, e + 4 * BAR), [e + 3 * BAR + 4000]); r.do({do: 'rec', i: 1, at: e + 5 * BAR, buf: buf(), len: BAR, mic: MIC}); r.do({do: 'drop', i: 1}); r.to(e + 7 * BAR); assert.equal(r.state(1), 'empty');
  },
  'the gate opens in time and closes on noise'() {
    const g = new Gate(48000), x = new Float32Array(48000), y = new Float32Array(48000); for (let k = 0; k < x.length; k++) x[k] = (k % 2 ? 1 : -1) * .003; for (let k = 20000; k < 22000; k++) x[k] = .5 * Math.sin(k * .1); g.process(x, y);
    assert.equal(y[15000], 0); near(y[20192 + 100], x[20100], 'attack kept'); assert.equal(y[45000], 0);
  },
  'measuring the delay through a poor microphone'() {
    const rate = 44100, x = new Float32Array(rate * 4), c = chirp(rate), marks = [0, 1, 2, 3, 4].map(k => Math.round(rate * (.1 + .7 * k))); let q = 7; const noise = () => (q = q * 16807 % 2147483647) / 1073741823 - 1;
    for (let k = 0; k < x.length; k++) x[k] = noise() * .02; for (const m of marks) for (let k = 0; k < c.length; k++) { x[m + 5733 + k] += c[k] * .08; x[m + 6900 + k] -= c[k] * .04; }
    const d = findDelay(x, marks, rate); assert(Math.abs(d - 5733 / rate) < .0005, 'got ' + d); for (let k = 0; k < x.length; k++) x[k] = noise() * .1; assert.equal(findDelay(x, marks, rate), null);
  },
  'length of the first loop'() {
    assert.deepEqual(firstLoop(3.8, 120, true), {seconds: 4, bpm: 120}); assert.deepEqual(firstLoop(.3, 120, true), {seconds: 2, bpm: 120});
    const f = firstLoop(5, 92, false); assert.equal(f.seconds, 5); near(f.bpm, 96, 'tempo from what was played');
  },
};
let bad = 0; for (const [name, run] of Object.entries(tests)) { try { run(); } catch (e) { bad++; console.log('FAIL', name, '\n ', String(e.message).slice(0, 400)); } }
if (bad) process.exit(1); console.log(`looper: ${Object.keys(tests).length} OK`);
