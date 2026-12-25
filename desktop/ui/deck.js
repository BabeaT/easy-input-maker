'use strict';
/* 打碟: a song under the hand. DeckCore runs inside the audio thread and owns the
   song's samples; songTempo finds its beat. No browser API here: test_deck.js
   drives both directly. Positions are in samples of the song. */
class DeckCore {
  constructor(rate, post) { this.rate = rate; this.post = post || (() => {}); this.now = 0; this.pcm = null; this.reset(); }
  reset() { Object.assign(this, {pos: 0, step: 1, on: false, at: 0, gain: 0, spin: 1, spinTo: 1, spinBy: 0, loop: null, ghost: null, hand: null, ended: false, glide: null, said: 0}); }
  report() { this.said = this.now; this.post({frame: this.now, pos: this.hand ? this.hand.slip : this.pos, needle: this.pos, step: this.step, on: this.on, at: this.at, spin: this.spin, loop: this.loop, hand: !!this.hand, ended: this.ended, size: this.size || 0}); }

  command(c) {
    if (c.do === 'load') { this.reset(); this.pcm = c.pcm; this.size = c.pcm[0].length; this.base = c.rate / this.rate; this.step = this.base * (c.tempo || 1); }
    if (c.do === 'unload') { this.reset(); this.pcm = null; this.size = 0; }
    if (!this.pcm) return;
    if (c.do === 'play') { if (c.pos !== undefined) this.jump(c.pos); if (this.pos >= this.size - 1) this.jump(0); this.at = c.at || this.now; this.on = true; this.ended = false; this.spin = c.spin ? 0 : 1; this.spinTo = 1; this.spinBy = c.spin ? 1 / (c.spin * this.rate) : 0; this.hand = null; }
    else if (c.do === 'stop') { this.on = false; this.hand = null; }
    else if (c.do === 'seek') { this.jump(c.pos); if (this.loop && (c.pos < this.loop.from || c.pos >= this.loop.to)) this.loop = null; this.ended = false; }
    else if (c.do === 'shift') { this.jump(this.pos + c.by); } // stay in time, from another place
    else if (c.do === 'tempo') { if (c.over) this.glide = {to: this.base * c.to, by: (this.base * c.to - this.step) / (c.over * this.rate)}; else { this.step = this.base * c.to; this.glide = null; } }
    else if (c.do === 'loop') { this.loop = c.to ? {from: c.from, to: c.to} : null; if (this.loop && this.pos >= c.to) this.jump(c.from + (this.pos - c.from) % (c.to - c.from)); }
    else if (c.do === 'brake') { this.spinTo = 0; this.spinBy = 1 / (c.over * this.rate); }
    else if (c.do === 'hold') { if (c.on && this.on && !this.hand) this.hand = {slip: this.pos, to: this.pos, v: this.step * this.spin, baby: 0}; else if (!c.on && this.hand && !this.hand.baby) this.letGo(); }
    else if (c.do === 'push') { if (this.hand) this.hand.to = Math.max(0, Math.min(this.size - 2, this.hand.to + c.by)); }
    else if (c.do === 'grab') { const a = Math.max(0, Math.round(c.from)), b = Math.min(this.size, Math.round(c.to)); this.post({grab: this.pcm.map(p => p.slice(a, b))}); return; }
    else if (c.do === 'baby') { if (this.on) { if (!this.hand) this.hand = {slip: this.pos, to: this.pos, v: 0, baby: 0}; this.hand.baby = this.hand.all = Math.round(c.over * this.rate); this.hand.turns = c.turns; } }
    this.report();
  }
  letGo() { const s = this.hand.slip; this.hand = null; this.jump(s); }
  // A cut without a click: the old place fades out while the new one fades in.
  jump(pos) { this.ghost = {pos: this.pos, step: this.on ? this.step * this.spin : 0, left: Math.round(this.rate * .006)}; this.fade = this.ghost.left; this.pos = Math.max(0, Math.min(this.size - 1, pos)); }

