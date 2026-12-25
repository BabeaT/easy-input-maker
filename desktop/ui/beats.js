'use strict';
/* 娱乐模式: eight pads, one knob, a rack of effects. Web Audio does the sound.
   Helpers ($, esc, api, toast, fill, openCut…) come from app.js. */

/* ---------- effects: what the knob can turn ---------- */
const FX = {
  filter: {tag: 'FILTER', cn: '滤波', about: '左转闷在隔壁，右转只剩高频', two: 1,
    opts: {res: ['尖锐度', [[1, '柔'], [4, '标准'], [10, '尖叫']], 4]}, say: v => v === 0 ? '原声' : (v < 0 ? '闷 ' : '薄 ') + Math.round(Math.abs(v) * 100)},
  echo: {tag: 'ECHO', cn: '回声', about: '跟着拍子一遍遍重复',
    opts: {beat: ['间隔', [[.25, '1/16'], [.5, '1/8'], [.75, '附点'], [1, '1/4']], .75], fb: ['重复', [[.3, '两三下'], [.52, '标准'], [.72, '停不下来']], .52]}},
  space: {tag: 'SPACE', cn: '空间', about: '从小房间到大仓库',
    opts: {size: ['多大', [[.6, '房间'], [1.8, '大厅'], [4, '仓库']], 1.8]}},
  stutter: {tag: 'STUTTER', cn: '切片', about: '抓住刚打的一下连着重复，越转越快',
    opts: {div: ['拍子', [[1, '直拍'], [2 / 3, '三连音']], 1]}, say: v => v === 0 ? '原声' : ['1/4', '1/8', '1/16', '1/32'][Math.min(3, Math.floor(v * 3.999))]},
  tape: {tag: 'TAPE', cn: '磁带', about: '左转慢下来直到停带，右转加速', two: 1,
    opts: {up: ['右转', [[.5, '快一半'], [1, '快一倍']], .5]}, say: v => v === 0 ? '原速' : v < 0 ? (v <= -1 ? '停住' : `慢 ${Math.round(-v * 100)}`) : `快 ${Math.round(v * 100)}`},
  crush: {tag: 'CRUSH', cn: '压碎', about: '老采样机的颗粒',
    opts: {bits: ['多糙', [[10, '有点'], [7, '标准'], [4, '很脏']], 7]}},
  drive: {tag: 'DRIVE', cn: '过载', about: '推爆音箱那种厚', opts: {hot: ['多猛', [[6, '温'], [16, '标准'], [45, '炸']], 16]}},
  phase: {tag: 'PHASE', cn: '相位', about: '声音在里面打转', opts: {rate: ['转速', [[.18, '慢'], [.6, '标准'], [3, '快']], .6]}},
  pump: {tag: 'PUMP', cn: '抽吸', about: '每一拍压下去再弹起来，舞曲味', opts: {beat: ['每', [[1, '一拍'], [.5, '半拍']], 1]}},
  sway: {tag: 'SWAY', cn: '左右甩', about: '在两只耳朵之间来回跑，戴耳机听', opts: {beat: ['每', [[1, '一拍'], [2, '两拍'], [4, '四拍']], 2]}},
};
const FX_DEFAULT = ['filter', 'echo', 'space', 'stutter', 'tape', 'crush'];
const freshFx = () => Object.keys(FX).map(id => ({id, on: FX_DEFAULT.includes(id), opt: Object.fromEntries(Object.entries(FX[id].opts).map(([k, o]) => [k, o[2]]))}));
/* delay: milliseconds, null until measured; out: the speaker's own delay at that time */
const freshMic = () => ({device: '', bars: 2, gain: 100, gate: true, hear: false, delay: null, out: 0});
const freshSetup = () => { const k = SOUNDS.KITS[0]; return {v: 1, kit: k.id, bpm: k.bpm, vol: 85, pads: k.pads.map(p => ({...p})), fx: freshFx(), mine: [], rhythm: 'click', nudge: 0, way: 'easy', style: k.id, learned: {}, mic: freshMic()}; };

/* Anything read from disk is repaired rather than trusted. */
function repairSetup(raw, samples) {
  const base = freshSetup(), num = (v, lo, hi, d) => Number.isFinite(+v) && v !== null ? Math.max(lo, Math.min(hi, +v)) : d;
  if (!raw || typeof raw !== 'object') return base;
  const known = s => typeof s === 'string' && (SOUNDS.LIB[s] || s.startsWith('own:') && samples[s.slice(4)]);
  const pads = (list, d) => d.map((p, i) => { const r = (Array.isArray(list) && list[i]) || p; return {snd: r.snd === '' || known(r.snd) ? r.snd : p.snd, mode: ['shot', 'hold', 'loop'].includes(r.mode) ? r.mode : 'shot', choke: num(r.choke, 0, 4, 0) | 0, tune: num(r.tune, -24, 24, 0) | 0, vol: num(r.vol, 0, 100, 100)}; });
  const fx = (Array.isArray(raw.fx) ? raw.fx : []).filter((f, i, all) => f && FX[f.id] && all.findIndex(g => g && g.id === f.id) === i)
    .map(f => ({id: f.id, on: !!f.on, opt: Object.fromEntries(Object.entries(FX[f.id].opts).map(([k, o]) => [k, o[1].some(([v]) => v === (f.opt || {})[k]) ? f.opt[k] : o[2]]))}));
  for (const f of base.fx) if (!fx.some(g => g.id === f.id)) fx.push({...f, on: false});
  if (!fx.some(f => f.on)) fx[0].on = true;
  return {v: 1, kit: String(raw.kit || base.kit), rhythm: ['click', 'beat', 'off'].includes(raw.rhythm) ? raw.rhythm : 'click', nudge: num(raw.nudge, 0, 120, 0), way: WAYS[raw.way] ? raw.way : 'easy', style: GROOVES.STYLES[raw.style] ? raw.style : base.style, learned: Object.fromEntries(GROOVES.LESSONS.map(l => [l.id, num((raw.learned || {})[l.id], 0, 4, 0) | 0])), mic: (m => ({device: String(m.device || '').slice(0, 200), bars: [1, 2, 4, 8].includes(m.bars) ? m.bars : 2, gain: num(m.gain, 0, 400, 100), gate: m.gate !== false, hear: m.hear === true, delay: m.delay === null || m.delay === undefined ? null : num(m.delay, 0, 600, null), out: num(m.out, 0, 2000, 0)}))(raw.mic || {}),
    bpm: num(raw.bpm, 50, 200, base.bpm), vol: num(raw.vol, 0, 100, 85), pads: pads(raw.pads, base.pads), fx,
    mine: (Array.isArray(raw.mine) ? raw.mine : []).filter(m => m && m.name).slice(0, 12).map(m => ({id: String(m.id), name: String(m.name).slice(0, 20), bpm: num(m.bpm, 50, 200, 92), pads: pads(m.pads, base.pads)}))};
}

/* ---------- state and playing ---------- */
const B = {on: false, tab: 'pads', sel: 4, setup: null, samples: {}, play: {on: false, keys: 'off', note: ''}, engine: null, amount: {}, cur: 0, held: {}, loops: {}, cat: 'KICK', transit: null, demo: null, busy: false, layer: 'pads', press: 0, pick: false, back: 'pads'};
const PC_KEYS = ['1', '2', '3', '4', 'q', 'w', 'e', 'r'];
const rack = () => B.setup.fx.filter(f => f.on);
let beatsSaver = 0;
function saveBeats() { clearTimeout(beatsSaver); beatsSaver = setTimeout(() => api('beatsSave', B.setup).catch(e => toast(e.message, true)), 400); }

async function startEngine() {
  if (!B.engine) { B.engine = await new BeatEngine(new AudioContext({latencyHint: 'interactive'})).build(); }
  B.engine.onloop = onLoopState; B.engine.onwav = onWav; B.engine.ondeck = m => WAYS.deck.heard(m);
  const ctx = B.engine.ctx; applySetup();
  // Without an output device resume() never settles; it starts by itself once there is one.
  await Promise.race([ctx.resume(), new Promise(r => setTimeout(r, 1500))]);
  if (ctx.state !== 'running') toast('没找到能出声的设备，接上耳机或音箱就有声音', true);
}
function applySetup() {
  const e = B.engine; if (!e) return; e.setBpm(B.setup.bpm); setVolume();
  for (const f of B.setup.fx) {
    if (!f.on) { for (const t of L.tracks) if (t.amount[f.id]) { t.amount[f.id] = 0; e.tracks[t.i].fx.set(f.id, 0); } for (const w of Object.values(WAYS)) if (w.amount && w.amount[f.id]) { w.amount[f.id] = 0; w.chain().set(f.id, 0); } }
    if (!f.on) B.amount[f.id] = 0; e.option(f.id, f.opt); e.set(f.id, B.amount[f.id] || 0);
  }
  B.setup.pads.forEach(p => prepare(p.snd));
}
function setVolume() { const e = B.engine, v = (B.setup.vol / 100) ** 1.6; e.smooth(e.n.vol.gain, v); e.smooth(e.n.click.gain, v * .6); }
async function prepare(snd) {
  const e = B.engine; if (!e || !snd || e.buffers.has(snd)) return;
  if (!snd.startsWith('own:')) { e.buffer(snd); return; }
  try {
    const raw = atob(await api('beatRead', snd.slice(4))), bytes = new Uint8Array(raw.length); for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
    e.buffer(snd, Float32Array.from(new Int16Array(bytes.buffer), v => v / 32768));
  } catch (err) { toast('有个自己的声音读不出来了', true); }
}

