'use strict';
/* The five-track loop recorder. Runs inside the audio thread, so a loop closes
   and repeats on the exact sample; the page only sends commands. Times are
   absolute frames of the audio clock. No browser API here: test_looper.js
   drives it directly. */
class LoopCore {
  constructor(rate, post) {
    this.rate = rate; this.post = post || (() => {}); this.now = 0; this.master = null;
    this.LEAD = Math.round(rate * .1);           // a hit this early still belongs to the next bar
    this.FADE = 1 / Math.round(rate * .005); this.TAIL = rate * 2;
    this.past = [new Float32Array(rate >> 1), new Float32Array(rate >> 1)]; // commands arrive a little after the sound
    this.tracks = Array.from({length: 5}, () => this.fresh());
  }
  fresh() {
    return {state: 'empty', gone: false, base: null, layer: null, merge: null, merged: 0, layerOn: true, layerGain: 1, len: 0, anchor: 0, nudge: 0, gain: 0,
      from: 0, closeAt: 0, hits: null, tail: 0, tailFrom: 0, tailTo: null, speed: 1, speedTo: 1, pos: 0, loose: false, resync: false};
  }
  report() { this.post({tracks: this.tracks.map(t => ({state: t.gone ? 'empty' : t.state, gone: t.gone, layer: !!t.layer, layerOn: t.layerOn, len: t.len, anchor: t.anchor})), master: this.master}); }

  command(c) {
    const t = this.tracks[c.i];
    if (c.do === 'rec') this.record(c);
    else if (c.do === 'close') this.close(t, c);
    else if (c.do === 'dub' && t.base && !t.gone) {
      if (t.layer && t.layerOn) { this.flush(t); t.merge = t.layer; t.merged = 0; }
      t.layer = c.buf; t.layerOn = true; t.layerGain = 1; t.nudge = c.nudge || 0; t.tail = 0; t.state = 'dub';
      const size = this.past[0].length;
      for (let f = Math.max(c.at === undefined ? this.now : c.at, this.now - size, 0); f < this.now; f++) { const p = (((f - t.nudge - t.anchor) % t.len) + t.len) % t.len; for (const k of [0, 1]) t.layer[k][p] += this.past[k][f % size]; }
    } else if (c.do === 'play' || c.do === 'stop') {
      for (const x of c.i === undefined ? this.tracks : [t]) if (x.base && !x.gone && x.state !== 'rec') { if (x.state === 'dub') this.openTail(x, 'layer'); x.state = c.do; if (c.do === 'stop') x.tail = 0; }
    } else if (c.do === 'undo') this.undo(t);
    else if (c.do === 'clear') { if (t.state === 'rec') this.tracks[c.i] = this.fresh(); else if (t.base) { t.gone = true; t.state = 'stop'; t.tail = 0; } }
    else if (c.do === 'cut') { for (const x of this.tracks) if (x.tail > 0) this.cut(x, c.at); return; }
    else if (c.do === 'speed') { t.speedTo = c.to; return; }
    this.report();
  }

  record({i, at, buf, nudge, first}) {
    if (first) { this.master = null; this.tracks = this.tracks.map(() => this.fresh()); }
    const t = this.tracks[i] = this.fresh(), m = this.master;
    t.base = buf; t.state = 'rec'; t.nudge = m ? nudge || 0 : 0; t.anchor = m ? m.start + Math.floor((at - m.start) / m.len) * m.len : at; t.from = m ? at : at - this.LEAD;
    const size = this.past[0].length;
    for (let f = Math.max(t.from, this.now - size, 0); f < this.now; f++) this.write(t, f, this.past[0][f % size], this.past[1][f % size]);
  }
  write(t, frame, l, r) { const k = frame - t.nudge - t.anchor + this.LEAD; if (frame >= t.from && k >= 0 && k < t.base[0].length) { t.base[0][k] += l; t.base[1][k] += r; } }