  read(d, p) {
    const i = Math.floor(p), t = p - i, n = this.size; if (i < 0 || i >= n) return 0;
    const a = d[i ? i - 1 : 0], b = d[i], c = i + 1 < n ? d[i + 1] : 0, e = i + 2 < n ? d[i + 2] : 0;
    return (b + t * .5 * (c - a + t * (2 * a - 5 * b + 4 * c - e + t * (3 * (b - c) + e - a)))) / 32768;
  }
  process(frame, out, n) {
    this.now = frame; if (!this.pcm) return; const [L, R] = this.pcm, FADE = 1 / (this.rate * .005); let changed = false;
    for (let k = 0; k < n; k++) {
      const run = this.on && frame + k >= this.at; this.gain += this.gain < (run ? 1 : 0) ? Math.min(FADE, 1 - this.gain) : run ? 0 : -Math.min(FADE, this.gain); if (!run && this.gain <= 0 && !this.quiet) changed = true; this.quiet = !run && this.gain <= 0; // the place where it came to rest
      if (this.glide) { this.step += this.glide.by; if ((this.glide.to - this.step) * this.glide.by <= 0) { this.step = this.glide.to; this.glide = null; changed = true; } }
      if (this.gain <= 0) { if (!run) continue; }
      let v = this.step * this.spin;
      if (run && this.spin !== this.spinTo) { this.spin += this.spin < this.spinTo ? Math.min(this.spinBy, this.spinTo - this.spin) : -Math.min(this.spinBy, this.spin - this.spinTo); if (this.spin <= 0 && this.spinTo === 0) { this.on = false; this.spin = this.spinTo = 1; v = 0; changed = true; } }
      const h = this.hand;
      if (h) {
        h.slip += this.step; if (this.loop && h.slip >= this.loop.to) h.slip -= this.loop.to - this.loop.from;
        if (h.baby) { const t = 1 - h.baby / h.all; v = this.base * 2.1 * Math.sin(2 * Math.PI * h.turns * t) * Math.min(1, h.baby / 300); if (--h.baby <= 0) { this.letGo(); changed = true; } }
        else { const want = Math.max(-5, Math.min(5, (h.to - this.pos) / (this.base * this.rate * .028))) * this.base; h.v += (want - h.v) / (this.rate * .005); v = h.v; }
      }
      const slow = h ? Math.min(1, Math.abs(v / this.base) * 4) : 1; // a still record makes no sound
      let l = this.read(L, this.pos) * slow, r = this.read(R, this.pos) * slow; const g = this.ghost;
      if (g) { const w = g.left / this.fade; l = l * (1 - w) + this.read(L, g.pos) * w; r = r * (1 - w) + this.read(R, g.pos) * w; g.pos += g.step; if (--g.left <= 0) this.ghost = null; }
      out[0][k] = l * this.gain; out[1][k] = r * this.gain; this.pos += v;
      if (!this.hand && this.loop && this.pos >= this.loop.to && v > 0) this.jumpLoop();
      if (this.pos >= this.size - 1 && !this.hand && run) { this.on = false; this.gain = 0; this.pos = this.size - 1; this.ended = true; changed = true; }
      if (this.pos < 0) this.pos = 0;
    }
    this.now = frame + n; if (changed || this.on && this.now - this.said > this.rate * .04) this.report();
  }
  jumpLoop() { const p = this.pos; this.jump(p - (this.loop.to - this.loop.from)); this.ghost.pos = p; }
}

/* ---------- where the beat is ----------
   One tempo for the whole song, as DJ software has it. Returns beats per minute,
   the first downbeat in seconds, how sure it is (0-1), and four places worth
   jumping to. hint: {bpm} from someone tapping along. */
