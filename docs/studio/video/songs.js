'use strict';
/* node songs.js OUTDIR: two example songs made of the app's own phrases, so
   the tutorial needs nobody else's music. */
const fs = require('fs'), path = require('path'), G = require('../../../desktop/ui/grooves.js');
const out = process.argv[2], SR = G.SR;
const SONGS = [
  // name, style, bpm, four-bar blocks: which parts play (0 鼓 1 低音 2 和弦 3 镲 4 打击 5 旋律 6 花样 7 起哄)
  ['示例歌 夜车', 'house', 124, [[2], [2, 3], [0, 2, 3], [0, 1, 2, 3], [0, 1, 2, 3, 5], [0, 1, 2, 3, 4, 5, 6], [2, 5], [0, 1, 2, 3, 4, 5, 6], [0, 1, 2, 3, 4], [0, 1, 2, 3, 5], [2, 3, 5], [0, 1, 2, 3, 4, 5, 6], [0, 1, 2, 3, 4, 5, 6], [0, 1, 2, 3, 5], [0, 1, 3, 4], [0, 1, 3], [0, 3]]],
  ['示例歌 海风', 'trap', 128, [[0, 3], [0, 1, 3], [0, 1, 2, 3], [0, 1, 2, 3, 5], [2, 5], [0, 1, 2, 3, 4, 5, 6], [0, 1, 2, 3, 4, 5], [0, 1, 3]]],
];
for (const [name, style, bpm, blocks] of SONGS) {
  const bar = 240 / bpm, n = Math.round(bar * 4 * SR), all = [0, 1].map(() => new Float32Array(n * blocks.length)), made = {};
  blocks.forEach((parts, b) => { for (const p of parts) { const x = made[p] = made[p] || G.render(style, p, bar); for (const c of [0, 1]) for (let i = 0; i < n; i++) all[c][b * n + i] += x[c][i]; } });
  let peak = 0; for (const c of all) for (const v of c) peak = Math.max(peak, Math.abs(v));
  const d = Buffer.alloc(44 + all[0].length * 4); d.write('RIFF', 0); d.writeUInt32LE(d.length - 8, 4); d.write('WAVEfmt ', 8); d.writeUInt32LE(16, 16); d.writeUInt16LE(1, 20); d.writeUInt16LE(2, 22); d.writeUInt32LE(SR, 24); d.writeUInt32LE(SR * 4, 28); d.writeUInt16LE(4, 32); d.writeUInt16LE(16, 34); d.write('data', 36); d.writeUInt32LE(d.length - 44, 40);
  for (let i = 0; i < all[0].length; i++) for (const c of [0, 1]) d.writeInt16LE(Math.tanh(all[c][i] / peak * 1.5) / Math.tanh(1.5) * 29000 | 0, 44 + i * 4 + c * 2);
  fs.writeFileSync(path.join(out, name + '.wav'), d); console.log(name, bpm, (all[0].length / SR).toFixed(1) + ' s');
}