  /* hits: when the pads were struck, to tell an early first beat and a ringing
     tail from playing on. len: only for the first track, which sets the length. */
  close(t, {end, len, hits}) {
    if (t.state !== 'rec') return; t.hits = (hits || []).map(h => h - t.nudge - t.anchor);
    const room = t.base[0].length - this.LEAD;
    if (!this.master) { t.len = Math.min(len, room); this.master = {start: t.anchor, len: t.len}; t.closeAt = t.anchor + t.len; if (this.now >= t.closeAt) this.finish(t, 0); return; }
    const m = this.master.len, late = Math.min(this.rate * .35, m / 4), skip = t.hits.length ? Math.max(0, Math.floor((t.hits[0] + this.LEAD) / m)) : 0;
    const n = Math.max(1, Math.min(Math.floor(room / m) - skip, Math.ceil((end - t.nudge - t.anchor - late) / m) - skip));
    t.len = n * m; this.finish(t, skip * m);
  }
  finish(t, skip) {
    const S = this.LEAD + skip, len = t.len, lead = Math.min(this.LEAD, len >> 1), got = this.now - t.nudge - t.anchor - skip, next = t.hits.map(h => h - skip).find(h => h >= len);
    const spill = Math.min(next === undefined ? got : next, got, 2 * len, t.base[0].length - S) - len, ramp = 1 / this.FADE;
    t.base = t.base.map(d => {
      const out = d.subarray(S, S + len); for (let k = 0; k < lead; k++) out[len - lead + k] += d[S - lead + k];
      for (let k = 0; k < spill; k++) out[k] += d[S + len + k] * (next === undefined ? 1 : Math.min(1, (spill - k) / ramp));
      return len < this.rate * 12 ? out.slice() : out;
    });
    t.anchor += skip; t.closeAt = 0; t.hits = null; t.state = 'play'; if (next === undefined) this.openTail(t, 'base');
  }
  openTail(t, to) { t.tailTo = to; t.tail = Math.min(this.TAIL, t.len); t.tailFrom = this.now; }
  /* The next hit belongs to something else, and some of it may be in the tail
     already: take that out again, with a short fade before it. */
  cut(t, at) {
    const size = this.past[0].length, R = 1 / this.FADE, to = t.tailTo === 'layer' ? t.layer : t.base; t.tail = 0;
    for (let f = Math.max(Math.floor(at - R), t.tailFrom, this.now - size); f < this.now; f++) { const p = (((f - t.nudge - t.anchor) % t.len) + t.len) % t.len, w = Math.min(1, 1 - (at - f) / R); for (const k of [0, 1]) to[k][p] -= this.past[k][f % size] * w; }
  }

  undo(t) {
    if (t.state === 'rec') { this.tracks[this.tracks.indexOf(t)] = this.fresh(); return; }
    if (!t.base) return; t.tail = 0;
    if (t.gone) { t.gone = false; t.state = 'play'; } else if (t.layer) { t.layerOn = !t.layerOn; if (t.state === 'dub') t.state = 'play'; } else { t.gone = true; t.state = 'stop'; }
  }
  /* The previous overdub becomes part of the track a little at a time. */
  flush(t, most = Infinity) {
    if (!t.merge) return; const to = Math.min(t.len, t.merged + most);
    for (let c = 0; c < 2; c++) { const a = t.base[c], b = t.merge[c]; for (let k = t.merged; k < to; k++) a[k] += b[k]; }
    t.merged = to; if (to >= t.len) t.merge = null;
  }

  process(frame, input, outs, n) {
    this.now = frame; const inL = input && input[0], inR = input && (input[1] || input[0]), size = this.past[0].length; let changed = false;
    for (let q = 0; q < 5; q++) {
      const t = this.tracks[q], out = outs && outs[q]; if (!t.base) continue;
      if (t.state === 'rec') {
        for (let k = 0; k < n; k++) {
          if (t.closeAt && frame + k >= t.closeAt) { this.now = frame + k; this.finish(t, 0); this.now = frame; changed = true; this.play(t, frame, k, n, inL, inR, out); break; }
          if (inL) this.write(t, frame + k, inL[k], inR[k]);
        }
      } else { this.flush(t, 8192); this.play(t, frame, 0, n, inL, inR, out); }
    }
    for (let k = 0; k < n; k++) { const w = (frame + k) % size; this.past[0][w] = inL ? inL[k] : 0; this.past[1][w] = inR ? inR[k] : 0; }
    this.now = frame + n; if (changed) this.report();
  }