async function setMode(on) {
  if (B.busy) return; B.busy = true; paintMode();
  try {
    if (on) {
      const saved = await api('beats'); B.samples = saved.samples; B.setup = repairSetup(saved.setup, B.samples);
      B.amount = {}; B.cur = 0; B.pick = false; B.layer = B.back = B.setup.way; await startEngine();
    }
    enterMode(on);
    B.play = await api('playMode', on); if (B.play.on !== on) enterMode(B.play.on);
  } catch (e) { enterMode(false); toast(e.message || '没切成', true); }
  B.busy = false; paintMode(); if (B.on) renderBeats();
}
function enterMode(on) {
  B.on = on; document.body.classList.toggle('play', on); paintMode();
  if (on) { $$('.spread').forEach(s => s.classList.toggle('on', s.id === 's-play')); renderBeats(); }
  else { leaveLoops(); stopDemo(); if (B.engine) { B.engine.silence(); setTimeout(() => { if (!B.on) B.engine.ctx.suspend(); }, 300); } B.held = {}; B.loops = {}; if (B.cut) { stopCut(); SND.cut = null; B.cut = false; } showTab(current); }
}
function paintMode() { $$('#mode button').forEach(b => { b.classList.toggle('on', (b.dataset.mode === 'play') === B.on); b.disabled = B.busy; }); }
// The tray or a failed switch can also change the mode.
function onPlayEvent(p) { B.play = p; if (B.busy) return; if (p.on !== B.on) { setMode(p.on); return; } if (B.on) paintStatus(); }

function padDown(i, from) {
  if (!B.on || B.held[i]) return; if (B.pick) return pickWay(i); const way = WAYS[B.layer];
  if (way.down) { B.held[i] = {from, way: B.layer, used: false}; light(i, true); return way.down(i); }
  if (B.layer === 'tracks') return loopDown(i, from); const pad = B.setup.pads[i], e = B.engine; if (!pad || !e) return;
  B.held[i] = {from, voice: null}; if (B.sel !== i) { B.sel = i; if (B.tab === 'sounds' && !B.cut) renderBeatsRight(); markSel(); }
  if (pad.mode === 'loop' && B.loops[i]) { e.end(B.loops[i]); delete B.loops[i]; light(i, false); return; }
  e.loop({do: 'cut', at: e.frame(e.ctx.currentTime)}); // a new hit ends the ringing tail of the last take
  const v = e.hit('pad' + i, pad); B.held[i].voice = v; if (v && L.rec) takeHit(e.ctx.currentTime); if (pad.mode === 'loop' && v) B.loops[i] = v;
  light(i, true); splash(i);
}
function padUp(i) { const h = B.held[i]; if (!h) return; delete B.held[i]; if (h.way) { light(i, false); if (WAYS[h.way].up) WAYS[h.way].up(i, h); return; } if (h.track) return loopUp(i, h); const pad = B.setup.pads[i]; if (pad.mode === 'hold' && h.voice) B.engine.end(h.voice, 0, .03); if (pad.mode !== 'loop' || !B.loops[i]) light(i, false); }
function light(i, on) { const p = $(`#beatPads [data-pad="${i}"]`); if (p) p.classList.toggle('hit', on); }
function markSel() { $$('#beatPads [data-pad]').forEach(p => p.classList.toggle('sel', !B.pick && !WAYS[B.layer].cells && +p.dataset.pad === (B.layer === 'pads' ? B.sel : L.cur))); }
function splash(i) {
  const p = $(`#beatPads [data-pad="${i}"]`); if (!p) return; const s = document.createElement('i'); s.className = 'splash';
  s.innerHTML = splatSVG(['#D8FF3E', '#FF7EB6', '#4DA3FF', '#FFC83D'][i % 4], 9, 130, (Math.random() * 1e6) | 0); p.appendChild(s); setTimeout(() => s.remove(), 380);
}

let lastTurn = 0;
function turn(dir) {
  if (!B.on) return; const now = performance.now(), quick = now - lastTurn < 45 ? 2 : 1; lastTurn = now;
  const held = Object.keys(B.held)[0];
  if (held !== undefined && B.held[held].track) return loopTurn(+held, dir * quick);
  if (WAYS[B.layer].turn && WAYS[B.layer].turn(dir * quick, held)) return;
  if (held !== undefined && !B.held[held].way) { // a held pad borrows the knob: tune it
    const pad = B.setup.pads[held]; pad.tune = Math.max(-24, Math.min(24, pad.tune + dir)); const v = B.held[held].voice || B.loops[held]; if (v) B.engine.retune(v, pad.tune);
    saveBeats(); const t = $(`#beatPads [data-pad="${held}"] .tn`); if (t) t.textContent = tuneText(pad.tune); if (B.tab === 'sounds' && !B.cut) renderBeatsRight(); return;
  }
  const f = rack()[B.cur]; if (!f) return; const min = FX[f.id].two ? -1 : 0;
  setAmount(f.id, Math.max(min, Math.min(1, Math.round(((amounts()[f.id] || 0) + dir * quick * .05) * 20) / 20)));
}
/* The knob works on the pads, or on the track last touched. */
const amounts = () => WAYS[B.layer].amount || (B.layer === 'tracks' ? L.tracks[L.cur].amount : B.amount);
const chain = () => WAYS[B.layer].chain ? WAYS[B.layer].chain() : B.layer === 'tracks' ? B.engine.track(L.cur).fx : B.engine.pads;
function setAmount(id, v) { amounts()[id] = v; chain().set(id, v); paintKnob(); }
function nextFx() {
  if (!B.on) return; if (B.pick) return setLayer(B.back); const held = Object.keys(B.held)[0]; if (held !== undefined) return B.held[held].track ? loopWipe(+held) : clearFx();
  if (L.rec) { B.press = 0; return finishTake(); }
  const now = performance.now(), n = rack().length + (WAYS[B.layer].extra && WAYS[B.layer].extra() ? 1 : 0);
  if (now - B.press < 350) { B.press = 0; clearTimeout(B.later); if (!WAYS[B.layer].press) B.cur = (B.cur + n - 1) % n; return openPick(); }
  if (WAYS[B.layer].press) { B.press = now; clearTimeout(B.later); B.later = setTimeout(() => { if (B.on && !B.pick && WAYS[B.layer].press) WAYS[B.layer].press(); }, 340); return; }
  B.press = now; B.cur = (B.cur + 1) % n; paintKnob();
}
function clearFx() { for (const f of B.setup.fx) if (amounts()[f.id]) setAmount(f.id, 0); paintKnob(); toast('效果全关了'); }
const tuneText = t => t ? (t > 0 ? '+' : '') + t : '';
function onPadEvent(p) {
  if (p.t) { const d = Date.now() - p.t; if (d >= 0 && d < 500) B.transit = B.transit === null ? d : B.transit * .8 + d * .2; }
  if (p.k.startsWith('pad')) { if (p.down) { padDown(+p.k[3], 'kb'); paintLatency(); } else padUp(+p.k[3]); }
  else if (p.down) p.k === 'fx_next' ? nextFx() : turn(p.k === 'fx_up' ? 1 : -1);
}

/* ---------- a rhythm to play over: the kit's own beat, or a click ---------- */
function toggleDemo() { if (B.demo) stopDemo(); else startRhythm('beat'); }
function startRhythm(kind) {
  stopDemo(); const kit = SOUNDS.KITS.find(k => k.id === B.setup.kit) || SOUNDS.KITS[0], e = B.engine, now = e.ctx.currentTime;
  const d = B.demo = {kind, step: 0, at: now + .08, kit, len: 15 / B.setup.bpm};
  const g = grid(true); if (g) { d.len = g.bar / 16; d.step = Math.ceil((now + .05 - g.start) / d.len); d.at = g.start + d.step * d.len; } // join what is playing else e.pads.restartPump(d.at);
  d.timer = setInterval(() => {
    while (d.at < e.ctx.currentTime + .14) {
      const len = d.len, late = d.step % 2 ? len * (kit.id === 'street' || kit.id === 'night' ? .16 : 0) : 0, side = !loopEmpty() || !!L.rec, wait = t => (t - e.ctx.currentTime) * 1000;
      if (kind === 'click') { const r = L.rec; if (d.step % 4 === 0 && !(r && r.auto && r.first && d.at > r.end - .02)) e.tick(d.at, d.step % 16 === 0); }
      else for (const [i, row] of Object.entries(kit.beat)) {
        const c = row[d.step % row.length], pad = B.setup.pads[i]; if (c === '.' || !pad || pad.mode === 'loop') continue;
        const v = e.hit('pad' + i, pad, d.at + late, c === 'o' ? .45 : .9, side); if (v && pad.mode === 'hold') e.end(v, d.at + len * 2);
        if (B.layer === 'pads') setTimeout(() => { if (B.demo === d && !B.held[i] && B.layer === 'pads') { light(i, true); setTimeout(() => { if (!B.held[i] && !B.loops[i] && B.layer === 'pads') light(i, false); }, 90); } }, wait(d.at + late));
      }
      const bar = d.step % 16; setTimeout(() => { if (B.demo === d) $$('#beatSteps i').forEach((s, k) => s.classList.toggle('on', k === bar)); }, wait(d.at));
      d.step++; d.at += len;
    }
  }, 25); paintDemo();
}
function stopDemo() { if (!B.demo) return; clearInterval(B.demo.timer); B.demo = null; $$('#beatSteps i').forEach(s => s.classList.remove('on')); paintDemo(); }
function paintDemo() { const b = $('#beatDemo'); if (b) { b.textContent = B.demo ? '停' : '放一段节奏'; b.classList.toggle('on', !!B.demo); } paintLoops(); }
function setTempo(v, quiet) {
  if (!loopEmpty() || L.rec || WAYS.easy.busy() || WAYS.deck.busy()) { if (!quiet) toast(loopEmpty() ? '正在放着，速度先锁住。全部停止后才能改' : '有轨道在，速度先锁住。全部清空后才能改', true); const b = $('#beatBpm'); if (b) b.value = Math.round(B.setup.bpm); return; }
  B.setup.bpm = Math.max(50, Math.min(200, v || 92)); B.engine.setBpm(B.setup.bpm); if (B.demo) B.demo.len = 15 / B.setup.bpm; const b = $('#beatBpm'); if (b) b.value = Math.round(B.setup.bpm); saveBeats();
}

