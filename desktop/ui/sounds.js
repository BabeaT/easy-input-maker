'use strict';
/* The built-in sound library of 娱乐模式. Every sound is computed here, so there
   are no samples to license. Pure functions: test_sounds.js runs them in Node. */
const SOUNDS = (() => {
  const SR = 48000, TAU = Math.PI * 2;
  const len = s => Math.round(s * SR);
  const noise = seed => { let a = seed | 0; return () => { a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 2147483648 - 1; }; };
  const make = (s, f) => { const o = new Float32Array(len(s)); for (let i = 0; i < o.length; i++) o[i] = f(i / SR, i); return o; };
  const hiss = (s, seed) => { const r = noise(seed); return make(s, () => r()); };
  const mix = (...parts) => { const o = new Float32Array(Math.max(...parts.map(([p, , at = 0]) => p.length + len(at)))); for (const [p, g, at = 0] of parts) { const d = len(at); for (let i = 0; i < p.length; i++) o[i + d] += p[i] * g; } return o; };
  const env = (x, tau, attack = .0005) => x.map((v, i) => v * Math.exp(-i / SR / tau) * Math.min(1, i / SR / attack));
  const drive = (x, k) => x.map(v => Math.tanh(v * k) / Math.tanh(k));
  // RBJ biquad
  const biquad = (x, type, f, q = .707) => {
    const w = TAU * Math.min(f, SR * .45) / SR, c = Math.cos(w), al = Math.sin(w) / (2 * q), a0 = 1 + al;
    const b = type === 'lp' ? [(1 - c) / 2, 1 - c, (1 - c) / 2] : type === 'hp' ? [(1 + c) / 2, -1 - c, (1 + c) / 2] : [al, 0, -al];
    const o = new Float32Array(x.length); let x1 = 0, x2 = 0, y1 = 0, y2 = 0;
    for (let i = 0; i < x.length; i++) { const y = (b[0] * x[i] + b[1] * x1 + b[2] * x2 + 2 * c * y1 - (1 - al) * y2) / a0; x2 = x1; x1 = x[i]; y2 = y1; o[i] = y1 = y; }
    return o;
  };
  const lp = (x, f, q) => biquad(x, 'lp', f, q), hp = (x, f, q) => biquad(x, 'hp', f, q), bp = (x, f, q) => biquad(x, 'bp', f, q);
  // The grit of a late-80s sampler: 26 kHz, 12 bit, no smoothing.
  const sampler = (x, rate = 26040, bits = 12) => { const q = 2 ** (bits - 1); let at = 0, held = 0; return x.map(v => { at += rate / SR; if (at >= 1) { at -= 1; held = Math.round(v * q) / q; } return held; }); };
  // A short room, so dry synthetic hits sit in a space.
  const room = (x, amount, size = 1, dark = 5000) => {
    const combs = [1116, 1277, 1422, 1617].map(d => [Math.round(d * size * .7), .72]), o = new Float32Array(x.length + len(.25 * size));
    for (const [d, fb] of combs) { const line = new Float32Array(d); let k = 0, low = 0; for (let i = 0; i < o.length; i++) { const y = line[k]; low += (y - low) * dark / 12000; line[k] = (x[i] || 0) + low * fb; k = (k + 1) % d; o[i] += y * .25; } }
    let y = o; for (const d of [225, 556]) { const line = new Float32Array(d); let k = 0; y = y.map(v => { const b = line[k], r = b - v * .5; line[k] = v + b * .5; k = (k + 1) % d; return r; }); }
    return mix([x, 1], [hp(y, 250), amount]);
  };
  const sweep = (s, from, to, tau, decay) => { let ph = 0; return make(s, t => { ph += TAU * (to + (from - to) * Math.exp(-t / tau)) / SR; return Math.sin(ph) * Math.exp(-t / decay); }); };
  const saw = (f, s, detune = 0) => { let ph = .37 * (1 + detune); const n = Math.min(40, Math.floor(9000 / f)); return make(s, () => { ph += TAU * f * (1 + detune) / SR; let y = 0; for (let k = 1; k <= n; k++) y += Math.sin(ph * k) / k; return y * .55; }); };
  const click = (s, f, seed) => env(hp(hiss(s, seed), f), s / 5, .0001);
  // Six square waves at fixed odd ratios: the classic analogue cymbal.
  const metal = (s, k = 1) => { const fs = [205.3, 304.4, 369.6, 522.7, 540, 800].map(f => f * k), ph = [0, .1, .3, .5, .7, .9]; return make(s, () => { let y = 0; for (let i = 0; i < 6; i++) { ph[i] = (ph[i] + fs[i] / SR) % 1; y += ph[i] < .5 ? 1 : -1; } return y / 6; }); };
  // Electric piano: a bell-like FM attack that melts into a sine.
  const epiano = (f, s, soft = 1) => make(s, t => { const e = Math.exp(-t / (s * .38)), tine = Math.exp(-t / .16) * .5 * soft; return (Math.sin(TAU * f * t + (1.1 * e * soft) * Math.sin(TAU * f * t)) * .8 + Math.sin(TAU * f * t * 14 % TAU) * tine * .12 + Math.sin(TAU * f * 2 * t) * .12 * e) * e * Math.min(1, t / .003) * (1 + .12 * Math.sin(TAU * 5.2 * t)); });
  const chord = (fs, s, f) => mix(...fs.map((x, i) => [f(x, s), 1 / fs.length, i * .006]));
  const midi = n => 440 * 2 ** ((n - 69) / 12);
  const finish = (x, level = .9) => {
    x = hp(x, 22); let peak = 0; for (const v of x) peak = Math.max(peak, Math.abs(v));
    let end = x.length; while (end > 480 && Math.abs(x[end - 1]) < peak * .001) end--;
    const o = x.slice(0, end), fade = Math.min(480, o.length >> 2);
    for (let i = 0; i < o.length; i++) o[i] *= level / (peak || 1) * Math.min(1, (o.length - 1 - i) / fade);
    return o;
  };
  const clapNoise = (s, seed, f) => { const n = bp(hiss(s, seed), f, 1.1); return n.map((v, i) => { const t = i / SR; let e = 0; for (const d of [0, .011, .023]) if (t >= d) e = Math.max(e, Math.exp(-(t - d) / .0045)); return v * (e + (t > .032 ? Math.exp(-(t - .032) / .075) * .8 : 0)); }); };

  const L = {};
  const add = (cat, id, name, level, f) => { L[id] = {id, cat, name, make: () => finish(f(), level)}; };

  add('KICK', 'kick_dusty', '街头底鼓', .95, () => sampler(drive(mix([sweep(.4, 210, 56, .018, .13), 1], [env(lp(hiss(.03, 1), 2600), .006), .55], [env(lp(hiss(.2, 2), 420), .05), .3]), 1.9)));
  add('KICK', 'kick_808', '808 底鼓', .95, () => drive(mix([sweep(.95, 165, 49, .022, .34), 1], [click(.012, 1800, 3), .16]), 1.5));
  add('KICK', 'kick_909', '909 底鼓', .95, () => drive(mix([sweep(.5, 260, 52, .024, .17), 1], [click(.01, 2500, 4), .35], [sweep(.03, 900, 120, .006, .01), .4]), 2.1));
  add('KICK', 'kick_soft', '软底鼓', .85, () => lp(sampler(mix([sweep(.35, 130, 54, .02, .11), 1], [env(lp(hiss(.06, 5), 700), .014), .5]), 22000, 11), 3200));
  add('KICK', 'kick_hard', '重底鼓', .95, () => drive(mix([sweep(.42, 380, 50, .015, .15), 1], [click(.02, 3500, 6), .3]), 4.5));

  add('SNARE', 'snare_dusty', '街头军鼓', .9, () => sampler(drive(room(mix([sweep(.22, 270, 182, .012, .05), .85], [sweep(.16, 480, 330, .01, .03), .35], [env(bp(hiss(.28, 11), 3300, .5), .062), 1.15], [click(.01, 4500, 12), .3]), .4, .8), 1.7)));
  add('SNARE', 'snare_808', '808 军鼓', .85, () => mix([sweep(.25, 210, 178, .01, .06), .7], [sweep(.2, 360, 331, .01, .04), .4], [env(hp(hiss(.3, 13), 1600), .075), .5]));
  add('SNARE', 'snare_909', '909 军鼓', .88, () => drive(mix([sweep(.2, 330, 190, .01, .05), .8], [sweep(.2, 480, 285, .01, .045), .5], [env(lp(hp(hiss(.32, 14), 900), 9000), .085), .75]), 1.4));
  add('SNARE', 'snare_trap', '脆军鼓', .88, () => drive(mix([sweep(.14, 520, 235, .009, .035), .8], [env(hp(hiss(.24, 15), 2600), .055), .95], [click(.006, 6000, 16), .6]), 1.8));
  add('SNARE', 'rim', '鼓边', .8, () => env(mix([bp(hiss(.08, 17), 1750, 5), 3], [make(.08, t => Math.sin(TAU * 455 * t) + .8 * Math.sin(TAU * 1667 * t)), .5]), .012, .0002));
  add('SNARE', 'snare_lofi', '旧磁带军鼓', .8, () => lp(sampler(room(mix([sweep(.2, 230, 170, .012, .045), .8], [env(bp(hiss(.2, 18), 2100, .6), .05), 1]), .5, .7, 3000), 18000, 10), 5200));

  add('CLAP', 'clap', '拍手', .85, () => room(clapNoise(.32, 21, 1150), .35, .7));
  add('CLAP', 'clap_wide', '大拍手', .85, () => drive(room(mix([clapNoise(.4, 22, 1050), 1], [clapNoise(.4, 23, 1500), .7, .004], [clapNoise(.4, 24, 850), .7, .009]), .7, 1.3), 1.5));
  add('CLAP', 'snap', '响指', .75, () => room(mix([env(bp(hiss(.09, 25), 2350, 3), .011), 2.4], [env(bp(hiss(.04, 26), 1500, 4), .006), 1.4]), .45, .8));

  add('HAT', 'hat', '闭镲', .55, () => env(mix([hp(metal(.12), 7200), 1], [hp(hiss(.12, 31), 8500), .22]), .021, .0002));
  add('HAT', 'hat_open', '开镲', .55, () => env(mix([hp(metal(.6), 6800), 1], [hp(hiss(.6, 32), 8000), .25]), .16, .0004));
  add('HAT', 'hat_dusty', '沙闭镲', .55, () => sampler(env(mix([bp(metal(.1, 1.12), 6200, .8), 1], [bp(hiss(.1, 33), 7200, .7), .8]), .024), 24000, 10));
  add('HAT', 'hat_dusty_open', '沙开镲', .55, () => sampler(env(mix([bp(metal(.5, 1.12), 6000, .8), 1], [bp(hiss(.5, 34), 7000, .7), .8]), .13), 24000, 10));
  add('HAT', 'hat_tick', '细镲', .5, () => env(hp(metal(.05, 1.4), 9500), .009, .0001));
  add('HAT', 'shaker', '沙锤', .5, () => bp(hiss(.13, 35), 6800, .9).map((v, i) => { const t = i / SR; return v * (t < .035 ? t / .035 : Math.exp(-(t - .035) / .022)); }));
  add('HAT', 'ride', '叮叮镲', .5, () => mix([env(hp(metal(1.1, 1.9), 5200), .32), .8], [env(make(1.1, t => Math.sin(TAU * 3120 * t) + .6 * Math.sin(TAU * 4710 * t)), .2), .16]));
  add('HAT', 'crash', '大镲', .6, () => mix([env(hp(hiss(1.9, 36), 4200), .5), .8], [env(hp(metal(1.9, 1.6), 5000), .42), .9]));

  add('PERC', 'cowbell', '牛铃', .65, () => bp(make(.4, t => { const e = .55 * Math.exp(-t / .012) + .45 * Math.exp(-t / .1); return ((t * 540 % 1 < .5 ? 1 : -1) + (t * 800 % 1 < .5 ? 1 : -1)) * e; }), 1100, .9));
  add('PERC', 'conga_hi', '高康加', .8, () => mix([sweep(.35, 420, 345, .012, .075), 1], [env(bp(hiss(.03, 41), 2200, 1.2), .005), .5]));
  add('PERC', 'conga_lo', '低康加', .85, () => mix([sweep(.45, 270, 208, .016, .11), 1], [env(bp(hiss(.03, 42), 1500, 1.2), .006), .45]));
  add('PERC', 'tom', '嗵鼓', .88, () => drive(mix([sweep(.6, 210, 98, .035, .17), 1], [env(lp(hiss(.05, 43), 1800), .01), .3]), 1.4));
  add('PERC', 'wood', '木鱼', .7, () => env(make(.12, t => Math.sin(TAU * 1180 * t) + .5 * Math.sin(TAU * 1930 * t)), .017, .0003));
  add('PERC', 'zap', '激光', .6, () => sweep(.28, 4200, 90, .035, .085));

  add('BASS', 'bass_808', '808 长低音', .9, () => drive(mix([sweep(1.7, 130, midi(33), .02, .75), 1], [click(.01, 1500, 51), .1]), 2.2));
  add('BASS', 'bass_sub', '圆低音', .85, () => make(.7, t => (Math.sin(TAU * midi(33) * t) + .25 * Math.sin(TAU * midi(45) * t)) * Math.exp(-t / .3) * Math.min(1, t / .006)));
  add('BASS', 'bass_funk', '放克贝斯', .85, () => { const x = saw(midi(33), .55); let y = 0, z = 0; return x.map((v, i) => { const t = i / SR, c = 1 - Math.exp(-TAU * (180 + 2200 * Math.exp(-t / .07)) / SR); y += (v - y) * c; z += (y - z) * c; return z * Math.exp(-t / .2) * Math.min(1, t / .002); }); });

  const m9 = r => [r, r + 7, r + 10, r + 14, r + 15], maj9 = r => [r, r + 7, r + 11, r + 14, r + 16];
  const ep = notes => lp(sampler(chord(notes.map(midi), 1.9, (f, s) => epiano(f, s, .8)), 30000, 12), 4200);
  add('KEYS', 'keys_am9', '电钢 Am9', .7, () => ep(m9(45)));
  add('KEYS', 'keys_dm9', '电钢 Dm9', .7, () => ep(m9(50)));
  add('KEYS', 'keys_fmaj9', '电钢 Fmaj9', .7, () => ep(maj9(41)));
  add('KEYS', 'keys_note', '电钢单音', .7, () => epiano(midi(69), 1.5));
  add('KEYS', 'bell', '铃', .6, () => make(1.8, t => Math.sin(TAU * 880 * t + 2.6 * Math.exp(-t / .5) * Math.sin(TAU * 880 * 3.5 * t)) * Math.exp(-t / .5) * Math.min(1, t / .001)));
  add('KEYS', 'stab', '老唱片和弦', .75, () => sampler(env(lp(room(chord([57, 60, 64, 67, 71].map(midi), .42, (f, s) => mix([saw(f, s, -.003), .5], [saw(f, s, .004), .5])), .35, 1.1), 2400, 1.1), .16, .002), 24000, 11));
  add('KEYS', 'pluck', '拨弦', .7, () => { const f = midi(57), n = Math.round(SR / f), r = noise(61), line = Array.from({length: n}, r); let k = 0; return make(1.2, () => { const y = line[k], z = line[(k + 1) % n]; line[k] = (y + z) * .498; k = (k + 1) % n; return y; }); });

  const horn = s => { const fs = [midi(70), midi(70) * 1.006, midi(73) * .997, midi(77)], xs = fs.map((f, i) => saw(f, s, i * .001)); return drive(mix(...xs.map(x => [x, .45])).map((v, i) => { const t = i / SR; return v * Math.min(1, t / .008) * Math.min(1, (s - t) / .03); }), 2.4); };
  add('FUN', 'airhorn', '气笛', .7, () => bp(mix([horn(.11), 1], [horn(.11), 1, .15], [horn(.11), 1, .3], [horn(.75), 1, .45]), 1500, .5));
  add('FUN', 'scratch', '搓碟', .75, () => { const r = noise(71), src = bp(make(.5, t => Math.sign(Math.sin(TAU * 190 * t)) * .6 + r() * .5), 1300, .6); let at = 6000; return make(.36, t => { const v = t < .1 ? 2.4 * Math.sin(Math.PI * t / .1) : t < .2 ? -2.1 * Math.sin(Math.PI * (t - .1) / .1) : 1.7 * Math.sin(Math.PI * (t - .2) / .16); at += v; const i = Math.max(0, Math.min(src.length - 2, at)), k = Math.floor(i); return (src[k] * (1 - i + k) + src[k + 1] * (i - k)) * Math.min(1, Math.abs(v)); }); });
  add('FUN', 'rewind', '倒带', .65, () => { let ph = 0; const r = noise(72); return bp(make(.9, t => { ph += TAU * (160 + 2600 * (t / .9) ** 2) / SR; return (Math.sin(ph) * .5 + Math.sign(Math.sin(ph * .51)) * .35 + r() * .35) * Math.min(1, t / .02) * (.65 + .35 * Math.sin(TAU * (9 + 22 * t) * t)); }), 1900, .5); });
  add('FUN', 'siren', '警笛', .55, () => { let ph = 0; return lp(make(1.6, t => { ph += TAU * (760 + 330 * Math.sin(TAU * 1.6 * t)) / SR; return Math.tanh(Math.sin(ph) * 2) * Math.min(1, t / .02); }), 2600); });
  add('FUN', 'hey', '嘿！', .8, () => { const r = noise(73), f0 = t => 175 + 55 * Math.exp(-t / .05); let ph = 0; const src = make(.32, t => { ph += TAU * f0(t) / SR; let y = 0; for (let k = 1; k < 26; k++) y += Math.sin(ph * k) / k ** .8; return (y * .4 + r() * (t < .035 ? 1.4 : .12)) * Math.min(1, t / .015) * Math.exp(-Math.max(0, t - .12) / .06); }); return room(mix([bp(src, 560, 5), 1.1], [bp(src, 1850, 8), 1], [bp(src, 2550, 9), .6]), .5, 1.1); });
  add('FUN', 'crowd', '欢呼', .6, () => { const n = mix([bp(hiss(2, 74), 900, .7), 1], [bp(hiss(2, 75), 2300, 1.2), .7]), w = noise(76); let slow = 0; return n.map((v, i) => { const t = i / SR; slow += (w() - slow) * .0009; return v * (1 + slow * 18) * Math.min(1, t / .25) * Math.min(1, (2 - t) / .9); }); });
  add('FUN', 'vinyl', '唱片底噪', .35, () => { const r = noise(77), bed = lp(hp(hiss(2, 78), 300), 3800), pops = new Float32Array(len(2)); for (let i = 0; i < 46; i++) { const at = Math.floor((r() + 1) / 2 * (pops.length - 200)), g = .25 + Math.abs(r()); for (let k = 0; k < 60; k++) pops[at + k] += g * r() * Math.exp(-k / 9); } return mix([bed, .05], [bp(pops, 2600, .6), 1]); });

  /* Kits. Bottom row, left to right: kick, snare, closed hat, open hat.
     choke: pads with the same number cut each other off.
     beat: 16 steps a bar; x normal, o quiet. */
  const p = (snd, o = {}) => ({snd, mode: 'shot', choke: 0, tune: 0, vol: 100, ...o});
  const KITS = [
    {id: 'street', name: 'STREET', cn: '街头', about: '90 年代纽约味道，沙哑、有灰', bpm: 92,
      pads: [p('stab', {choke: 2}), p('bass_808', {vol: 85, choke: 3}), p('scratch'), p('clap'), p('kick_dusty'), p('snare_dusty'), p('hat_dusty', {choke: 1}), p('hat_dusty_open', {choke: 1})],
      beat: {4: 'x......x..x.....x.....x...x.....', 5: '....x.......x.......x.......x..o', 6: 'x.x.x.x.x.x.x...x.x.x.x.x.x.x.x.', 7: '..............x.................', 0: 'x...............x.........x.....'}},
    {id: 'trap', name: 'TRAP', cn: '陷阱', about: '808 长低音，脆军鼓', bpm: 140,
      pads: [p('bell', {vol: 60}), p('bass_808', {choke: 3}), p('hey'), p('clap_wide'), p('kick_808'), p('snare_trap'), p('hat', {choke: 1}), p('hat_open', {choke: 1})],
      beat: {1: 'x.........x.....x.....x.........', 4: 'x.........x.....x.....x.........', 5: '........x...............x.......', 3: '........x...............x.......', 6: 'x.x.x.x.x.x.xxxxx.x.x.x.x.xxx.x.', 7: '......................x.........'}},
    {id: 'night', name: 'LO-FI', cn: '深夜', about: '软、暖、不抢话，适合垫在口播下面', bpm: 78,
      pads: [p('keys_am9', {choke: 2}), p('keys_dm9', {choke: 2}), p('keys_fmaj9', {choke: 2}), p('vinyl', {mode: 'loop'}), p('kick_soft'), p('snare_lofi'), p('hat_dusty', {vol: 70, choke: 1}), p('shaker', {vol: 80})],
      beat: {4: 'x.....x...x.....x......x..x.....', 5: '....x.......x.......x.......x...', 6: 'x.o.x.o.x.o.x.o.x.o.x.o.x.o.x.oo', 0: 'x...............................', 2: '................x...............', 1: '........................x.......'}},
    {id: 'house', name: 'HOUSE', cn: '舞池', about: '909 四四拍，站起来那种', bpm: 124,
      pads: [p('stab', {tune: 3, choke: 2}), p('bass_funk', {choke: 3}), p('ride'), p('clap'), p('kick_909'), p('snare_909'), p('hat', {choke: 1}), p('hat_open', {choke: 1})],
      beat: {4: 'x...x...x...x...x...x...x...x...', 3: '....x.......x.......x.......x...', 7: '..x...x...x...x...x...x...x...x.', 6: 'x..xx..xx..xx..xx..xx..xx..xx.xx', 1: '..x...x....x..x...x...x....x.x..', 0: '...x......x........x......x.....'}},
    {id: 'keys', name: 'KEYS', cn: '弹旋律', about: '八个键是一条五声音阶，怎么按都不难听', bpm: 86,
      pads: [12, 15, 17, 19, 0, 3, 5, 7].map(tune => p('keys_note', {tune: tune - 12})),
      beat: {4: 'x.......x.......x.......x.......', 6: '...x.......x.......x............', 7: '......x.......x.......x.......x.', 0: '..............x.............x...', 1: '....................x...........'}},
    {id: 'party', name: 'PARTY', cn: '起哄', about: '气笛、欢呼、搓碟，直播和聚会用', bpm: 100,
      pads: [p('airhorn', {choke: 2}), p('siren', {mode: 'hold'}), p('crowd'), p('hey'), p('kick_hard'), p('clap_wide'), p('scratch'), p('rewind')],
      beat: {4: 'x...x...x...x...x...x...x...x...', 5: '....x.......x.......x.......x...', 6: '..x.......x.......x.......x.x...', 3: 'x...............x.......x.......'}},
  ];
  const CATS = {KICK: '底鼓', SNARE: '军鼓', CLAP: '拍手', HAT: '镲', PERC: '打击', BASS: '低音', KEYS: '键盘乐', FUN: '好玩的'};
  return {SR, LIB: L, KITS, CATS, tools: {make, mix, env, drive, lp, hp, bp, sweep, saw, epiano, chord, midi, room, sampler, TAU}};
})();
if (typeof module !== 'undefined') module.exports = SOUNDS;
