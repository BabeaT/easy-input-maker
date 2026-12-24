'use strict';
/* node test_looper.js: the loop recorder, sample by sample. */
const assert = require('assert'), {LoopCore, MixTap, firstLoop} = require('./ui/looper.js');
const RATE = 1000 * 8, N = 128, near = (a, b, why) => assert(Math.abs(a - b) < 1e-4, `${why}: ${a} != ${b}`);
const buf = (s = 60) => [new Float32Array(RATE * s + 800), new Float32Array(RATE * s + 800)];

/* A page and its clock: hits are single-sample clicks, results are read back per frame. */
class Rig {
  constructor() { this.out = [[], [], [], [], []]; this.clicks = new Map(); this.said = []; this.core = new LoopCore(RATE, m => this.said.push(m)); this.tap = new MixTap(m => this.said.push(m)); this.t = 0; }
  hit(at, v = 1) { this.clicks.set(at, (this.clicks.get(at) || 0) + v); }
  to(frame) {
    while (this.t < frame) {
      const L = new Float32Array(N); for (let k = 0; k < N; k++) L[k] = this.clicks.get(this.t + k) || 0;
      const outs = this.out.map(() => [new Float32Array(N), new Float32Array(N)]);
      this.core.process(this.t, [L, L], outs, N); this.tap.process(this.t, outs[0], N);
      outs.forEach((o, q) => { for (let k = 0; k < N; k++) if (Math.abs(o[0][k]) > 1e-6) this.out[q][this.t + k] = o[0][k]; });
      this.t += N;
    }
  }
  heard(q, from, to) { return Object.keys(this.out[q]).map(Number).filter(f => f >= from && f < to); }
  state(q) { return this.core.tracks[q].state; }
  do(c) { this.core.command(c); }
}
const BAR = RATE * 2; // 120 BPM
const first = (r, hits = [0, 4000, 8000]) => { // one bar starting at 16000
  r.do({do: 'rec', i: 0, at: 16000, buf: buf(), first: true}); for (const h of hits) r.hit(16000 + h); r.to(16000 + BAR - 1000);
  r.do({do: 'close', i: 0, end: r.t, len: BAR, hits: hits.map(h => 16000 + h)});
};
const tests = {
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
  'length of the first loop'() {
    assert.deepEqual(firstLoop(3.8, 120, true), {seconds: 4, bpm: 120}); assert.deepEqual(firstLoop(.3, 120, true), {seconds: 2, bpm: 120});
    const f = firstLoop(5, 92, false); assert.equal(f.seconds, 5); near(f.bpm, 96, 'tempo from what was played');
  },
};
let bad = 0; for (const [name, run] of Object.entries(tests)) { try { run(); } catch (e) { bad++; console.log('FAIL', name, '\n ', String(e.message).slice(0, 400)); } }
if (bad) process.exit(1); console.log(`looper: ${Object.keys(tests).length} OK`);