/* ---------- five loops ----------
   Recording waits for the first hit, except the first track with a rhythm on,
   which starts on the bar after a count-in. L.tracks mirrors the audio thread. */
const L = {tracks: Array.from({length: 5}, (_, i) => ({i, state: 'empty', gone: false, layer: false, layerOn: true, len: 0, anchor: 0, amount: {}, vol: 100})), master: null, cur: 0, last: [], rec: null, out: null, mic: {on: false, busy: false, name: '', level: 0, list: []}};
const TAKE_MAX = 57;
const loopEmpty = () => L.tracks.every(t => t.state === 'empty');
const clock = () => B.engine.ctx.currentTime;
function onLoopState(m) { if (m.dump !== undefined) { if (L.dump) L.dump(m); return; } m.tracks.forEach((s, i) => Object.assign(L.tracks[i], s)); L.master = m.master; const r = L.rec; if (r && r.auto && r.sent && clock() > r.end - .1 && L.tracks[r.i].state === 'play') sungTake(); paintLoops(); }
const buffers = frames => [new Float32Array(frames), new Float32Array(frames)];

function setLayer(layer) { const was = B.layer; if (was !== layer && WAYS[was].leave) WAYS[was].leave(); B.pick = false; B.layer = layer; B.cur = Math.min(B.cur, rack().length - 1); if (layer !== was) B.back = was; renderGrid(); if (B.tab === 'pads' || WAYS[layer].tabs) renderBeatsRight(); }
/* Double press: the eight keys choose the way to play for a moment. */
function openPick() { if (WAYS[B.layer].leave) WAYS[B.layer].leave(); B.pick = true; renderGrid(); }
function pickWay(i) {
  const way = Object.keys(WAYS)[i]; if (i === 7) { B.pick = false; stopEverything(); renderGrid(); return; } if (!way) return;
  if (L.rec) dropTake(); if (way === B.layer) { B.pick = false; renderGrid(); } else { B.setup.way = way; saveBeats(); setLayer(way); }
}
/* The bars everything keeps to, in seconds of the audio clock; null when nothing plays. */
function grid(notDemo, notDeck) {
  const rate = B.engine.ctx.sampleRate;
  if (L.master && !loopEmpty()) { const long = L.master.len / rate; return {start: L.master.start / rate, bar: long / Math.max(1, Math.round(long * B.setup.bpm / 240))}; }
  if (WAYS.easy.busy()) return WAYS.easy.grid(); if (!notDeck && WAYS.deck.busy()) return WAYS.deck.grid(); const d = B.demo; return d && !notDemo ? {start: d.at - (d.step % 16) * d.len, bar: 16 * d.len} : null;
}

function readyTrack(i) { const e = B.engine; e.track(i).fx.sliceAt = len => { if (!L.master) return clock(); const s = L.master.start / e.ctx.sampleRate; return s + Math.floor((clock() - s) / len) * len; }; }
/* Puts ready samples into the first empty track. make(bar seconds) gives a loop of `bars` bars.
   Returns the track, or -1 when all are full. */
function toTrack(make, bars, bpm, play) {
  const i = L.tracks.findIndex(t => t.state === 'empty'), e = B.engine, rate = e.ctx.sampleRate; if (i < 0) { toast('五条轨都满了，先清空一条', true); return -1; }
  let g = grid(true), master; if (!g) { B.setup.bpm = bpm; e.setBpm(bpm); g = {start: clock() + .06, bar: 240 / bpm}; }
  const parts = make(g.bar), one = Math.round(g.bar * bars * rate); let buf = e.fit(parts, one), anchor = Math.round(g.start * rate);
  if (loopEmpty()) { anchor += Math.floor((e.frame(clock()) - anchor) / one) * one; if (anchor < e.frame(clock()) - one) anchor += one; master = {start: anchor, len: one}; }
  else { // whole rounds of the first track
    const M = L.master.len, m = Math.max(1, Math.round(M / rate / g.bar)), gcd = (a, b) => b ? gcd(b, a % b) : a, all = m * bars / gcd(m, bars), len = all / m * M; anchor = L.master.start;
    buf = buf.map(d => { const o = new Float32Array(len); for (let k = 0; k < all / bars; k++) { const at = Math.round(k * len * bars / all); o.set(d.subarray(0, Math.min(d.length, len - at)), at); } return o; });
  }
  readyTrack(i); resetTrack(L.tracks[i]); L.cur = i; L.last = [i]; e.loop({do: 'load', i, buf: buf.map(d => d.slice()), anchor, master, play}); return i;
}

function startTake(i) {
  const e = B.engine, t = L.tracks[i], kind = t.state === 'empty' ? 'rec' : 'dub', first = kind === 'rec' && loopEmpty(), steady = first && B.setup.rhythm !== 'off';
  readyTrack(i);
  if (kind === 'rec') { for (const x of first ? L.tracks : [t]) resetTrack(x); } else if (t.amount.tape) { t.amount.tape = 0; e.track(i).fx.set('tape', 0); }
  const r = L.rec = {i, kind, first, steady, hits: [], sent: false, at: 0}; L.cur = i;
  if (L.mic.on) { // the length is fixed beforehand and the take closes by itself: no knob to be heard
    const rate = e.ctx.sampleRate, bar = 240 / B.setup.bpm, want = B.setup.mic.bars * bar; let at, len; Object.assign(r, {auto: true, steady: first, peak: 0});
    if (first) { const g = !B.demo && grid(true); if (g) at = g.start + Math.ceil((clock() + .4 - g.start) / g.bar) * g.bar; else if (!B.demo) startRhythm(B.setup.rhythm === 'beat' ? 'beat' : 'click'), at = B.demo.at + 16 * B.demo.len; else at = nextBar(); at = e.frame(at); len = e.frame(want); }
    else {
      const M = L.master.len; len = kind === 'dub' ? t.len : Math.max(1, Math.min(Math.floor(60 * rate / M), Math.ceil(want * rate / M - .01))) * M;
      const from = kind === 'dub' ? t.anchor : L.master.start, step = kind === 'dub' ? t.len : M; at = from + Math.ceil((e.frame(clock() + .5) - from) / step) * step;
    }
    r.at = at / rate; r.end = (at + len) / rate; r.sent = true; const mic = e.frame(micDelay() / 1000), nudge = first ? 0 : e.frame(B.setup.nudge / 1000);
    e.loop({do: kind, i, at, len, mic, nudge, first, buf: buffers(kind === 'dub' ? len : len + e.frame(.5))});
  } else if (steady) {
    const g = !B.demo && grid(true); if (g) { r.at = g.start + Math.ceil((clock() + .4 - g.start) / g.bar) * g.bar; r.click = false; } // something plays already: the next bar
    else if (!B.demo) { startRhythm(B.setup.rhythm); r.at = B.demo.at + 16 * B.demo.len; } // one bar to count in
    else r.at = nextBar();
    sendTake();
  }
  setLayer('pads');
}
function nextBar() { const d = B.demo, at = d.at + ((16 - d.step % 16) % 16) * d.len; return at - clock() < d.len * 4 ? at + 16 * d.len : at; }
function resetTrack(t) { const fx = B.engine.tracks[t.i].fx; for (const id in t.amount) if (t.amount[id] && fx) fx.set(id, 0); t.amount = {}; setTrackVol(t, 100); }
function setTrackVol(t, v) { t.vol = Math.max(0, Math.min(120, v)); B.engine.smooth(B.engine.tracks[t.i].fader.gain, (t.vol / 100) ** 1.6); }
function sendTake() {
  const e = B.engine, r = L.rec, nudge = r.first ? 0 : e.frame(B.setup.nudge / 1000); r.sent = true;
  if (r.kind === 'rec') e.loop({do: 'rec', i: r.i, at: e.frame(r.at), first: r.first, nudge, buf: buffers(e.frame(TAKE_MAX + 5))});
  else e.loop({do: 'dub', i: r.i, at: e.frame(r.at), nudge, buf: buffers(L.tracks[r.i].len)});
}
function takeHit(at) { const r = L.rec; r.hits.push(at); if (!r.sent) { r.at = at; sendTake(); } paintLoops(); }

function finishTake() {
  const e = B.engine, r = L.rec, now = clock(); if (!r) return; if (r.auto) { dropTake(); toast('这遍不要了，点轨道重来'); return; } L.rec = null; L.cur = r.i;
  if (!r.hits.some(h => h >= r.at - .1)) { if (r.sent) e.loop({do: 'drop', i: r.i}); if (r.steady && B.demo && B.demo.kind === 'click') stopDemo(); toast('没打东西，这一轨没动'); }
  else {
    if (r.kind === 'dub') e.loop({do: 'play', i: r.i});
    else {
      let len; if (r.first) { const f = firstLoop(now - r.at, B.setup.bpm, r.steady); len = e.frame(f.seconds); if (!r.steady) { B.setup.bpm = f.bpm; e.setBpm(f.bpm); const b = $('#beatBpm'); if (b) b.value = Math.round(f.bpm); saveBeats(); } }
      e.loop({do: 'close', i: r.i, end: e.frame(now), len, hits: r.hits.map(h => e.frame(h))});
      L.tracks[r.i].state = 'play';
    }
    if (r.steady && B.demo && B.demo.kind === 'click') stopDemo();
    L.last = [r.i];
  }
  setLayer('tracks');
}
function sungTake() {
  const r = L.rec; L.rec = null; L.cur = r.i; L.last = [r.i]; if (r.first && B.demo && B.demo.kind === 'click') stopDemo();
  if (r.peak < .01 && !r.hits.length) toast('这一轨几乎没声音，去 MIC 页看看麦克风选对没有', true); setLayer('tracks');
}
function dropTake() { const r = L.rec; if (!r) return; L.rec = null; if (r.sent) B.engine.loop({do: 'drop', i: r.i}); if (r.steady && B.demo && B.demo.kind === 'click') stopDemo(); setLayer('tracks'); }