  play(t, frame, from, n, inL, inR, out) {
    const [bL, bR] = t.base, len = t.len, want = (t.state === 'play' || t.state === 'dub') && !t.gone ? 1 : 0;
    for (let k = from; k < n; k++) {
      const f = frame + k; let at = (((f - t.anchor) % len) + len) % len, part = 0;
      if (t.speed !== t.speedTo) { t.speed += (t.speedTo - t.speed) * .0004; if (Math.abs(t.speedTo - t.speed) < .002) t.speed = t.speedTo; }
      if (t.speed !== 1 && !t.loose) { t.loose = true; t.pos = at; }
      if (t.loose) { // off the clock: slower, faster, or on the way back to it
        t.resync = t.speed === 1; if (t.resync && t.gain <= 0) t.loose = t.resync = false;
        else { t.pos = (t.pos + t.speed) % len; at = Math.floor(t.pos); part = t.pos - at; }
      }
      const goal = t.resync ? 0 : want; t.gain += t.gain < goal ? Math.min(this.FADE, goal - t.gain) : -Math.min(this.FADE, t.gain - goal);
      const lg = t.layerOn ? 1 : 0; if (t.layerGain !== lg) t.layerGain += t.layerGain < lg ? Math.min(this.FADE, lg - t.layerGain) : -Math.min(this.FADE, t.layerGain - lg);
      if (out && t.gain > 0) {
        const g = t.gain, next = at + 1 < len ? at + 1 : 0, read = (b, c, x) => b[x] + (t.merge && x >= t.merged ? t.merge[c][x] : 0) + (t.layer ? t.layer[c][x] * t.layerGain : 0);
        let l = read(bL, 0, at), r = read(bR, 1, at); if (part) { l += (read(bL, 0, next) - l) * part; r += (read(bR, 1, next) - r) * part; }
        out[0][k] = l * g; out[1][k] = r * g;
      }
      const dub = t.state === 'dub', tail = t.tail > 0; if (!dub && !tail) continue;
      let w = 1; if (tail) { w = Math.min(1, t.tail * this.FADE); t.tail--; }
      if (inL) { const to = dub || t.tailTo === 'layer' ? t.layer : t.base, p = (((f - t.nudge - t.anchor) % len) + len) % len; to[0][p] += inL[k] * w; to[1][p] += inR[k] * w; }
    }
  }

}

/* Takes what is heard, as 16-bit stereo, from one frame on. */
class MixTap {
  constructor(post) { this.post = post; this.tap = null; }
  command(c) { if (c.do === 'tap') this.tap = {from: c.from, left: c.frames || Infinity, buf: new Int16Array(16384), n: 0}; else if (this.tap) this.flush(true); }
  process(frame, mix, n) {
    const p = this.tap; if (!p) return; const L = mix && mix[0], R = mix && (mix[1] || mix[0]);
    for (let k = 0; k < n; k++) {
      if (frame + k < p.from) continue;
      for (const c of [L, R]) p.buf[p.n++] = Math.max(-32768, Math.min(32767, Math.round((c ? c[k] : 0) * 32767)));
      if (--p.left <= 0) { this.flush(true); return; } if (p.n === p.buf.length) this.flush(false);
    }
  }
  flush(last) { const p = this.tap; this.post({wav: p.buf.slice(0, p.n), last}); p.n = 0; if (last) this.tap = null; }
}

/* How long the first track is. With a rhythm it is whole bars; without one it is
   exactly what was played, and the tempo follows from it. */
function firstLoop(seconds, bpm, steady) {
  const bar = 240 / bpm; if (steady) return {seconds: Math.max(1, Math.round(seconds / bar)) * bar, bpm};
  let best = null;
  for (const bars of [1, 2, 4, 8, 16, 32]) { const b = 240 * bars / seconds, off = Math.abs(Math.log(b / bpm)); if (b >= 50 && b <= 200 && (!best || off < best.off)) best = {bpm: b, off}; }
  return {seconds, bpm: best ? best.bpm : bpm};
}
if (typeof module !== 'undefined') module.exports = {LoopCore, MixTap, firstLoop};