function fourier(W) {
  const half = W / 2, cos = new Float32Array(half), sin = new Float32Array(half), rev = new Uint16Array(W); for (let i = 0; i < half; i++) { cos[i] = Math.cos(2 * Math.PI * i / W); sin[i] = -Math.sin(2 * Math.PI * i / W); }
  for (let i = 0; i < W; i++) { let r = 0; for (let b = 1, j = i; b < W; b <<= 1, j >>= 1) r = r << 1 | j & 1; rev[i] = r; }
  return (re, im) => {
    for (let i = 0; i < W; i++) { const j = rev[i]; if (j > i) { let t = re[i]; re[i] = re[j]; re[j] = t; t = im[i]; im[i] = im[j]; im[j] = t; } }
    for (let s = 1; s < W; s <<= 1) { const q = half / s; for (let k = 0; k < W; k += s << 1) for (let j = 0; j < s; j++) { const c = cos[j * q], d = sin[j * q], a = k + j, b = a + s, x = re[b] * c - im[b] * d, y = re[b] * d + im[b] * c; re[b] = re[a] - x; im[b] = im[a] - y; re[a] += x; im[a] += y; } }
  };
}
// Which of the twelve notes sound, from one place to another.
function notes(mono, rate, fft, from, to) {
  const W = 2048, c = new Float32Array(12), re = new Float32Array(W), im = new Float32Array(W);
  for (let at = Math.max(0, Math.floor(from)); at + W / 2 < to && at + W < mono.length; at += W / 2) {
    for (let i = 0; i < W; i++) { re[i] = mono[at + i] * (.5 - .5 * Math.cos(2 * Math.PI * i / W)); im[i] = 0; } fft(re, im);
    for (let b = Math.ceil(105 / rate * W); b < 1300 / rate * W; b++) c[Math.round(12 * Math.log2(b * rate / W / 440) + 120) % 12] += Math.sqrt(Math.hypot(re[b], im[b]));
  }
  let mean = 0; for (const v of c) mean += v / 12; let n = 0; for (let i = 0; i < 12; i++) { c[i] -= mean; n += c[i] * c[i]; } n = Math.sqrt(n) || 1; return c.map(v => v / n);
}
function songTempo(mono, rate, hint) {
  const W = 256, HOP = 64, N = Math.floor((mono.length - W) / HOP); if (N < 400) return {bpm: 120, first: 0, sure: 0, cues: [0, 0, 0, 0]};
  const fps = rate / HOP, half = W / 2, bins = half, fft = fourier(W), last = new Float32Array(bins), all = new Float32Array(N), low = new Float32Array(N), mid = new Float32Array(N), power = new Float32Array(N), re = new Float32Array(W), im = new Float32Array(W), win = new Float32Array(W);
  for (let i = 0; i < W; i++) win[i] = .5 - .5 * Math.cos(2 * Math.PI * i / W);
  const lowTo = Math.max(2, Math.round(150 / rate * W)), midFrom = Math.round(1200 / rate * W);
  for (let f = 0; f < N; f++) {
    for (let i = 0; i < W; i++) { re[i] = mono[f * HOP + i] * win[i]; im[i] = 0; } fft(re, im);
    let A = 0, B = 0, C = 0, P = 0;
    for (let b = 1; b < bins; b++) { const e = re[b] * re[b] + im[b] * im[b], m = Math.log1p(30 * Math.sqrt(e)), up = Math.max(0, m - last[b]); last[b] = m; P += e; A += up; if (b <= lowTo) B += up; else if (b >= midFrom) C += up; }
    all[f] = A; low[f] = B; mid[f] = C; power[f] = P;
  }
  const sharpen = x => { const o = new Float32Array(N), R = Math.round(fps * .35); let sum = 0; for (let i = 0; i < Math.min(R, N); i++) sum += x[i]; for (let i = 0; i < N; i++) { if (i + R < N) sum += x[i + R]; if (i - R > 0) sum -= x[i - R - 1]; o[i] = Math.max(0, x[i] - sum / (Math.min(N, i + R) - Math.max(0, i - R) + 1) * 1.1); } let peak = 0; for (const v of o) peak += v * v; peak = Math.sqrt(peak / N) || 1; return o.map(v => Math.min(6, v / peak)); };
  const nov = sharpen(all), kick = sharpen(low), snap = sharpen(mid), x = nov.map((v, i) => v + kick[i] * .7);
  // Which speed repeats best: how much the sound resembles itself one to four beats later.
  const S = Math.max(1, Math.floor(fps / 86)), M = Math.floor(N / S), y = new Float32Array(M); for (let i = 0; i < M; i++) for (let k = 0; k < S; k++) y[i] += x[i * S + k]; const yps = fps / S; let mean = 0; for (const v of y) mean += v; mean /= M; for (let i = 0; i < M; i++) y[i] -= mean;
  const lags = Math.min(M - 1, Math.ceil(yps * 4.6)), ac = new Float32Array(lags + 2); for (let l = 1; l <= lags; l++) { let s = 0; for (let i = 0; i + l < M; i++) s += y[i] * y[i + l]; ac[l] = s / (M - l); } let zero = 0; for (const v of y) zero += v * v; zero /= M;
  const at = l => { const i = Math.floor(l), t = l - i; return i + 1 <= lags ? ac[i] * (1 - t) + ac[i + 1] * t : 0; }, near = (l, w) => { let m = -1; for (let d = -w; d <= w; d += .5) m = Math.max(m, at(l + d)); return m; };
  const from = hint ? hint.bpm * .955 : 62, to = hint ? hint.bpm * 1.045 : 188, list = [];
  for (let b = from; b <= to; b *= 1.004) { const l = yps * 60 / b, s = (near(l, .5) + near(2 * l, 1) * .8 + near(4 * l, 1.5) * .9 + near(l / 2, .5) * .25) / 2.95 / zero; list.push([s * (hint ? 1 : Math.exp(-.5 * (Math.log2(b / 118) / .75) ** 2)), b]); }
  list.sort((a, b) => b[0] - a[0]); const rough = [], tops = []; for (const [s, b] of list) if (!tops.some(t => Math.abs(Math.log(t / b)) < .02)) { tops.push(b); rough.push([s, b]); if (tops.length === 4) break; }
  // The exact speed: every beat of the song must fall into step. The rough one can be a hundredth off, so look a little further than that.
  const wave = (f, d) => { let a = 0, b = 0, c = 1, s = 0; const w = 2 * Math.PI * f / fps, cw = Math.cos(w), sw = Math.sin(w); for (let i = 0; i < N; i++) { a += d[i] * c; b += d[i] * s; const t = c * cw - s * sw; s = s * cw + c * sw; c = t; } return Math.hypot(a, b) / N; };
  const fine = b0 => { const T = N / fps, score = b => wave(b / 60, x) + wave(b / 30, x) * .8 + wave(b / 15, x) * .5; let best = [0, b0]; const d = 60 / T / 5; for (let b = b0 * .984; b <= b0 * 1.016; b += d) { const s = score(b); if (s > best[0]) best = [s, b]; } for (let w = d / 2; w > .0008; w /= 2) for (const b of [best[1] - w, best[1] + w]) { const s = score(b); if (s > best[0]) best = [s, b]; } return best; };
  const top = rough[0]; let bpm = fine(top[1])[1]; const whole = Math.round(bpm * 2) / 2; if (Math.abs(bpm - whole) < Math.max(.012, 4 / (N / fps))) bpm = whole;
  // Where the beats fall, then which of the four is the first.
  const beat = fps * 60 / bpm, pulse = (d, p) => { let s = 0, c = 0; for (let t = p; t < N - 2; t += beat, c++) { const i = Math.floor(t), r = t - i; s += d[i] * (1 - r) + d[i + 1] * r; } return s / (c || 1); };
  const grid = (d, p) => pulse(d, p) + .5 * (pulse(d, p + 1) + (p >= 1 ? pulse(d, p - 1) : pulse(d, p + beat - 1))); let best = [-1, 0]; for (let p = 0; p < beat; p += .5) { const s = grid(nov, p) + grid(kick, p) * .6 + grid(snap, p) * .5; if (s > best[0]) best = [s, p]; }
  const phase = best[1], beats = Math.floor((N - 2 - phase) / beat), four = [0, 0, 0, 0], sums = [0, 0, 0, 0].map(() => [0, 0, 0]), count = [0, 0, 0, 0]; const chord = [], big = fourier(2048);
  for (let k = 0; k < beats; k++) { // the sound of each beat, to hear the harmony change
    if (k < 256) chord.push(notes(mono, rate, big, (phase + k * beat) * HOP, (phase + (k + 1) * beat) * HOP));
    const i = Math.round(phase + k * beat), peak = d => Math.max(d[i - 1] || 0, d[i] || 0, d[i + 1] || 0); sums[k & 3][0] += peak(kick); sums[k & 3][1] += peak(snap); count[k & 3]++;
  }
  for (let k = 2; k + 1 < chord.length; k++) { let d = 0; for (let j = 0; j < 12; j++) d += Math.abs(chord[k][j] + chord[k + 1][j] - chord[k - 1][j] - chord[k - 2][j]); sums[k & 3][2] += d; }
  const norm = c => { const v = sums.map((s, i) => s[c] / (count[i] || 1)), m = (v[0] + v[1] + v[2] + v[3]) / 4 || 1; return v.map(a => a / m - 1); }, K = norm(0), H = norm(1), G = norm(2);
  for (let j = 0; j < 4; j++) four[j] = K[j] * 1 + K[(j + 2) % 4] * .5 - (H[j] + H[(j + 2) % 4]) * .35 + G[j] * 1.6; const one = four.indexOf(Math.max(...four));
  let first = (phase + one * beat + W / 2 / HOP - .6) / fps; const bar = 240 / bpm; while (first - bar > -.02) first -= bar; if (first < 0) first = Math.max(0, first + (first < -.02 ? bar : .02));
  /* Four places: the start, the first lift, the loudest stretch, the way out. */
  const bars = Math.floor((mono.length / rate - first) / bar), loud = []; for (let b = 0; b < bars; b++) { let s = 0, a = Math.max(0, Math.floor((first + b * bar) * fps)), e = Math.min(N, Math.floor((first + (b + 1) * bar) * fps)); for (let i = a; i < e; i++) s += power[i]; loud.push(Math.log10(s / (e - a || 1) + 1e-6)); }
  const avg = (a, b) => { let s = 0, n = 0; for (let i = Math.max(0, a); i < Math.min(bars, b); i++) { s += loud[i]; n++; } return n ? s / n : -6; };
  const jumps = []; for (let b = 4; b < bars - 8; b += 4) jumps.push([avg(b, b + 8) - avg(b - 4, b), b, avg(b, b + 8)]);
  const lift = jumps.slice().sort((a, b) => b[0] - a[0]).slice(0, 5), high = lift.slice().sort((a, b) => b[2] + b[0] * .5 - a[2] - a[0] * .5)[0], early = lift.filter(j => !high || j[1] < high[1]).sort((a, b) => a[1] - b[1])[0];
  const end = jumps.filter(j => j[1] > bars * .6).sort((a, b) => a[0] - b[0])[0], place = b => +(first + b * bar).toFixed(4), mainAt = high ? high[1] : Math.floor(bars / 8) * 4;
  const cues = [place(0), place(early ? early[1] : Math.floor(mainAt / 8) * 4), place(mainAt), place(end ? end[1] : Math.max(0, Math.floor((bars - 8) / 4) * 4))].sort((a, b) => a - b);
  const second = rough.find(r => Math.abs(Math.log2(r[1] / top[1]) - Math.round(Math.log2(r[1] / top[1]))) > .05), power0 = grid(x, phase) / (grid(x, (phase + beat / 2) % beat) + .2);
  return {bpm: +bpm.toFixed(4), first: +first.toFixed(4), sure: +Math.max(0, Math.min(1, top[0] * 1.5 * Math.min(1, power0 / 1.5) * (second && second[0] > top[0] * .93 ? .6 : 1))).toFixed(2), cues};
}
/* Loudest point and low end of every hundredth of a second, for drawing. */
function songShape(l, r, rate) {
  const step = rate / 100, n = Math.floor(l.length / step), top = new Uint8Array(n), low = new Uint8Array(n), a = 1 - Math.exp(-2 * Math.PI * 140 / rate); let y = 0;
  for (let i = 0; i < n; i++) { let p = 0, q = 0; for (let k = Math.floor(i * step), e = Math.floor((i + 1) * step); k < e; k += 2) { const v = (l[k] + r[k]) / 2; y += (v - y) * a * 2; p = Math.max(p, Math.abs(v)); q = Math.max(q, Math.abs(y)); } top[i] = Math.min(255, p * 255); low[i] = Math.min(255, q * 255); }
  return {top, low};
}
if (typeof module !== 'undefined') module.exports = {DeckCore, songTempo, songShape};