function tapTrack(i) {
  if (L.rec) return finishTake(); const t = L.tracks[i]; L.cur = i;
  if (t.state === 'stop') B.engine.loop({do: 'play', i}); else if (t.state === 'empty' || t.state === 'play') startTake(i);
  paintKnob();
}
function stopTrack(i) { L.cur = i; B.engine.loop({do: 'stop', i}); }
const sounding = () => !!B.demo || !!L.rec || Object.keys(B.loops).length > 0 || Object.values(WAYS).some(w => w.busy && w.busy()) || L.tracks.some(t => t.state === 'play' || t.state === 'dub');
/* One press and it is quiet: tracks, rhythm, looping pads, echoes. A take in progress is thrown away. */
function stopEverything() {
  if (!B.on || !B.engine || L.mic.busy) return; if (L.rec) dropTake(); stopDemo();
  const loops = Object.keys(B.loops); B.loops = {}; if (B.layer === 'pads') loops.forEach(i => light(i, false)); for (const w of Object.values(WAYS)) if (w.stop) w.stop(); B.engine.silence(); paintLoops();
}
function toggleAll() { if (sounding()) stopEverything(); else B.engine.loop({do: 'play'}); }
function undoLast() {
  if (L.rec) return dropTake(); if (!L.last.length) return toast('还没有能撤的'); const t = L.tracks[L.last[0]], back = t.gone || t.layer && !t.layerOn;
  L.last.forEach(i => B.engine.loop({do: 'undo', i})); toast(back ? '恢复了' : t.layer ? '撤掉了刚叠的' : '撤掉了这一轨');
}
function clearTracks(list) { if (L.rec) dropTake(); const full = list.filter(i => L.tracks[i].state !== 'empty'); if (!full.length) return; full.forEach(i => B.engine.loop({do: 'clear', i})); L.last = full; toast('清空了，点错就按撤销'); }
function toggleRhythm() { if (B.demo) stopDemo(); else startRhythm(B.setup.rhythm === 'off' ? 'click' : B.setup.rhythm); }

function loopDown(i, from) {
  B.held[i] = {from, track: true, t: performance.now(), used: false}; light(i, true);
  if (L.rec) { B.held[i].used = true; finishTake(); } else if (i < 5 && L.cur !== i) { L.cur = i; markSel(); paintKnob(); }
}
function loopUp(i, h) {
  light(i, false); if (h.used) return;
  if (i < 5) { if (performance.now() - h.t >= 400 && L.tracks[i].state === 'play') stopTrack(i); else tapTrack(i); }
  else [undoLast, toggleRhythm, toggleAll][i - 5]();
}
function loopTurn(i, dir) {
  B.held[i].used = true;
  if (i < 5) { setTrackVol(L.tracks[i], L.tracks[i].vol + dir * 4); paintLoops(); }
  else if (i === 6) setTempo(Math.round(B.setup.bpm) + dir);
  else if (i === 7) { B.setup.vol = Math.max(0, Math.min(100, B.setup.vol + dir * 3)); const s = $('#beatVol'); if (s) s.value = B.setup.vol; setVolume(); saveBeats(); }
}
function loopWipe(i) { B.held[i].used = true; if (i === 7) toggleMic(); else if (i < 5) clearTracks([i]); else if (i === 5) clearTracks([0, 1, 2, 3, 4]); }
function leaveLoops() { if (L.rec) dropTake(); micOff(); if (B.engine) { if (L.out) B.engine.n.tap.port.postMessage({do: 'untap'}); B.engine.loop({do: 'stop'}); } for (const w of Object.values(WAYS)) if (w.stop) w.stop(); }

/* What each track is doing, in words and as a bar. */
const TRACK_SAY = {empty: '空', play: '在播', dub: '在叠', stop: '停着', rec: '在录'};
function trackSay(t) {
  const r = L.rec; if (r && r.i === t.i) { if (!r.sent) return '等你打第一下'; const left = r.at - clock(); return left > 0 ? (r.steady ? `数拍 ${Math.min(4, Math.ceil(left / (60 / B.setup.bpm)))}` : `${Math.ceil(left / (60 / B.setup.bpm))} 拍后开始`) : r.auto ? `剩 ${Math.max(1, Math.ceil(r.end - clock()))} 秒` : r.kind === 'dub' ? '在叠' : `在录 ${Math.floor(clock() - r.at)} 秒`; }
  return TRACK_SAY[t.state];
}
function trackAt(t) { if (!t.len || t.state === 'empty' || t.state === 'stop') return 0; const f = clock() * B.engine.ctx.sampleRate - t.anchor; return ((f % t.len) + t.len) % t.len / t.len; }
function paintLoops() {
  if (!B.on || !B.engine) return; const bpm = $('#beatBpm'), n = String(Math.round(B.setup.bpm)); if (bpm && bpm.value !== n && document.activeElement !== bpm) bpm.value = n; // songs and phrases set it too
  for (const t of L.tracks) for (const el of $$(`[data-track="${t.i}"]`)) {
    const live = L.rec && L.rec.i === t.i; el.dataset.state = live ? 'rec' : t.state; const say = el.querySelector('em'), text = trackSay(t); if (say && say.textContent !== text) say.textContent = text;
    const v = el.querySelector('.tn'); if (v) v.textContent = t.vol === 100 ? '' : t.vol; el.style.setProperty('--p', trackAt(t).toFixed(3));
  }
  const r = $('#beatPads [data-fn="6"] em'); if (r) r.textContent = B.demo ? (B.demo.kind === 'click' ? '节拍器开着' : '鼓点开着') : '关着';
  const a = $('#beatPads [data-fn="7"] em'); if (a) a.textContent = `${sounding() ? '全停' : '全播'} · 麦${L.mic.on ? '开' : '关'}`;
  const u = $('#beatPads [data-fn="5"] em'); if (u) { const t = L.tracks[L.last[0]]; u.textContent = !t ? '还没有' : t.gone || t.layer && !t.layerOn ? '再点恢复' : `轨道 ${t.i + 1}`; }
  const mb = $('#micBtn'); if (mb) { mb.dataset.state = L.mic.on ? 'on' : 'empty'; mb.querySelector('em').textContent = L.mic.busy ? '…' : L.mic.on ? '开' : '关'; mb.style.setProperty('--p', Math.min(1, L.mic.level * 1.3).toFixed(3)); }
  const ml = $('#micLevel'); if (ml) { ml.style.setProperty('--p', Math.min(1, L.mic.level * 1.3).toFixed(3)); ml.dataset.hot = L.mic.level > .97 ? 1 : ''; }
  for (const [id, idle] of [['#outLive', '录现场'], ['#beatRec', '录下来']]) { const o = $(id); if (o) { o.textContent = L.out ? (L.out.frames ? '正在录这一圈…' : `停下并保存 · ${Math.max(0, Math.floor(clock() - L.out.t))} 秒`) : idle; o.classList.toggle('on', !!L.out); } }
  if (!B.pick && WAYS[B.layer].paint) WAYS[B.layer].paint();
}
setInterval(() => { if (!B.on) return; readLevel(); const r = L.rec; if (r && r.auto && clock() > r.end + .4) sungTake(); if (r && !r.auto && r.sent && r.kind === 'rec' && clock() - r.at > TAKE_MAX - (L.master && !r.first ? L.master.len / B.engine.ctx.sampleRate : 0)) { toast('一轨最长一分钟，先收住了'); finishTake(); } paintLoops(); }, 60);

