'use strict';
/* What 简单玩法 plays and 跟我打 teaches. Written for this program and computed
   here, so there is nothing to license. Pure functions: test_grooves.js.

   Six styles of eight phrases, four bars long, all in A minor / C major, so any
   of them go together. The keys mean the same in every style. */
const GROOVES = (() => {
  const S = typeof SOUNDS === 'undefined' ? require('./sounds.js') : SOUNDS, T = S.tools, SR = S.SR, midi = T.midi, TAU = T.TAU;
  const PARTS = ['鼓', '低音', '和弦', '镲', '打击', '旋律', '花样', '起哄'];
  const fadeOut = (x, s) => { const n = Math.min(x.length, Math.round(.012 * SR)); return x.map((v, i) => v * Math.min(1, (x.length - i) / n)); };

  /* Pitched voices: (midi note or notes, seconds) -> samples. */
  const VOICES = {
    sub: (n, s) => T.make(s, t => (Math.sin(TAU * midi(n) * t) + .28 * Math.sin(TAU * midi(n + 12) * t) + .08 * Math.sin(TAU * midi(n + 24) * t)) * Math.min(1, t / .006) * Math.exp(-t / 1.1)),
    boom: (n, s) => { let ph = 0; return T.drive(T.make(s, t => { ph += TAU * (midi(n) + 90 * Math.exp(-t / .02)) / SR; return Math.sin(ph) * Math.exp(-t / .8); }), 2.1); },
    funk: (n, s) => { const x = T.saw(midi(n), s); let y = 0, z = 0; return x.map((v, i) => { const t = i / SR, c = 1 - Math.exp(-TAU * (190 + 1900 * Math.exp(-t / .08)) / SR); y += (v - y) * c; z += (y - z) * c; return z * 1.3 * Math.exp(-t / .3) * Math.min(1, t / .002); }); },
    ep: (n, s) => T.lp(T.chord([].concat(n).map(midi), s, (f, d) => T.epiano(f, Math.max(1.6, d), .8)), 4200).slice(0, Math.round(s * SR)),
    stab: (n, s) => T.sampler(T.env(T.lp(T.chord([].concat(n).map(midi), Math.min(s, .5), (f, d) => T.mix([T.saw(f, d, -.003), .5], [T.saw(f, d, .004), .5])), 2300, 1.1), .17, .002), 24000, 11),
    warm: (n, s) => T.lp(T.chord([].concat(n).map(midi), s, (f, d) => T.mix([T.saw(f, d, -.004), .5], [T.saw(f, d, .005), .5])), 950, .8).map((v, i) => { const t = i / SR; return v * Math.min(1, t / .12) * Math.min(1, (s - t) / .15); }),
    bell: (n, s) => T.make(Math.max(s, .9), t => Math.sin(TAU * midi(n) * t + 2.2 * Math.exp(-t / .35) * Math.sin(TAU * midi(n) * 3.5 * t)) * Math.exp(-t / .42) * Math.min(1, t / .001)),
    note: (n, s) => T.epiano(midi(n), Math.max(1.1, s)),
    lead: (n, s) => T.lp(T.mix([T.saw(midi(n), s, -.004), .5], [T.saw(midi(n), s, .004), .5]), 2600, 1.2).map((v, i) => { const t = i / SR; return v * Math.min(1, t / .008) * (.35 + .65 * Math.exp(-t / .16)); }),
  };
  // Rhythm rows: 16 steps a bar, x normal, o quiet; one, two or four bars. d: [step, note, steps long].
  const r = (snd, v, p, o = {}) => ({snd, v, p, ...o}), n = (voice, v, d, o = {}) => ({voice, v, d, ...o});
  const held = (chords, len = 15) => chords.map((c, i) => [i * 16, c, len]);
  const every = (chords, steps, len) => chords.flatMap((c, i) => steps.map(s => [i * 16 + s, c, len]));
  const Am9 = [57, 64, 67, 71, 72], Am7 = [57, 60, 64, 67], Dm9 = [50, 57, 60, 64, 65], Em7 = [52, 59, 62, 67], F9 = [53, 57, 60, 64, 67], F = [53, 57, 60, 65], C = [55, 60, 64, 67], C9 = [48, 55, 59, 62, 64], G = [55, 59, 62, 67], G9 = [55, 59, 62, 65, 69], E7 = [52, 56, 59, 62];

  const STYLES = {
    street: {swing: .16, parts: [
      [r('kick_dusty', 1, 'x......x..x.....x.....x...x.....'), r('snare_dusty', .85, '....x.......x.......x.......x..o')],
      [n('sub', .75, [[0, 33, 5], [7, 33, 2], [10, 36, 4], [16, 33, 5], [22, 33, 2], [26, 31, 4], [32, 38, 5], [39, 38, 2], [42, 41, 4], [48, 40, 5], [54, 40, 2], [58, 43, 3], [61, 40, 3]])],
      [n('stab', .8, [[0, Am9, 6], [10, Am9, 3], [16, Am9, 6], [32, Dm9, 6], [42, Dm9, 3], [48, Em7, 6], [58, Em7, 4]])],
      [r('hat_dusty', .55, 'x.x.x.x.x.x.x...x.x.x.x.x.x.x.xo'), r('hat_dusty_open', .45, '..............x.................')],
      [r('rim', .5, '...x..x....x....'), r('conga_hi', .45, '......x.......x.......x...x.....'), r('conga_lo', .45, '.......x.......x........x......x')],
      [n('note', .5, [[2, 76, 3], [6, 74, 2], [8, 72, 6], [18, 69, 3], [22, 72, 2], [24, 74, 6], [34, 77, 3], [38, 76, 2], [40, 74, 6], [50, 74, 3], [54, 71, 2], [56, 67, 7]])],
      [r('scratch', .55, '............x.................x.............x...........x...x...')],
      [r('hey', .6, '....x...........................'), r('clap', .5, '....x.......x...')]]},
    trap: {swing: 0, parts: [
      [r('kick_808', .9, 'x.........x.....x.....x.........'), r('snare_trap', .8, '........x...............x.......')],
      [n('boom', .8, [[0, 33, 9], [10, 33, 5], [16, 33, 5], [22, 36, 9], [32, 29, 9], [42, 29, 5], [48, 28, 5], [54, 31, 9]])],
      [n('warm', .6, held([Am7, Am7, F, E7]))],
      [r('hat', .5, 'x.x.x.x.x.x.xxxxx.x.x.x.x.xxx.x.'), r('hat_open', .4, '......................x.........')],
      [r('clap_wide', .5, '........x...............x.......'), r('wood', .4, '...x......x...x....x......x.....')],
      [n('bell', .45, [[0, 81, 4], [4, 76, 4], [8, 72, 4], [12, 76, 4], [16, 81, 4], [20, 76, 4], [24, 79, 4], [28, 76, 4], [32, 77, 4], [36, 72, 4], [40, 69, 4], [44, 72, 4], [48, 76, 4], [52, 71, 4], [56, 68, 4], [60, 71, 4]])],
      [r('zap', .35, '..............x.................'), r('rewind', .35, '................................................x...............')],
      [r('hey', .6, 'x.......x.......')]]},
    night: {swing: .16, parts: [
      [r('kick_soft', 1, 'x.....x...x.....x......x..x.....'), r('snare_lofi', .8, '....x.......x.......x.......x...')],
      [n('sub', .65, [[0, 38, 7], [10, 38, 4], [16, 43, 7], [26, 43, 4], [32, 36, 7], [42, 36, 4], [48, 33, 7], [58, 33, 5]])],
      [n('ep', .85, held([Dm9, G9, C9, Am9]))],
      [r('hat_dusty', .4, 'x.o.x.o.x.o.x.o.x.o.x.o.x.o.x.oo')],
      [r('shaker', .4, 'x.x.x.x.x.x.x.x.'), r('rim', .35, '..........x.......x.............')],
      [n('note', .42, [[4, 77, 3], [7, 76, 1], [8, 72, 7], [22, 74, 3], [26, 71, 5], [36, 76, 3], [39, 74, 1], [40, 71, 7], [54, 72, 3], [58, 69, 5]])],
      [r('vinyl', .9, 'x...............', {hold: 1})],
      [r('snap', .55, '....x.......x...')]]},
    house: {swing: 0, parts: [
      [r('kick_909', 1, 'x...x...x...x...'), r('snare_909', .35, '....x.......x...')],
      [n('funk', .75, every([33, 29, 36, 31], [2, 6, 10, 14], 2).concat([[15, 33, 1], [31, 29, 1], [47, 36, 1], [63, 31, 1]]))],
      [n('stab', .8, every([Am7, F, C, G], [0, 3, 6, 11], 2))],
      [r('hat_open', .45, '..x...x...x...x.'), r('hat', .4, 'x..xx..xx..xx..x')],
      [r('clap', .6, '....x.......x...'), r('cowbell', .25, '...x......x.....')],
      [n('lead', .4, [[0, 76, 2], [3, 76, 2], [6, 74, 2], [8, 72, 4], [14, 69, 2], [16, 72, 2], [19, 72, 2], [22, 74, 2], [24, 77, 4], [32, 79, 2], [35, 79, 2], [38, 76, 2], [40, 72, 4], [46, 74, 2], [48, 74, 2], [51, 74, 2], [54, 71, 2], [56, 67, 6]])],
      [r('crash', .4, 'x...............................................................'), r('ride', .3, '..x...x...x...x.')],
      [r('crowd', .4, '................................................x...............'), r('hey', .5, '............x...................')]]},
    keys: {swing: 0, parts: [
      [r('kick_soft', 1, 'x.......x.x.....'), r('rim', .55, '....x.......x...')],
      [n('sub', .65, [[0, 36, 7], [8, 36, 7], [16, 31, 7], [24, 31, 7], [32, 33, 7], [40, 33, 7], [48, 29, 7], [56, 29, 7]])],
      [n('ep', .8, every([C, G, Am7, F], [0, 8], 7))],
      [r('shaker', .45, 'x.o.x.o.x.o.x.o.')],
      [r('conga_hi', .4, '...x......x...x.'), r('wood', .35, '......x.......x.')],
      [n('note', .5, [[0, 76, 4], [4, 79, 4], [8, 76, 2], [10, 74, 2], [12, 72, 4], [16, 74, 6], [24, 71, 4], [28, 74, 4], [32, 72, 4], [36, 76, 4], [40, 81, 6], [48, 79, 4], [52, 77, 4], [56, 76, 2], [58, 74, 6]])],
      [n('bell', .3, [[6, 84, 2], [14, 88, 2], [22, 83, 2], [30, 86, 2], [38, 84, 2], [46, 88, 2], [54, 81, 2], [62, 84, 2]])],
      [r('snap', .5, '....x.......x...')]]},
    party: {swing: 0, parts: [
      [r('kick_hard', .95, 'x...x...x...x...'), r('snare_trap', .7, '...x..x....x..x.')],
      [n('boom', .7, every([33, 31, 29, 31], [0, 3, 6, 10], 3))],
      [n('stab', .8, every([Am7, G, F, G], [3, 6, 11, 14], 2))],
      [r('hat', .45, '..x...x...x...x.'), r('shaker', .35, 'x.x.x.x.x.x.x.x.')],
      [r('clap_wide', .5, '....x.......x...'), r('tom', .5, '............................x.x.')],
      [n('lead', .45, [[0, 81, 2], [3, 81, 2], [6, 79, 2], [10, 76, 4], [16, 79, 2], [19, 79, 2], [22, 76, 2], [26, 74, 4], [32, 77, 2], [35, 77, 2], [38, 76, 2], [42, 72, 4], [48, 74, 2], [51, 74, 2], [54, 76, 2], [58, 79, 5]])],
      [r('scratch', .5, '........x...........x.......x...'), r('zap', .3, '..............................x.')],
      [r('airhorn', .45, 'x...............................................................'), r('hey', .55, '................x.......x.......')]]},
  };

  const cache = new Map();
  function sound(id) { if (!cache.has(id)) cache.set(id, S.LIB[id].make()); return cache.get(id); }
  /* One phrase as stereo samples at S.SR, exactly four bars of `bar` seconds;
     what rings past the end comes round to the beginning. */
  function render(style, part, bar) {
    const st = STYLES[style], len = Math.round(bar * 4 * SR), out = [new Float32Array(len), new Float32Array(len)], step = bar / 16, pan = [0, 0, -.12, .22, -.3, .18, .3, -.1][part];
    const gl = Math.cos((pan + 1) * Math.PI / 4) * Math.SQRT2, gr = Math.sin((pan + 1) * Math.PI / 4) * Math.SQRT2;
    const put = (x, at, g) => { const from = Math.round((at + (at % 2 ? st.swing : 0)) * step * SR); for (let i = 0; i < x.length; i++) { const k = (from + i) % len; out[0][k] += x[i] * g * gl; out[1][k] += x[i] * g * gr; } };
    for (const row of st.parts[part]) {
      if (row.p) { let x = sound(row.snd); if (row.hold) x = tile(x, bar); for (let k = 0; k < 64; k++) { const c = row.p[k % row.p.length]; if (c !== '.') put(x, k, row.v * (c === 'o' ? .45 : 1)); } }
      else { const made = new Map(); for (const [at, note, steps] of row.d) { const key = note + '|' + steps; if (!made.has(key)) made.set(key, fadeOut(VOICES[row.voice](note, steps * step))); put(made.get(key), at, row.v); } }
    }
    let sum = 0, peak = 0; for (const d of out) for (const v of d) { sum += v * v; peak = Math.max(peak, Math.abs(v)); }
    const g = Math.min(4, 10 ** (LEVEL[part] / 20) / loudness(out), .27 / Math.sqrt(sum / len / 2), .95 / peak); for (const d of out) for (let i = 0; i < len; i++) d[i] *= g;
    return out;
  }
  /* Every phrase is set to the same place in the mix, measured roughly as the ear
     does: less low end, more presence, and only while something sounds. */
  const LEVEL = [-17, -20, -24, -29, -26, -24, -27, -25];
  function loudness([l, r]) {
    let x = new Float32Array(l.length >> 2); for (let i = 0; i < x.length; i++) x[i] = (l[i * 4] + r[i * 4]) / 2; // a quarter of the rate is enough here
    const low = T.hp(x, 480), high = T.hp(x, 6000), n = Math.round(SR / 4 * .1), blocks = []; let top = 0;
    for (let i = 0; i + n <= x.length; i += n) { let e = 0; for (let k = i; k < i + n; k++) { const v = low[k] + high[k] * .6 + x[k] * .12; e += v * v; } blocks.push(e / n); top = Math.max(top, e / n); }
    const loud = blocks.filter(e => e > top * .03); return Math.sqrt(loud.reduce((a, b) => a + b, 0) / loud.length) || 1;
  }
  // A bed longer than its sample: overlap copies, so that no seam is heard.
  function tile(x, s) { const len = Math.round(s * SR), o = new Float32Array(len), f = 2400, hop = x.length - f; for (let at = 0; at < len; at += hop) for (let i = 0; i < x.length && at + i < len; i++) o[at + i] += x[i] * Math.min(1, i / f, (x.length - i) / f); return o; }

  /* Lessons: one key after another, never two at once. s: one
     character an eighth note, 0-7 the key, '.' a rest. */
  const LESSONS = [
    {id: 'two', name: '动、打', kit: 'street', about: '只有两个键：5 是「动」，6 是「打」', s: '4.5.4.5.', bpm: [60, 75, 90], say: ['动', '打']},
    {id: 'four', name: '动次打次', kit: 'street', about: '中间加上 7，镲的「次」', s: '46564656', bpm: [60, 75, 92], say: ['动', '次', '打', '次']},
    {id: 'clap', name: '加拍手和开镲', kit: 'street', about: '最后一下换成 4 拍手、8 开镲', s: '4656463746564637', bpm: [60, 75, 92]},
    {id: 'street', name: '街头', kit: 'street', about: '底鼓抢半拍，头会自己点起来', s: '4656445646564457', bpm: [65, 80, 92]},
    {id: 'house', name: '舞池', kit: 'house', about: '底鼓和拍手换着来，中间全是开镲', s: '47374737', bpm: [80, 100, 124]},
    {id: 'trap', name: '陷阱', kit: 'trap', about: '鼓点少，军鼓落在中间，镲走满', s: '4664566646645667', bpm: [90, 115, 140]},
    {id: 'night', name: '深夜', kit: 'night', about: '慢，放松，沙锤垫着', s: '4756475647564757', bpm: [60, 70, 78]},
    {id: 'keys', name: '弹一段旋律', kit: 'keys', about: '五声音阶，一串上去再下来', s: '4567012332107654', bpm: [60, 72, 86]},
    {id: 'party', name: '起哄', kit: 'party', about: '底鼓、拍手，再来一声「嘿」', s: '4.5.4.534.5.4.53', bpm: [70, 85, 100]},
  ];
  /* A lesson as a loop: one bar for eight steps, two for sixteen. */
  function renderLesson(l, bar) {
    const steps = lessonSteps(l), kit = S.KITS.find(k => k.id === l.kit), one = bar / 8, len = Math.round(one * steps.length * SR), out = new Float32Array(len);
    steps.forEach((k, s) => { if (k < 0) return; const p = kit.pads[k], x = sound(p.snd), rate = 2 ** (p.tune / 12), g = (p.vol / 100) ** 1.6 * .9, from = Math.round(s * one * SR), n = Math.min(len, Math.floor((x.length - 1) / rate)); for (let i = 0; i < n; i++) { const at = i * rate, a = Math.floor(at), t = at - a; out[(from + i) % len] += (x[a] * (1 - t) + x[a + 1] * t) * g; } });
    return [out, out.slice()];
  }
  const lessonSteps = l => [...l.s].map(c => c === '.' ? -1 : +c);
  return {PARTS, STYLES, LESSONS, lessonSteps, renderLesson, render, loudness, LEVEL, sound, SR};
})();
if (typeof module !== 'undefined') module.exports = GROOVES;
