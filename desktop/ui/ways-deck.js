'use strict';
/* 打碟: the user's own songs under eight keys. The samples live in the audio
   thread (DeckCore); here is what the keys mean, the list and the picture. */
{
  const CUES = ['开头', '起来', '高潮', '结尾'], BARS = [.5, 1, 2, 4], CUTS = [.2, .4, .6, .9], FUN = [['airhorn', '气笛'], ['hey', '嘿！'], ['crowd', '欢呼'], ['siren', '警笛'], ['rewind', '倒带']];
  const D = {songs: null, d: [null, null], lead: 0, cue: 2, bars: 1, cut: 1, speed: 1, taps: [], draw: 0, busy: '', x: 0, mix: null, auto: false};
  const W = WAYS.deck, now = () => B.engine.ctx.currentTime, rate = () => B.engine.ctx.sampleRate, it = () => D.d[D.lead], send = (c, d = D.lead) => B.engine.deck(d, c);
  const NEXT = () => 1 - D.lead, coming = () => D.d[NEXT()];
  const on = d => !!(d && d.st && d.st.on), beat = d => 60 / d.song.bpm;
  /* Seconds into the song at this moment, on from the last word of the audio thread. */
  function where(d) {
    if (!d || !d.st) return 0; const s = d.st; let p = s.pos; if (s.on) p += Math.max(0, now() * rate() - Math.max(s.frame, s.at)) * s.step * s.spin; if (s.loop && s.on && p >= s.loop.to) p = s.loop.from + (p - s.loop.from) % (s.loop.to - s.loop.from); return Math.max(0, Math.min(s.size, p)) / d.rate;
  }
  const phase = (t, d, span) => (((t - d.song.first) / span) % 1 + 1) % 1; // 0-1 inside a beat or bar

  /* ---------- the list ---------- */
  async function list() { if (D.songs) return; D.songs = []; try { D.songs = await api('songs'); } catch (e) { toast(e.message, true); } draw(); }
  function arrived(p) {
    D.songs = p.songs; if (p.bad) toast(p.added.length ? `加了 ${p.added.length} 首，${p.bad} 个不是能放的歌` : '这些放不了。要 MP3、WAV、FLAC 或 OGG', !p.added.length); else toast(`加了 ${p.added.length} 首`);
    if (B.on && B.layer === 'deck') { draw(); if (!it() && p.added.length) load(p.added[0], 0); }
  }
  async function bytes(id) { const parts = []; let size = 0; for (let k = 0; ; k++) { const r = await api('songRead', id, k), t = atob(r.data), b = new Uint8Array(t.length); for (let i = 0; i < t.length; i++) b[i] = t.charCodeAt(i); parts.push(b); size += b.length; if (r.last) break; } const all = new Uint8Array(size); let at = 0; for (const b of parts) { all.set(b, at); at += b.length; } return all.buffer; }
  /* The beat is looked for beside the page, so nothing stutters meanwhile. */
  function study(mono, r, hint) {
    return new Promise((ok, no) => {
      const url = URL.createObjectURL(new Blob([fourier, notes, songTempo].map(f => f.toString() + '\n').concat('onmessage = e => postMessage(songTempo(e.data.mono, e.data.rate, e.data.hint));'), {type: 'text/javascript'})), w = new Worker(url);
      const done = f => v => { w.terminate(); URL.revokeObjectURL(url); f(v); }; w.onmessage = e => done(ok)(e.data); w.onerror = done(no); w.postMessage({mono, rate: r, hint});
    });
  }
  async function load(id, slot = D.lead, then) {
    const song = D.songs.find(s => s.id === id); if (!song || D.busy) return; if (on(D.d[slot])) send({do: 'stop'}, slot); D.busy = `正在读《${song.name}》…`; draw();
    try {
      const raw = await bytes(id); let audio; try { audio = await B.engine.ctx.decodeAudioData(raw); } catch (e) { throw new Error('这个文件解不开。换成 MP3 或 WAV 试试'); }
      if (audio.duration > 900) throw new Error('太长了，最多放 15 分钟一首'); if (audio.duration < 5) throw new Error('太短了，不到 5 秒');
      const l = audio.getChannelData(0), r = audio.getChannelData(audio.numberOfChannels > 1 ? 1 : 0), n = l.length, deck = {song, rate: audio.sampleRate, size: n, seconds: n / audio.sampleRate, shape: songShape(l, r, audio.sampleRate), st: null, key: {}};
      const small = new Float32Array(n >> 2); for (let i = 0; i < small.length; i++) small[i] = (l[i * 4] + r[i * 4] + l[i * 4 + 1] + r[i * 4 + 1] + l[i * 4 + 2] + r[i * 4 + 2] + l[i * 4 + 3] + r[i * 4 + 3]) / 8; deck.small = small;
      const whole = x => { const o = new Int16Array(n); for (let i = 0; i < n; i++) { const v = x[i]; o[i] = v > 1 ? 32767 : v < -1 ? -32768 : v * 32767; } return o; }, pcm = [whole(l), whole(r)];
      if (!song.bpm || !song.cues) { D.busy = `《${song.name}》在找拍子…`; draw(); Object.assign(song, await study(small, audio.sampleRate / 4)); song.ms = deck.seconds * 1000; learn(song); }
      if (!B.on) { D.busy = ''; return; }
      D.d[slot] = deck; send({do: 'load', pcm, rate: audio.sampleRate}, slot); if (song.sure < .35) toast('这首的拍子不太确定，跟着歌点几下「跟着点」');
      B.engine.rack('deck').sliceAt = len => { const g = grid(true); if (!g) return now(); return g.start + Math.floor((now() - g.start) / len) * len; };
    } catch (e) { D.busy = ''; toast(e.message || '这首放不了', true); draw(); return; }
    D.busy = ''; draw(); if (then) then();
  }
  const learn = song => api('songLearn', song.id, {bpm: song.bpm, first: song.first, sure: song.sure, ms: song.ms, cues: song.cues}).catch(e => toast(e.message, true));

  /* ---------- playing ---------- */
  // Another tempo within reach of this song, counting it double or half where that is closer.
  function reach(d, bar) { const f = 240 / bar / d.song.bpm, fold = 2 ** Math.round(Math.log2(f)), t = f / fold; return Math.abs(Math.log2(t)) < .175 ? t : 0; }
  function play(d = it(), slot = D.lead, spin = 0, lead = null) {
    if (!d) return D.songs && D.songs.length ? load(D.songs[0].id, slot, () => play()) : pickFiles();
    const g = lead || grid(false, true), tempo = g ? reach(d, g.bar) : 0; d.tempo = tempo || D.speed; let at = 0;
    if (tempo) { const span = 4 * beat(d), wait = phase(where(d), d, span) * span / tempo; at = g.start + wait; const every = Math.max(g.bar, span / tempo); at += Math.max(0, Math.ceil((now() + .03 - at) / every)) * every; at = B.engine.frame(at); }
    else { if (g && !lead) toast('速度差太多，没法跟正在放的对上，先各放各的'); if (!g) { B.setup.bpm = Math.max(50, Math.min(200, d.song.bpm * d.tempo)); B.engine.setBpm(B.setup.bpm); } }
    send({do: 'tempo', to: d.tempo}, slot); send({do: 'play', at, spin}, slot); return !!tempo;
  }
  function toggle() { const d = it(); if (on(d)) { calm(); send({do: 'stop'}); } else play(); }

  /* ---------- from one song into the next ---------- */
  function cross(x) { D.x = Math.max(0, Math.min(1, x)); B.engine.cross(D.lead, D.x); if (D.x >= 1) arrive(); mixText(); }
  // The next song begins on a bar of this one, unheard; the knob or the clock then brings it up.
  function enter() {
    const n = coming(), d = it(); if (!n || !n.st || on(n)) return on(n); if (!on(d)) return false; B.engine.cross(D.lead, D.x); const c = n.song.cues[0]; send({do: 'loop', to: 0}, NEXT()); send({do: 'seek', pos: c * n.rate}, NEXT()); n.st.pos = c * n.rate;
    D.fits = play(n, NEXT(), 0, W.grid()); if (!D.fits) toast('两首速度差太多，拍子对不上，就直接滑过去'); return true;
  }
  function go() { // eight bars by itself, or what is left of this song
    const n = coming(), d = it(); if (!n) return toast('先点一首当下一首'); if (!on(d)) { D.x = 1; arrive(); play(); return; } if (D.mix) return; if (!enter()) return; const bar = W.grid().bar, left = d.st.loop ? 1e9 : (d.seconds - where(d)) / d.st.step * rate() / d.rate; D.mix = {from: Math.max(now(), D.fits ? now() + bar : now()), all: Math.max(1.5, Math.min(D.fits ? 8 * bar : 4, left - bar - .5)), x: D.x}; draw();
  }
  function arrive() {
    const old = D.lead; D.mix = null; send({do: 'unload'}, old); D.d[old] = null; D.lead = 1 - old; D.x = 0; B.engine.cross(D.lead, 0); B.engine.bass(old, false); B.cur = Math.min(B.cur, rack().length - 1); const d = it();
    if (on(d) && alone() && Math.abs(d.tempo - D.speed) > .0005) { const over = 8 * 4 * beat(d); send({do: 'tempo', to: D.speed, over}); d.tempo = D.speed; } // back to its own speed, too slowly to notice
    if (d) { B.setup.bpm = alone() ? Math.max(50, Math.min(200, d.song.bpm * d.tempo)) : B.setup.bpm; B.engine.setBpm(B.setup.bpm); } draw();
  }
  function calm() { D.mix = null; if (D.x || on(coming())) { if (coming()) send({do: 'stop'}, NEXT()); D.x = 0; B.engine.cross(D.lead, 0); mixText(); } }
  function follow() { // the list plays on by itself
    if (!B.on || !D.auto || D.busy || !on(it())) return; const d = it(), n = coming(); if (!n) { const fine = D.songs.filter(s => s.here !== false), k = fine.findIndex(s => s.id === d.song.id); if (fine.length > 1 && D.failed !== fine[(k + 1) % fine.length].id) { const id = fine[(k + 1) % fine.length].id; D.failed = id; load(id, NEXT()).then(() => { if (coming()) D.failed = ''; }); } return; }
    if (!d.st.loop && !D.mix && (d.seconds - where(d)) / d.st.step * rate() / d.rate < 10 * W.grid().bar) go();
  }
  setInterval(() => { if (!B.on || !B.engine) return; if (D.mix) { const m = D.mix, k = (now() - m.from) / m.all; if (k > 0) cross(m.x + (1 - m.x) * k); } }, 40); setInterval(follow, 700);
  function mixText() { const s = $('#dkX'); if (s && document.activeElement !== s) s.value = D.x * 100; const b = $('#dkGo'), text = D.mix ? '正在接…' : '接过去'; if (b && b.textContent !== text) b.textContent = text; const k = $('#fxSay'); if (k && B.cur === rack().length) k.textContent = `接歌 · ${Math.round(D.x * 100)}%`; }

  const alone = () => loopEmpty() && !WAYS.easy.busy() && !B.demo;
  function toCue(k) {
    const d = it(); if (!d) return play(); const c = d.song.cues[k]; if (!on(d)) { send({do: 'seek', pos: c * d.rate}); d.st.pos = c * d.rate; return play(); }
    const span = alone() ? beat(d) : 4 * beat(d); let off = phase(where(d), d, span) - phase(c, d, span); off -= Math.round(off); if (!alone() && off < -.07) off += 1; // stay on the beat of what plays
    send({do: 'loop', to: 0}); send({do: 'seek', pos: Math.max(0, c + off * span) * d.rate});
  }
  function loop(bars, keep) {
    const d = it(); if (!d) return; const s = d.st && d.st.loop; if (s && !keep) return send({do: 'loop', to: 0}); const b = beat(d), t = where(d), from = keep && s ? s.from / d.rate : d.song.first + Math.round((t - d.song.first) / b) * b;
    send({do: 'loop', from: Math.max(0, from) * d.rate, to: Math.min(d.seconds - .01, Math.max(0, from) + bars * 4 * b) * d.rate});
  }
  function fine(change, words) { const d = it(); if (!d) return; Object.assign(d.song, change); learn(d.song); if (on(d) && alone()) { B.setup.bpm = Math.max(50, Math.min(200, d.song.bpm * d.tempo)); B.engine.setBpm(B.setup.bpm); } if (words) toast(words); draw(); }
  function tap() {
    const d = it(); if (!on(d)) return toast('先放起来，再跟着点'); const t = performance.now(); if (D.taps.length && t - D.taps.at(-1) > 1600) D.taps = []; D.taps.push(t); const n = D.taps.length; if (n < 8) { const b = $('#dkTap'); if (b) b.textContent = `再点 ${8 - n} 下`; return; }
    if (n > 8) return; const bpm = 60000 * 7 / (D.taps[7] - D.taps[0]) / d.st.step * (d.rate / rate()); D.busy = '按你点的重新算…'; draw();
    study(d.small, d.rate / 4, {bpm}).then(r => { D.busy = ''; D.taps = []; fine({bpm: r.bpm, first: r.first, sure: 1, cues: d.song.cues}, `对好了，每分钟 ${r.bpm.toFixed(1)} 拍`); }, () => { D.busy = ''; draw(); });
  }
  /* A stretch of the song becomes a loop: the loop that runs, or the bars being heard. */
  function grab() {
    const d = it(); if (!d || !d.st) return; const bar = 4 * beat(d), s = d.st.loop, from = s ? s.from / d.rate : Math.max(0, d.song.first + Math.floor((where(d) - d.song.first) / bar) * bar), to = s ? s.to / d.rate : from + Math.max(1, D.bars) * bar; if (to > d.seconds) return toast('后面不够长了，往前一点再抓', true);
    D.took = pcm => {
      let parts = pcm.map(p => Float32Array.from(p, v => v / 32768 * .8)), bars = Math.round((to - from) / bar * 2) / 2; if (bars < 1) { bars = 1; parts = parts.map(p => { const o = new Float32Array(p.length * 2); o.set(p); o.set(p, p.length); return o; }); }
      const turn = Math.round(phase(from, d, bar) * bar * d.rate), n = parts[0].length; if (turn > d.rate * .01 && turn < bar * d.rate * .99) parts = parts.map(p => { const o = new Float32Array(n); for (let i = 0; i < n; i++) o[(i + turn) % n] = p[i]; return o; }); // keep its place in the bar
      const f = Math.round(d.rate * .003); for (const p of parts) for (let i = 0; i < f; i++) { p[(turn + i) % n] *= i / f; p[(turn + n - 1 - i) % n] *= i / f; }
      const i = toTrack(() => parts, bars, Math.max(50, Math.min(200, d.song.bpm * (d.tempo || 1))), false); if (i >= 0) toast(`抓进轨道 ${i + 1} 了。去五轨按键 ${i + 1} 播放`);
    };
    send({do: 'grab', from: from * d.rate, to: to * d.rate});
  }
  const fx = (id, v) => W.chain().set(id, v === null ? W.amount[id] || 0 : v);

  /* ---------- the eight keys ---------- */
  const KEYS = [
    {name: () => on(it()) ? '暂停' : '播放', say: () => it() ? '' : '先加歌', lit: () => on(it()), down: toggle},
    {name: () => '跳到' + CUES[D.cue], say: () => '按住转旋钮换', down: () => toCue(D.cue), turn: v => { D.cue = Math.max(0, Math.min(3, D.cue + v)); toast('键 2 跳到：' + CUES[D.cue]); draw(); }},
    {name: () => '循环', say: () => `${D.bars === .5 ? '半' : D.bars} 小节`, lit: () => !!(it() && it().st && it().st.loop), down: () => { const on = it().st.loop; D.was = !!on; if (!on) loop(D.bars); }, up: h => { if (D.was && !h.used) loop(0); }, turn: v => { D.bars = BARS[Math.max(0, Math.min(3, BARS.indexOf(D.bars) + v))]; if (it() && it().st.loop) loop(D.bars, true); draw(); }},
    {name: () => '切片', say: () => '按住 · ' + ['1/4', '1/8', '1/16', '1/32'][D.cut], down: () => fx('stutter', CUTS[D.cut]), up: () => fx('stutter', null), turn: v => { D.cut = Math.max(0, Math.min(3, D.cut + v)); fx('stutter', CUTS[D.cut]); }},
    {name: () => '回声', say: () => '按住', down: () => fx('echo', 1), up: () => fx('echo', null)},
    {name: () => '刹车', say: () => on(it()) ? '像按住唱片' : '再按转起来', down: () => { const d = it(); if (on(d)) send({do: 'brake', over: Math.min(1.8, 2 * beat(d))}); else play(d, D.lead, .5); }},
    {name: () => '搓碟', say: () => '按住转旋钮', down: () => send({do: 'hold', on: true}), up: (h, short) => { const d = it(); if (short && !h.used && on(d)) send({do: 'baby', over: beat(d) / d.tempo, turns: 2}); else send({do: 'hold', on: false}); }, turn: v => send({do: 'push', by: v * .085 * it().rate})},
    {name: () => '抽低音', say: () => '按住', down: () => B.engine.bass(D.lead, true), up: () => B.engine.bass(D.lead, false)},
  ];

  /* ---------- pictures ---------- */
  function picture() {
    D.draw = 0; const c = $('#deckView'), d = it(); if (!c || !B.on || B.layer !== 'deck') return; D.draw = requestAnimationFrame(() => { D.draw = setTimeout(picture, 25); });
    const r = devicePixelRatio, w = c.clientWidth * r | 0, h = c.clientHeight * r | 0; if (c.width !== w || c.height !== h) { c.width = w; c.height = h; } const g = c.getContext('2d'); g.clearRect(0, 0, w, h); g.fillStyle = '#121110'; g.fillRect(0, 0, w, h);
    if (!d || !d.st) { g.fillStyle = '#8F897E'; g.font = `${15 * r}px sans-serif`; g.fillText(D.busy || '把歌拖进窗口，或者点右边的「加歌」', 14 * r, h / 2 + 5 * r); return; }
    const n = coming(), t = where(d), top = d.shape.top, H = h * .68, x0 = w * .3; if (n && n.st) { wave(g, d, 0, H * .55, w, x0, r, 1); wave(g, n, H * .57, H * .43, w, x0, r, d.st.step * n.rate / (n.st.step * d.rate)); } else wave(g, d, 0, H, w, x0, r, 1);
    const y = H + 5 * r, hh = h - y, f = top.length / w; for (let x = 0; x < w; x += r) { let m = 0; for (let i = Math.floor(x * f), e = Math.floor((x + r) * f); i < e; i++) m = Math.max(m, top[i]); g.fillStyle = x / w < t / d.seconds ? '#57661B' : '#A9A296'; g.fillRect(x, y + hh * (1 - m / 255), r, hh * m / 255); }
    d.song.cues.forEach((q, i) => { const x = q / d.seconds * w; g.fillStyle = i === D.cue ? '#D8FF3E' : '#FFC83D'; g.fillRect(x, y, 2 * r, hh); g.font = `${11 * r}px sans-serif`; g.fillText(i + 1, Math.min(w - 9 * r, x + 4 * r), y + 11 * r); }); g.fillStyle = '#FF3B2F'; g.fillRect(t / d.seconds * w - r, y, 2 * r, hh);
  }
  // One song close up: about six seconds, the needle at a third. Beside another song both are drawn at the same speed, so their beats line up.
  function wave(g, d, y, H, w, x0, r, scale) {
    const t = where(d), top = d.shape.top, low = d.shape.low, mid = y + H / 2, px = w / 560 * scale;
    const s = d.st.loop; if (s) { g.fillStyle = 'rgba(216,255,62,.16)'; const a = x0 + (s.from / d.rate - t) * 100 * px, b = x0 + (s.to / d.rate - t) * 100 * px; g.fillRect(a, y, b - a, H); }
    for (let x = 0; x < w; x += 2 * r) { const i = Math.round(t * 100 + (x - x0) / px); if (i < 0 || i >= top.length) continue; const a = top[i] / 255 * H / 2 * .95, b = low[i] / 255 * H / 2 * .95; g.fillStyle = x < x0 ? '#6E7A33' : '#A9BE4A'; g.fillRect(x, mid - a, 1.6 * r, a * 2); g.fillStyle = x < x0 ? '#9A4A6C' : '#FF7EB6'; g.fillRect(x, mid - b, 1.6 * r, b * 2); }
    const b = beat(d), k0 = Math.ceil((t - x0 / px / 100 - d.song.first) / b); for (let k = k0; ; k++) { const x = x0 + (d.song.first + k * b - t) * 100 * px; if (x > w) break; if (k < 0) continue; g.fillStyle = k % 4 ? 'rgba(255,255,255,.16)' : 'rgba(255,255,255,.6)'; g.fillRect(x, y, k % 4 ? r : 2 * r, H); }
    g.fillStyle = '#FF3B2F'; g.fillRect(x0 - r, y, 2.5 * r, H);
  }
  const clockText = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
  function draw() { if (B.on && B.layer === 'deck' && !B.pick) { renderGrid(); if (B.tab === 'pads') renderBeatsRight(); } }
  function pickFiles() { attempt(() => api('songsPick')); }
  function right() {
    const d = it(), s = d && d.song, seg = (name, items, cur) => `<span class="mini">${items.map(([v, t]) => `<button class="${v === cur ? 'on' : ''}" data-${name}="${v}">${t}</button>`).join('')}</span>`;
    fill('#playR', `<div class="row"><button class="btn acid sm" id="dkAdd">＋ 加歌</button><span class="tip" style="margin:0">${D.busy || '也可以把歌直接拖进窗口。文件还在原来的地方，不会动它。'}</span></div>
      <div class="songs">${(D.songs || []).map(x => `<div class="song ${s && s.id === x.id ? 'on' : coming() && coming().song.id === x.id ? 'next' : ''} ${x.here === false ? 'gone' : ''}"><button data-song="${x.id}" title="${esc(x.name)}">${esc(x.name)}</button><em>${x.here === false ? '文件不见了' : x.bpm ? `${x.bpm.toFixed(0)} 拍 · ${clockText(x.ms / 1000)}` : ''}</em><button class="act" data-forget="${x.id}" title="从歌单里拿掉，不删文件">×</button></div>`).join('') || '<p class="empty">还没有歌。MP3、WAV、FLAC、OGG 都行。</p>'}</div>
      ${d ? `<div class="padname" style="margin:8px 0 2px;font-size:21px">${esc(s.name)}</div>
      <div class="padopts" style="grid-template-columns:64px 1fr"><label>位置</label><span>${seg('cue', CUES.map((c, i) => [i, c]), D.cue)} <button class="act" id="dkMark">改到现在这里</button></span>
        <label>循环</label><span>${seg('bars', [[.5, '半小节'], [1, '1'], [2, '2'], [4, '4 小节']], D.bars)} <button class="act" id="dkGrab">抓进五轨</button></span>
        <label>下一首</label><span>${coming() ? `<em class="nextname">${esc(coming().song.name)}</em> <button class="btn sm acid" id="dkGo">接过去</button> <input type="range" id="dkX" min="0" max="100" value="${D.x * 100}" aria-label="从这首滑到下一首">` : `<em>${on(d) ? '在歌单里点一首' : '放起来以后，在歌单里点'}</em>`} <button class="act ${D.auto ? 'on' : ''}" id="dkAuto">${D.auto ? '✓ ' : ''}自动接歌</button></span>
        <label>变速</label><span><input type="range" id="dkSpeed" min="-12" max="12" step=".5" value="${((d.tempo || D.speed) - 1) * 100}"> <em id="dkSpeedV"></em></span>
        <label>拍子</label><span><em>${s.bpm.toFixed(1)} 拍/分${s.sure < .35 ? ' · 不太确定' : ''}</em> <button class="act" id="dkTap">跟着点</button><button class="act" id="dkOne">这里是第一拍</button><button class="act" id="dkHalf">÷2</button><button class="act" id="dkTwice">×2</button></span>
        <label>旋钮</label><span><span class="row" id="fxChips">${rack().map((f, i) => `<button class="fxc" data-i="${i}">${FX[f.id].tag}</button>`).join('')}${coming() ? `<button class="fxc ${B.cur === rack().length ? 'on' : ''}" data-i="${rack().length}">接歌</button>` : ''}</span><em id="fxSay" style="font:13px var(--ui);min-height:0"></em></span>
        <label>气氛</label><span class="row" style="gap:6px">${FUN.map(([id, n]) => `<button class="btn sm" data-fun="${id}">${n}</button>`).join('')}</span></div>` : ''}`);
    const tempo = () => { const el = $('#dkSpeedV'); if (!el || !d) return; const text = alone() ? `${d.tempo === 1 || !d.tempo ? '原速' : (d.tempo > 1 ? '快 ' : '慢 ') + Math.abs((d.tempo - 1) * 100).toFixed(1) + '%'}` : '跟着别的声音走'; if (el.textContent !== text) el.textContent = text; }; D.say = tempo; tempo();
    $('#playR').onclick = e => {
      const q = e.target.closest('button') || e.target, v = q.dataset, id = q.id;
      if (v.song) { if (on(d)) { if (D.mix || D.x) return toast('先等这一首接完'); load(v.song, NEXT()); } else load(v.song, D.lead, () => play()); } else if (v.forget) forget(v.forget); else if (v.cue) { D.cue = +v.cue; draw(); if (on(d)) toCue(D.cue); else if (d) { send({do: 'seek', pos: s.cues[D.cue] * d.rate}); } } else if (v.bars) { D.bars = +v.bars; if (d && d.st.loop) loop(D.bars, true); draw(); }
      else if (v.i) { B.cur = +v.i; paintKnob(); } else if (id === 'dkGo') go(); else if (id === 'dkAuto') { D.auto = !D.auto; draw(); toast(D.auto ? '一首快完就自动接下一首' : '不自动接了'); } else if (v.fun) B.engine.hit('fun', {snd: v.fun, mode: 'shot', choke: 9, tune: 0, vol: 70}, 0, 1, true);
      else if (id === 'dkAdd') pickFiles(); else if (id === 'dkMark') { const b = beat(d), t = where(d), c = s.cues.slice(); c[D.cue] = Math.max(0, s.first + Math.round((t - s.first) / b) * b); fine({cues: c}, `「${CUES[D.cue]}」改到 ${clockText(c[D.cue])}`); }
      else if (id === 'dkTap') tap(); else if (id === 'dkGrab') grab(); else if (id === 'dkOne') { const bar = 4 * beat(d); fine({first: ((where(d) - outDelay() / 1000) % bar + bar) % bar}, '记住了，小节从这里数'); } else if (id === 'dkHalf' || id === 'dkTwice') { const b = s.bpm * (id === 'dkHalf' ? .5 : 2); if (b >= 45 && b <= 240) fine({bpm: b}); }
    };
    const sp = $('#dkSpeed'); if (sp) { sp.oninput = () => { if (!alone()) { sp.value = (d.tempo - 1) * 100; return toast('有别的声音在放，歌跟着它们的速度', true); } D.speed = d.tempo = 1 + sp.value / 100; send({do: 'tempo', to: d.tempo}); B.setup.bpm = Math.max(50, Math.min(200, s.bpm * d.tempo)); B.engine.setBpm(B.setup.bpm); tempo(); }; sp.onchange = () => sp.blur(); sp.ondblclick = () => { sp.value = 0; sp.oninput(); }; }
    const xs = $('#dkX'); if (xs) { xs.oninput = () => { D.mix = null; if (!on(it())) { xs.value = 0; return toast('先放着歌，再接下一首'); } if (enter()) cross(xs.value / 100); }; xs.onchange = () => xs.blur(); } paintKnob();
  }
  async function forget(id) { const left = await attempt(() => api('songRemove', id)); if (!left) return; calm(); D.d.forEach((d, i) => { if (d && d.song.id === id) { send({do: 'unload'}, i); D.d[i] = null; } }); D.songs = left; draw(); }

  Object.assign(W, {
    state: D, amount: {}, chain: () => B.engine.rack('deck'), tabs: ['pads', 'fx'], title: () => '打碟', arrived, load, where,
    busy: () => D.d.some(on), stop() { if (B.engine && B.engine.pair) calm(); D.d.forEach((d, i) => { if (on(d)) send({do: 'stop'}, i); }); },
    grid() { const d = on(it()) ? it() : D.d.find(on), s = d.st, bar = 4 * beat(d) / s.step * (d.rate / rate()); return {start: Math.max(s.frame, s.at) / rate() - phase(s.pos / d.rate, d, 4 * beat(d)) * bar, bar}; },
    extra: () => !!coming(), knob() { $$('#fxChips [data-i]').forEach(c => c.classList.toggle('on', +c.dataset.i === B.cur)); mixText(); }, cross, go, enter,
    heard(m) { if (m.grab) { if (D.took) D.took(m.grab); D.took = null; return; } const d = D.d[m.d]; if (!d) return; const was = d.st; d.st = m; if (m.ended && m.d === D.lead && coming() && (on(coming()) || D.auto)) { if (on(coming())) cross(1); else go(); } if (!was || was.on !== m.on || !!was.loop !== !!m.loop) this.paint(); },
    cells: () => KEYS.map(k => ({name: k.name(), say: k.say(), state: k.lit && k.lit() ? 'play' : ''})),
    how: () => '<b>键 1 放歌，其他键加花样。</b>红线是现在，点下面那条整首歌的图能跳过去。搓碟也可以只点一下。',
    box(el) { if (!el.querySelector('#deckView')) { el.innerHTML = '<canvas id="deckView"></canvas>'; el.onclick = e => { const c = $('#deckView'), d = it(); if (!d || e.target !== c) return; const r = c.getBoundingClientRect(); if ((e.clientY - r.top) / r.height < .68) return; const span = beat(d), t = (e.clientX - r.left) / r.width * d.seconds, was = where(d); let off = on(d) ? phase(was, d, span) : 0; send({do: 'loop', to: 0}); send({do: 'seek', pos: Math.max(0, d.song.first + (Math.floor((t - d.song.first) / span) + off) * span) * d.rate}); }; } if (!D.draw) picture(); list(); },
    down(i) { const k = KEYS[i]; if (!it() && i > 1) return toast(D.busy || '先加一首歌'); B.held[i].t = performance.now(); k.down(); this.paint(); },
    up(i, h) { const k = KEYS[i]; if (k.up && it()) k.up(h, performance.now() - h.t < 230); },
    turn(dir, held) { if (held === undefined && coming() && B.cur === rack().length) { D.mix = null; if (D.x === 0 && dir > 0 && !enter()) toast('先放着歌，再接下一首'); else cross(D.x + dir * .04); return true; } if (held === undefined || !B.held[held].way) return false; const k = KEYS[held]; if (k.turn && it()) { B.held[held].used = true; k.turn(Math.sign(dir)); } return true; },
    right,
    paint() { if (B.layer !== 'deck' || B.pick) return; if (D.say) D.say(); const c = this.cells(); $$('#beatPads .bp').forEach((el, i) => { const q = c[i]; if (!q) return; if (el.dataset.state !== q.state) el.dataset.state = q.state; const b = el.querySelector('b'), m = el.querySelector('em'); if (b.textContent !== q.name) b.textContent = q.name; if (m.textContent !== q.say) m.textContent = q.say; }); },
  });
}