/* ---------- the microphone ---------- */
const outDelay = () => Math.round(((B.engine.ctx.baseLatency || 0) + (B.engine.ctx.outputLatency || 0)) * 1000);
const micDelay = () => B.setup.mic.delay === null ? B.engine.guessDelay() * 1000 : B.setup.mic.delay;
function toggleMic() { return L.mic.on ? micOff() : micOn(); }
function micOff() { if (!B.engine || !L.mic.on) return; if (L.rec && L.rec.auto) dropTake(); B.engine.closeMic(); L.mic.on = false; L.mic.level = 0; paintLoops(); if (B.tab === 'mic' && B.on) renderBeatsRight(); }
async function micOn(name) {
  const m = B.setup.mic, was = m.device; if (L.mic.busy) return; if (L.rec) dropTake(); L.mic.busy = true; paintLoops();
  try {
    let track = await B.engine.openMic(''); L.mic.list = (await navigator.mediaDevices.enumerateDevices()).filter(d => d.kind === 'audioinput' && !['default', 'communications'].includes(d.deviceId));
    const pick = L.mic.list.find(d => d.label === (name || m.device)) || L.mic.list.find(d => /easyinput/i.test(d.label)); // names stay, ids do not
    if (pick && track.getSettings().deviceId !== pick.deviceId) track = await B.engine.openMic(pick.deviceId);
    if (!B.on) { B.engine.closeMic(); L.mic.busy = false; return; }
    L.mic.name = track.label || '默认麦克风'; m.device = L.mic.name; if (was && was !== m.device) m.delay = null; L.mic.on = true; applyMic(); saveBeats();
    track.onended = () => { micOff(); toast('麦克风断开了', true); };
    toast(m.delay === null ? '麦克风开了。戴上耳机，先去 MIC 页对一下延迟' : Math.abs(outDelay() - m.out) > 25 ? '换过耳机或音箱？去 MIC 页重新对一下延迟' : '麦克风开了，记得戴耳机');
  } catch (e) {
    B.engine.closeMic(); L.mic.on = false;
    toast({NotAllowedError: 'Windows 没让用麦克风。设置 → 隐私和安全性 → 麦克风，允许桌面应用', NotFoundError: '没找到麦克风。键盘要插 USB', NotReadableError: '麦克风打不开，可能被别的软件独占了'}[e.name] || '麦克风打不开', true);
  }
  L.mic.busy = false; paintLoops(); if (B.tab === 'mic' && B.on) renderBeatsRight();
}
function applyMic() { const e = B.engine, m = B.setup.mic; e.smooth(e.n.gain.gain, m.gain / 100); e.smooth(e.n.hear.gain, m.hear ? 1 : 0); e.gated = m.gate; e.gateOn(m.gate); }
const levels = new Float32Array(2048);
function readLevel() { if (!L.mic.on) return; B.engine.n.meter.getFloatTimeDomainData(levels); let p = 0; for (const v of levels) p = Math.max(p, Math.abs(v)); L.mic.level = Math.max(p, L.mic.level * .85); const r = L.rec; if (r && r.auto && clock() > r.at) r.peak = Math.max(r.peak, p); }
async function measureMic() {
  if (!L.mic.on || L.mic.busy) return; if (L.rec) dropTake(); stopDemo(); B.engine.loop({do: 'stop'}); L.mic.busy = true; const b = $('#micMeasure'); if (b) b.textContent = '在听…'; let s = null;
  try { s = await B.engine.measure(); } catch (e) { /* reported below */ }
  L.mic.busy = false; if (s === null) toast('没听清。把耳机贴近麦克风，声音开大一点，再试一次', true);
  else { B.setup.mic.delay = Math.round(s * 1000); B.setup.mic.out = outDelay(); saveBeats(); toast(`对好了，${B.setup.mic.delay} 毫秒`); }
  if (B.tab === 'mic' && B.on) renderBeatsRight();
}
function renderMic() {
  const m = B.setup.mic, on = L.mic.on, seg = (name, items, cur) => `<span class="mini">${items.map(([v, t]) => `<button class="${v === cur ? 'on' : ''}" data-${name}="${v}">${t}</button>`).join('')}</span>`;
  fill('#playR', `<div class="cat">嘴、说唱、拍桌子都行</div><div class="row"><button class="btn ${on ? '' : 'acid'}" id="micGo">${on ? '关掉麦克风' : '打开麦克风'}</button>${on ? `<select class="inp" id="micPick" style="max-width:230px">${L.mic.list.map(d => `<option ${d.label === L.mic.name ? 'selected' : ''}>${esc(d.label)}</option>`).join('')}</select>` : ''}</div>
    <div id="micLevel"></div><p class="tip" style="text-align:left;margin:6px 0 14px">${on ? '一定要戴耳机，不然喇叭里的伴奏会一起录进去。录的时候八个键照样能打，两样录在同一轨。' : '打开以后，点哪条轨就录哪条。键盘的麦克风要插 USB。'}</p>
    <div class="cat">1. 先对延迟，换耳机或麦克风以后重来</div><div class="row"><button class="btn sm" id="micMeasure" ${on ? '' : 'disabled'}>对一下</button><input type="range" id="micDelay" min="0" max="600" value="${Math.round(micDelay())}"> <em id="micDelayV"></em></div>
    <p class="tip" style="text-align:left;margin:6px 0 14px">把耳机贴近麦克风，点「对一下」，会响五声。对不上再自己拖：听着慢就调大，听着快就调小。</p>
    <div class="cat">2. 一次录几小节</div>${seg('bars', [1, 2, 4, 8].map(v => [v, v]), m.bars)}
    <p class="tip" style="text-align:left;margin:6px 0 14px">数完拍开始，录满自动接上循环，不用按键。录砸了按一下旋钮作废。已经有轨道时，至少录满一圈。</p>
    <div class="padopts" style="grid-template-columns:76px 1fr"><label>录音音量</label><span><input type="range" id="micGain" min="0" max="400" step="5" value="${m.gain}"> <em id="micGainV">${m.gain}%</em></span>
      <label>安静时</label>${seg('gate', [['1', '自动静音'], ['', '照样录']], m.gate ? '1' : '')}<label>耳机里</label>${seg('hear', [['', '不放自己的声音'], ['1', '放']], m.hear ? '1' : '')}</div>`);
  const say = () => { $('#micDelayV').textContent = m.delay === null ? `约 ${Math.round(micDelay())} 毫秒（估的）` : `${m.delay} 毫秒`; }; say();
  $('#playR').onclick = e => {
    const d = e.target.dataset; if (e.target.id === 'micGo') toggleMic(); else if (e.target.id === 'micMeasure') measureMic();
    else if (d.bars) { m.bars = +d.bars; saveBeats(); renderMic(); } else if (d.gate !== undefined) { m.gate = !!d.gate; applyMic(); saveBeats(); renderMic(); } else if (d.hear !== undefined) { m.hear = !!d.hear; applyMic(); saveBeats(); renderMic(); }
  };
  $('#micDelay').oninput = e => { m.delay = +e.target.value; m.out = outDelay(); say(); saveBeats(); }; $('#micGain').oninput = e => { m.gain = +e.target.value; $('#micGainV').textContent = m.gain + '%'; applyMic(); saveBeats(); };
  for (const s of ['#micDelay', '#micGain']) $(s).onchange = e => e.target.blur(); if ($('#micPick')) $('#micPick').onchange = e => { const name = e.target.value; micOff(); micOn(name); }; paintLoops();
}

/* ---------- to a WAV file ---------- */
async function startOut(round) {
  if (L.out) { if (!L.out.frames) B.engine.n.tap.port.postMessage({do: 'untap'}); return; }
  const e = B.engine, rate = e.ctx.sampleRate, on = L.tracks.filter(t => t.state === 'play'); if (round && !on.length) return toast('先录一轨再导出一圈', true);
  L.out = {frames: 0, t: clock(), queue: Promise.resolve(), parts: []}; let id;
  try { id = await api('beatOut', rate); } catch (x) { L.out = null; return toast(x.message, true); }
  const o = L.out; o.id = id; o.t = clock();
  if (round) { // long enough for every track to come round together
    const M = L.master.len, gcd = (a, b) => b ? gcd(b, a % b) : a; let n = 1; for (const t of on) { const k = Math.round(t.len / M); n = n * k / gcd(n, k); }
    o.frames = Math.min(n, Math.floor(rate * 300 / M)) * M; const now = e.frame(clock() + .2); e.n.tap.port.postMessage({do: 'tap', from: L.master.start + Math.ceil((now - L.master.start) / o.frames) * o.frames, frames: o.frames});
    toast('从下一圈开头录起，录完自动保存');
  } else e.n.tap.port.postMessage({do: 'tap', from: 0});
  paintLoops();
}
function onWav(m) {
  const o = L.out; if (!o) return; o.parts.push(m.wav); if (o.parts.length < 12 && !m.last) return;
  const parts = o.parts; o.parts = []; let text = ''; for (const p of parts) { const b = new Uint8Array(p.buffer); for (let i = 0; i < b.length; i += 8190) text += String.fromCharCode.apply(null, b.subarray(i, i + 8190)); }
  o.queue = o.queue.then(() => api('beatOutAdd', o.id, btoa(text), m.last)); if (!m.last) { o.queue.catch(() => {}); return; }
  L.out = null; o.queue.then(r => toast('存好了：文档 / BabeaT / ' + r.name), x => toast(x.message || '没存上', true)); paintLoops();
}

/* ---------- a session: five tracks kept on the disk ---------- */
const base64 = b => { let t = ''; for (let i = 0; i < b.length; i += 8190) t += String.fromCharCode.apply(null, b.subarray(i, i + 8190)); return btoa(t); };
async function saveSession() {
  if (L.saving) return; if (L.rec) return toast('先把这一轨录完', true); const list = L.tracks.filter(t => t.state !== 'empty'); if (!list.length) return toast('还没有录轨道，没什么可存的', true);
  L.saving = true; paintLoops(); const rate = B.engine.ctx.sampleRate, facts = list.map(t => ({i: t.i, rounds: Math.round(t.len / L.master.len), vol: t.vol, amount: {...t.amount}, play: t.state === 'play' || t.state === 'dub'})), bars = L.master.len, bpm = B.setup.bpm;
  try {
    const id = await api('sessionStart');
    for (const t of list) {
      const parts = []; let size = 0; await new Promise((ok, no) => { const late = setTimeout(() => no(new Error('声音没取出来，再试一次')), 15000); L.dump = m => { if (m.dump !== t.i) return; parts.push(m.pcm); size += m.pcm.length; if (m.last) { clearTimeout(late); ok(); } }; B.engine.loop({do: 'dump', i: t.i}); });
      if (!size) throw new Error('有一轨刚被清空了，再存一次'); const all = new Int16Array(size); let at = 0; for (const p of parts) { all.set(p, at); at += p.length; }
      const raw = new Uint8Array(all.buffer); for (let k = 0; k < raw.length; k += 1200000) await api('sessionPut', id, t.i, base64(raw.subarray(k, k + 1200000)));
    }
    const d = new Date(), two = n => String(n).padStart(2, '0'); L.kept = await api('sessionFinish', id, {name: `${d.getMonth() + 1} 月 ${d.getDate()} 日 ${two(d.getHours())}:${two(d.getMinutes())}`, rate, master: bars, bpm, tracks: facts}); toast('这一局存好了');
  } catch (e) { toast(e.message || '没存上', true); }
  L.dump = null; L.saving = false; if (B.on && B.tab === 'loop') renderBeatsRight();
}
async function openSession(id) {
  if (L.saving) return; stopEverything(); L.saving = true; paintLoops();
  try {
    const m = await api('sessionMeta', id), e = B.engine, rate = e.ctx.sampleRate, M = Math.round(m.master / m.rate * rate), ready = [];
    for (const t of m.tracks) {
      const parts = []; let size = 0; for (let k = 0; ; k++) { const r = await api('sessionRead', id, t.i, k), s = atob(r.data), b = new Uint8Array(s.length); for (let i = 0; i < s.length; i++) b[i] = s.charCodeAt(i); parts.push(b); size += b.length; if (r.last) break; }
      const all = new Uint8Array(size); let at = 0; for (const b of parts) { all.set(b, at); at += b.length; } const pcm = new Int16Array(all.buffer), n = pcm.length / 2, l = new Float32Array(n), r = new Float32Array(n); for (let i = 0; i < n; i++) { l[i] = pcm[i * 2] / 8192; r[i] = pcm[i * 2 + 1] / 8192; }
      ready.push([t, e.fit([l, r], M * t.rounds)]);
    }
    if (!B.on) throw new Error('换了模式，没打开'); B.setup.bpm = Math.max(50, Math.min(200, m.bpm)); e.setBpm(B.setup.bpm); const start = e.frame(clock() + .1);
    ready.forEach(([t, buf], k) => { readyTrack(t.i); e.loop({do: 'load', i: t.i, buf, anchor: start, master: k ? undefined : {start, len: M}, play: false}); const x = L.tracks[t.i]; resetTrack(x); setTrackVol(x, t.vol); for (const [f, v] of Object.entries(t.amount || {})) if (FX[f] && rack().some(q => q.id === f) && Number.isFinite(v)) { x.amount[f] = v; e.track(t.i).fx.set(f, v); } });
    L.last = []; toast('打开了，按键 8 全播');
  } catch (e) { toast(e.message || '打不开', true); }
  L.saving = false; if (B.on) { renderGrid(); if (B.tab === 'loop') renderBeatsRight(); const b = $('#beatBpm'); if (b) b.value = Math.round(B.setup.bpm); }
}

/* ---------- pages ---------- */
const soundName = snd => !snd ? '空着' : snd.startsWith('own:') ? (B.samples[snd.slice(4)] || {}).name || '不见了' : (SOUNDS.LIB[snd] || {}).name || '不见了';
function kitName() { const k = [...SOUNDS.KITS, ...B.setup.mine].find(x => x.id === B.setup.kit); return k ? (k.cn || k.name) : '自己搭的'; }

function renderBeats() {
  const s = B.setup;
  fill('#playL', `<div class="sp" data-splat="#FF7EB6|14|86|89|110"></div><h2 data-drip="#D8FF3E|3|20">BEATS<span class="cn" id="wayCn"></span></h2>
    <div id="ways">${Object.entries(WAYS).map(([id, w], i) => `<button data-way="${id}"><i>${i + 1}</i>${w.name}</button>`).join('')}</div>
    <div id="beatPads"></div>
    <div id="wayBox"></div>
    <div id="loopStrip">${L.tracks.map(t => `<button class="lt" data-track="${t.i}" title="轨道 ${t.i + 1}"><b>${t.i + 1}</b><em></em></button>`).join('')}<button class="lt" id="micBtn" title="麦克风"><b>麦</b><em></em></button></div>
    <div id="beatSteps">${'<i></i>'.repeat(16)}</div>
    <div class="row"><button class="btn acid sm" id="beatDemo"></button><button class="btn sm" id="beatStop" title="电脑键盘按 Esc 也行">全部停止</button><button class="btn sm lite" id="beatRec" title="把听到的存成 WAV">录下来</button><label class="tempo">速度 <input class="inp" id="beatBpm" type="number" min="50" max="200" value="${Math.round(s.bpm)}"></label><button class="btn sm lite tempo" id="beatTap">跟着点</button>
      <label>音量 <input type="range" id="beatVol" min="0" max="100" value="${s.vol}"></label></div>
    <p id="beatStatus"></p>`);
  renderGrid(); const pads = $('#beatPads');
  $('#loopStrip').onclick = e => { const b = e.target.closest('[data-track],#micBtn'); if (!b) return; if (b.id) toggleMic(); else tapTrack(+b.dataset.track); };
  $('#ways').onclick = e => { const b = e.target.closest('[data-way]'); if (b) pickWay(Object.keys(WAYS).indexOf(b.dataset.way)); }; $('#beatRec').onclick = () => startOut(false);
  pads.onpointerdown = e => { const b = e.target.closest('[data-pad]'); if (!b) return; e.preventDefault(); const i = +b.dataset.pad; padDown(i, 'mouse'); const up = () => { padUp(i); removeEventListener('pointerup', up); removeEventListener('pointercancel', up); }; addEventListener('pointerup', up); addEventListener('pointercancel', up); };
  $('#beatDemo').onclick = toggleDemo; $('#beatStop').onclick = stopEverything;
  const bpm = v => setTempo(Math.round(v));
  $('#beatBpm').onchange = e => { bpm(+e.target.value); e.target.blur(); };
  let taps = []; $('#beatTap').onclick = () => { const t = performance.now(); if (taps.length && t - taps[taps.length - 1] > 1500) taps = []; taps.push(t); taps = taps.slice(-6); if (taps.length > 2) bpm(60000 * (taps.length - 1) / (t - taps[0])); };
  $('#beatVol').oninput = e => { s.vol = +e.target.value; setVolume(); saveBeats(); }; $('#beatVol').onchange = e => e.target.blur();
  paintDemo(); paintStatus(); renderBeatsRight();
}
function renderGrid() {
  const g = $('#beatPads'); if (!g) return; const cell = (i, attr, name, more) => `<button class="bp" data-pad="${i}" ${attr}><span class="n">${i + 1}</span><span class="k">${PC_KEYS[i].toUpperCase()}</span><b>${name}</b>${more}</button>`;
  const way = WAYS[B.layer]; $('#playL').dataset.layer = B.layer; $$('#playTabs button').forEach(b => { b.hidden = !!way.tabs && !way.tabs.includes(b.dataset.b); }); g.classList.toggle('tracks', B.pick || B.layer !== 'pads'); g.classList.toggle('pick', B.pick); $('#wayCn').textContent = way.title ? way.title() : kitName();
  const box = $('#wayBox'); if (way.box) way.box(box); else box.innerHTML = '';
  if (B.pick) g.innerHTML = [...Object.values(WAYS).map(w => [w.name, w.about]), ...Array(7 - Object.keys(WAYS).length).fill(['', '']), ['全部停止', '']].map(([a, b], i) => cell(i, a ? 'data-state="pick"' : '', a, `<em>${b}</em>`)).join('');
  else if (way.cells) g.innerHTML = way.cells().map((c, i) => cell(i, `data-state="${c.state || ''}"`, esc(c.name), `<em>${esc(c.say || '')}</em>`)).join('');
  else g.innerHTML = B.layer === 'pads' ? B.setup.pads.map((p, i) => cell(i, '', esc(soundName(p.snd)), `<span class="tn">${tuneText(p.tune)}</span>`)).join('')
    : [...L.tracks.map(t => cell(t.i, `data-track="${t.i}"`, `轨道 ${t.i + 1}`, '<em></em><span class="tn"></span>')), ...['撤销', '节奏', '总开关'].map((x, k) => cell(5 + k, `data-fn="${5 + k}"`, x, '<em></em>'))].join('');
  if (B.layer === 'pads') for (const i in B.loops) light(i, true); $$('#ways button').forEach(b => b.classList.toggle('on', b.dataset.way === B.layer)); markSel(); paintLoops(); paintStatus();
}
function paintStatus() {
  const el = $('#beatStatus'); if (!el) return; const p = B.play;
  const kb = p.keys === 'all' ? WAYS[B.layer].press ? '键盘接上了。双击旋钮换玩法。' : '键盘接上了。转旋钮调效果，按一下换效果，双击换玩法。' : p.keys === 'pads' ? '键盘的八个键能打。旋钮要新固件才能直接用；现在把鼠标放在这个窗口上转它也行。' : esc(p.note || (B.busy ? '正在给键盘换键位…' : '插上 USB，键盘就能打。'));
  const how = B.pick ? '按一个键选玩法，再按一下旋钮回去。<b>键 8 全部停止。</b>' : WAYS[B.layer].how ? WAYS[B.layer].how() : L.rec && L.rec.auto ? '数完拍就开始，录满自己接上。不满意<b>按一下旋钮</b>作废。' : L.rec ? '打吧。打完<b>按一下旋钮</b>收住。' : B.layer === 'tracks' ? '点一条轨就开始录，八个键自动变回鼓垫。按住半秒松手是停，按住再转是音量，按住再按旋钮是清空。按住 8 再按旋钮，开关麦克风。' : '八个键就是八个鼓。双击旋钮换玩法。';
  el.innerHTML = `${how}<br>${kb}${B.layer === 'deck' ? '' : ' 电脑键盘：1234 QWER 是键，← → 空格是旋钮，Esc 全停。'}<br><span id="beatLate"></span>`; paintLatency();
}
function paintLatency() {
  const el = $('#beatLate'), c = B.engine && B.engine.ctx; if (!el || !c) return; const out = Math.round(((c.baseLatency || 0) + (c.outputLatency || 0)) * 1000), way = B.transit === null ? '' : `，按键传过来 ${Math.round(B.transit)} 毫秒`;
  el.textContent = out ? `出声延迟约 ${out} 毫秒${way}${out > 90 ? '。偏大，蓝牙音箱都这样，换有线的会跟手很多' : ''}` : '';
}

function renderBeatsRight() {
  const only = WAYS[B.layer].tabs; if (only && !only.includes(B.tab)) B.tab = 'pads'; $$('#playTabs button').forEach(b => b.classList.toggle('on', b.dataset.b === B.tab));
  if (B.cut) return; if (B.tab === 'pads' && WAYS[B.layer].right) return WAYS[B.layer].right(); ({pads: renderKnob, sounds: renderSoundLib, fx: renderFxLib, loop: renderMixer, mic: renderMic})[B.tab]();
}
function renderKnob() {
  fill('#playR', `<div class="fxtag" id="fxTag"></div><div id="fxAbout"></div>
    <div id="bigKnob" tabindex="-1"><svg viewBox="0 0 220 220"><path id="ringBg" d="${arc(-1, 1)}"/><path id="ring"/></svg><div class="cap" id="knobCap"><i></i></div></div><div id="fxSay"></div>
    <div class="row" id="fxChips">${rack().map((f, i) => `<button class="fxc" data-i="${i}">${FX[f.id].tag}<small>${FX[f.id].cn}</small></button>`).join('')}</div>
    <div class="row" style="justify-content:center;margin-top:12px"><button class="btn sm" id="fxClear">效果全关</button></div>
    <p class="tip">转旋钮调多少，按一下换下一个。按住一个垫子再转，调它的音高；按住垫子再按旋钮，效果全关。双击旋钮换玩法。</p>`);
  $('#fxChips').onclick = e => { const b = e.target.closest('[data-i]'); if (b) { B.cur = +b.dataset.i; paintKnob(); } };
  $('#fxClear').onclick = clearFx;
  const k = $('#bigKnob');
  k.onpointerdown = e => { k.setPointerCapture(e.pointerId); let y = e.clientY, x = e.clientX, moved = false; k.onpointermove = m => { const d = Math.trunc((y - m.clientY + m.clientX - x) / 9); if (d) { moved = true; for (let i = 0; i < Math.abs(d); i++) turn(Math.sign(d)); y = m.clientY; x = m.clientX; } }; k.onpointerup = k.onpointercancel = () => { k.onpointermove = k.onpointerup = k.onpointercancel = null; if (!moved) nextFx(); }; };
  paintKnob();
}
function arc(a, b) { const at = v => { const t = v * 135 * Math.PI / 180; return `${(110 + 98 * Math.sin(t)).toFixed(1)} ${(110 - 98 * Math.cos(t)).toFixed(1)}`; }; if (b < a) [a, b] = [b, a]; return `M${at(a)}A98 98 0 ${(b - a) * 135 > 180 ? 1 : 0} 1 ${at(b)}`; }
function paintKnob() {
  const f = rack()[B.cur]; if (!$('#fxChips')) return; if (!f) { if (WAYS[B.layer].knob) WAYS[B.layer].knob(); return; } const m = FX[f.id], v = amounts()[f.id] || 0, pos = m.two ? v : v * 2 - 1;
  if ($('#bigKnob')) {
  $('#fxTag').innerHTML = `${m.tag}<span>${m.cn}</span>`; $('#fxAbout').textContent = `${B.layer === 'tracks' ? `轨道 ${L.cur + 1}` : B.layer === 'pads' ? '鼓垫' : WAYS[B.layer].name} · ${m.about}`;
  $('#ring').setAttribute('d', arc(m.two ? 0 : -1, pos === (m.two ? 0 : -1) ? pos + .004 : pos)); $('#knobCap').style.transform = `rotate(${pos * 135}deg)`;
  }
  $('#fxSay').textContent = ($('#bigKnob') ? '' : m.cn + ' · ') + (m.say ? m.say(v) : v ? Math.round(v * 100) : '原声');
  $$('#fxChips [data-i]').forEach((b, i) => { const g = rack()[i]; b.classList.toggle('on', i === B.cur); b.classList.toggle('live', !!g && !!amounts()[g.id]); });
}

function pickKit(kit) {
  B.setup.kit = kit.id; B.setup.pads = kit.pads.map(p => ({...p})); if (loopEmpty() && !L.rec && !WAYS.easy.busy() && !WAYS.deck.busy()) B.setup.bpm = kit.bpm; for (const i in B.loops) { B.engine.end(B.loops[i]); } B.loops = {}; applySetup(); saveBeats(); renderBeats();
  if (B.demo) startRhythm(B.demo.kind);
}
function editPad(change, hear) { const p = Object.assign(B.setup.pads[B.sel], change); if (B.loops[B.sel]) { B.engine.end(B.loops[B.sel]); delete B.loops[B.sel]; } saveBeats(); renderBeats(); prepare(p.snd).then(() => { if (hear && B.on && p.snd) B.engine.hit('try', {...p, mode: 'shot'}); }); }
function renderSoundLib() {
  const s = B.setup, p = s.pads[B.sel], own = B.cat === 'OWN', cats = [...Object.entries(SOUNDS.CATS), ['OWN', '我的']];
  const list = own ? Object.entries(B.samples).map(([id, m]) => ['own:' + id, `${m.name} · ${(m.ms / 1000).toFixed(1)} 秒`]) : Object.values(SOUNDS.LIB).filter(x => x.cat === B.cat).map(x => [x.id, x.name]);
  const seg = (name, items, cur) => `<span class="mini">${items.map(([v, t]) => `<button class="${v === cur ? 'on' : ''}" data-${name}="${v}">${t}</button>`).join('')}</span>`;
  fill('#playR', `<div class="cat">整套换</div><div class="kits">${SOUNDS.KITS.map(k => `<button class="kit ${k.id === s.kit ? 'on' : ''}" data-kit="${k.id}" title="${k.about}"><b>${k.name}</b><small>${k.cn}</small></button>`).join('')}${s.mine.map(k => `<button class="kit mine ${k.id === s.kit ? 'on' : ''}" data-kit="${esc(k.id)}"><b>${esc(k.name)}</b><small>我的 <u data-drop="${esc(k.id)}">删</u></small></button>`).join('')}</div>
    <div class="row" style="margin-top:8px"><button class="act" id="kitSave">把现在这套存成我的</button><button class="act" id="kitReset">恢复推荐</button></div>
    <div class="cat" style="margin-top:14px">第 ${B.sel + 1} 个垫子</div><div class="padname">${esc(soundName(p.snd))}</div>
    <div class="row cats">${cats.map(([id, name]) => `<button class="btn sm ${id === B.cat ? 'on' : ''}" data-cat="${id}">${name}</button>`).join('')}</div>
    <div class="sheet lib">${list.map(([id, name]) => `<span class="sk ${id === p.snd ? 'on' : ''}" data-snd="${id}" role="button">${esc(name)}${own ? ` <u data-del="${id.slice(4)}" title="从电脑里删掉">×</u>` : ''}</span>`).join('')}${own ? '<button class="sk studio" id="ownAdd">＋ 选 MP3 / WAV</button>' : ''}${B.cat === 'KICK' ? '<span class="sk" data-snd="" role="button">空着</span>' : ''}</div>
    <div class="padopts"><label>怎么响</label>${seg('pmode', [['shot', '打一下'], ['hold', '按住才响'], ['loop', '循环']], p.mode)}
      <label title="同一组里只响一个，后打的切断先打的">互切</label>${seg('choke', [[0, '不切'], [1, '1 组'], [2, '2 组'], [3, '3 组']], p.choke)}
      <label>音高</label><span><input type="range" id="padTune" min="-24" max="24" value="${p.tune}"> <em id="padTuneV">${p.tune || '原调'}</em></span>
      <label>音量</label><span><input type="range" id="padVol" min="0" max="100" value="${p.vol}"></span></div><input type="file" id="ownFile" accept=".mp3,.wav,.ogg,.flac,audio/*" hidden>`);
  $('#playR').onclick = async e => {
    const t = e.target, d = (t.closest('[data-kit],[data-cat],[data-snd],[data-pmode],[data-choke]') || t).dataset;
    if (t.dataset.drop) { s.mine = s.mine.filter(k => k.id !== t.dataset.drop); saveBeats(); renderBeats(); return; }
    if (t.dataset.del) { const id = t.dataset.del, left = await attempt(() => api('beatRemove', id)); if (left) { B.samples = left; for (const q of [...s.pads, ...s.mine.flatMap(k => k.pads)]) if (q.snd === 'own:' + id) q.snd = ''; saveBeats(); renderBeats(); } return; }
    if (d.kit) { const k = [...SOUNDS.KITS, ...s.mine].find(x => x.id === d.kit); if (k) pickKit(k); }
    else if (d.cat) { B.cat = d.cat; renderBeatsRight(); }
    else if (d.snd !== undefined) editPad({snd: d.snd}, true);
    else if (d.pmode) editPad({mode: d.pmode});
    else if (d.choke !== undefined) editPad({choke: +d.choke});
  };
  $('#kitSave').onclick = e => { e.stopPropagation(); if (s.mine.length >= 12) return toast('最多存 12 套，先删一套', true); const id = 'my' + Date.now(); s.mine.push({id, name: `我的 ${s.mine.length + 1}`, bpm: s.bpm, pads: s.pads.map(q => ({...q}))}); s.kit = id; saveBeats(); renderBeats(); toast('存好了'); };
  $('#kitReset').onclick = e => { e.stopPropagation(); pickKit(SOUNDS.KITS[0]); };
  $('#padTune').oninput = e => { p.tune = +e.target.value; $('#padTuneV').textContent = p.tune || '原调'; const l = $(`#beatPads [data-pad="${B.sel}"] .tn`); if (l) l.textContent = tuneText(p.tune); if (B.loops[B.sel]) B.engine.retune(B.loops[B.sel], p.tune); saveBeats(); };
  $('#padVol').oninput = e => { p.vol = +e.target.value; saveBeats(); };
  $('#padTune').onchange = $('#padVol').onchange = e => { e.target.blur(); if (p.snd && !B.loops[B.sel]) B.engine.hit('try', {...p, mode: 'shot'}); };
  const add = $('#ownAdd'); if (add) add.onclick = e => { e.stopPropagation(); const f = $('#ownFile'); f.value = ''; f.onchange = () => { if (f.files[0]) cutOwn(f.files[0], B.sel); }; f.click(); };
}
function cutOwn(file, pad) {
  return openCut('', file, {box: '#playR', views: '', name: `第 ${pad + 1} 个垫子`, max: 30, open: () => { B.cut = true; if (!B.on) { SND.cut = null; B.cut = false; } return B.on; }, close: () => { B.cut = false; if (B.on) renderBeats(); },
    save: async (name, pcm) => { const r = await api('beatAdd', name, pcm); B.samples = r.samples; B.cut = false; B.sel = pad; editPad({snd: 'own:' + r.id}, true); }});
}

function renderMixer() {
  const s = B.setup;
  fill('#playR', `<div class="cat">录第一轨的时候</div><span class="mini" id="rhythmSeg">${[['click', '听节拍器'], ['beat', '听鼓点'], ['off', '自由打']].map(([v, t]) => `<button class="${v === s.rhythm ? 'on' : ''}" data-rhythm="${v}">${t}</button>`).join('')}</span>
    <p class="tip" style="text-align:left;margin:6px 0 14px">${s.rhythm === 'off' ? '从你打第一下录起，按旋钮的那一刻就是一圈，速度跟着你走。' : '先数一小节再录，长度自动对齐到整小节。提前一点按旋钮也行，会录到小节末。'}</p>
    <div class="mixer">${L.tracks.map(t => `<div class="mx" data-track="${t.i}"><b>${t.i + 1}</b><em></em><input type="range" min="0" max="120" value="${t.vol}" data-vol="${t.i}" aria-label="轨道 ${t.i + 1} 音量"><button class="act" data-go="${t.i}">录 / 播 / 叠</button><button class="act" data-halt="${t.i}">停</button><button class="act dim" data-wipe="${t.i}">清空</button></div>`).join('')}</div>
    <div class="row" style="margin-top:12px"><button class="btn sm" id="mxUndo">撤销 / 恢复</button><button class="btn sm" id="mxAll">全停 / 全播</button><button class="btn sm" id="mxWipe">全部清空</button></div>
    <div class="cat" style="margin-top:18px">叠上去听着总是慢半拍？往前挪一点</div><input type="range" id="mxNudge" min="0" max="120" step="5" value="${s.nudge}"> <em id="mxNudgeV">${s.nudge ? s.nudge + ' 毫秒' : '不挪'}</em>
    <div class="cat" style="margin-top:18px">存成 WAV</div><div class="row"><button class="btn sm acid" id="outLive">录现场</button><button class="btn sm" id="outRound">只存一圈</button></div>
    <p class="tip" style="text-align:left;margin:6px 0 0">「录现场」把你听到的都录下来，节拍器除外。「只存一圈」首尾能接上，适合当背景音乐。</p>
    <div class="cat" style="margin-top:14px">这一局 · 关掉窗口轨道就没了，想留着先保存</div><div class="row"><button class="btn sm acid" id="sessSave">${L.saving ? '正在存取…' : '保存这一局'}</button></div>
    <div class="songs" style="max-height:112px">${(L.kept || []).map(k => `<div class="song"><button data-open="${esc(k.id)}">${esc(k.name)}</button><em>${k.tracks} 轨 · ${Math.round(k.bpm)} 拍</em><button class="act" data-lose="${esc(k.id)}" title="从电脑里删掉">×</button></div>`).join('')}</div>`);
  if (!L.kept) { L.kept = []; api('sessions').then(k => { L.kept = k; if (B.on && B.tab === 'loop') renderBeatsRight(); }, () => {}); }
  $('#playR').onclick = e => {
    const d = e.target.dataset;
    if (d.rhythm) { s.rhythm = d.rhythm; saveBeats(); renderMixer(); } else if (d.go) tapTrack(+d.go); else if (d.halt) { if (L.rec) finishTake(); else stopTrack(+d.halt); } else if (d.wipe) clearTracks([+d.wipe]);
    else if (d.open) openSession(d.open); else if (d.lose) { if (e.target.dataset.sure) attempt(() => api('sessionRemove', d.lose)).then(k => { if (k) { L.kept = k; renderBeatsRight(); } }); else { e.target.dataset.sure = 1; e.target.textContent = '真删？'; } }
    else ({sessSave: saveSession, mxUndo: undoLast, mxAll: toggleAll, mxWipe: () => clearTracks([0, 1, 2, 3, 4]), outLive: () => startOut(false), outRound: () => startOut(true)}[e.target.id] || (() => {}))();
  };
  $$('#playR [data-vol]').forEach(r => { r.oninput = () => { setTrackVol(L.tracks[r.dataset.vol], +r.value); paintLoops(); }; r.onchange = () => r.blur(); });
  $('#mxNudge').oninput = e => { s.nudge = +e.target.value; $('#mxNudgeV').textContent = s.nudge ? s.nudge + ' 毫秒' : '不挪'; saveBeats(); }; $('#mxNudge').onchange = e => e.target.blur();
  paintLoops();
}

function renderFxLib() {
  const list = B.setup.fx;
  fill('#playR', `<div class="cat">效果库</div><p class="tip" style="text-align:left;margin:0 0 6px">打勾的会排进旋钮，按旋钮依次换。推荐的六个已经配好。</p>
    <div class="fxlib">${list.map((f, i) => { const m = FX[f.id]; return `<div class="fxrow ${f.on ? 'on' : ''}"><button class="tick" data-on="${i}" aria-label="${m.cn}"></button><div><b>${m.tag}</b> ${m.cn}<small>${m.about}</small></div>
      <div class="os">${Object.entries(m.opts).map(([k, [name, items]]) => `<label>${name} <select class="inp" data-opt="${i}|${k}">${items.map(([v, t], n) => `<option value="${n}" ${v === f.opt[k] ? 'selected' : ''}>${t}</option>`).join('')}</select></label>`).join('')}</div><button class="act" data-up="${i}" ${i ? '' : 'disabled'} title="往前排">↑</button></div>`; }).join('')}</div>
    <div class="row" style="margin-top:10px"><button class="act" id="fxReset">恢复推荐</button></div>`);
  const changed = () => { B.cur = Math.min(B.cur, rack().length - 1); applySetup(); saveBeats(); renderBeatsRight(); };
  $('#playR').onclick = e => {
    const d = e.target.dataset;
    if (d.on !== undefined) { const f = list[d.on]; if (f.on && rack().length === 1) return toast('旋钮上至少留一个', true); f.on = !f.on; changed(); }
    else if (d.up) { const i = +d.up; [list[i - 1], list[i]] = [list[i], list[i - 1]]; changed(); }
    else if (e.target.id === 'fxReset') { for (const f of list) if (B.amount[f.id]) B.engine.set(f.id, 0); B.setup.fx = freshFx(); B.amount = {}; B.cur = 0; changed(); }
  };
  $$('#playR [data-opt]').forEach(s => s.onchange = () => { const [i, k] = s.dataset.opt.split('|'), f = list[i]; f.opt[k] = FX[f.id].opts[k][1][+s.value][0]; s.blur(); applySetup(); saveBeats(); });
}

function wireBeats() {
  $$('#mode button').forEach(b => b.onclick = () => { if ((b.dataset.mode === 'play') !== B.on) setMode(!B.on); });
  $$('#playTabs button').forEach(b => b.onclick = () => { if (B.cut) { stopCut(); SND.cut = null; B.cut = false; } B.tab = b.dataset.b; renderBeatsRight(); });
  const typing = e => /^(INPUT|SELECT|TEXTAREA)$/.test(e.target.tagName) && e.target.type !== 'range';
  addEventListener('keydown', e => {
    if (!B.on || typing(e) || e.ctrlKey || e.altKey || e.metaKey) return; const i = PC_KEYS.indexOf(e.key.toLowerCase());
    if (i >= 0) { e.preventDefault(); if (!e.repeat) padDown(i, 'pc'); }
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); turn(e.key === 'ArrowRight' ? 1 : -1); }
    else if (e.key === ' ') { e.preventDefault(); if (!e.repeat) nextFx(); }
    else if (e.key === 'Escape' && !e.repeat) stopEverything();
  });
  addEventListener('keyup', e => { const i = PC_KEYS.indexOf(e.key.toLowerCase()); if (B.on && i >= 0) padUp(i); });
  addEventListener('blur', () => { for (const i of Object.keys(B.held)) if (B.held[i].from !== 'kb') padUp(+i); });
  // Older firmware: the knob still scrolls, so a scroll over the pads or the knob turns it.
  addEventListener('wheel', e => { if (!B.on || B.cut || !e.target.closest('#playL,#bigKnob')) return; e.preventDefault(); const d = e.deltaY || e.deltaX; if (d) turn(d > 0 ? 1 : -1); }, {passive: false});
}
