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
const freshSetup = () => { const k = SOUNDS.KITS[0]; return {v: 1, kit: k.id, bpm: k.bpm, vol: 85, pads: k.pads.map(p => ({...p})), fx: freshFx(), mine: []}; };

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
  return {v: 1, kit: String(raw.kit || base.kit), bpm: num(raw.bpm, 50, 200, base.bpm), vol: num(raw.vol, 0, 100, 85), pads: pads(raw.pads, base.pads), fx,
    mine: (Array.isArray(raw.mine) ? raw.mine : []).filter(m => m && m.name).slice(0, 12).map(m => ({id: String(m.id), name: String(m.name).slice(0, 20), bpm: num(m.bpm, 50, 200, 92), pads: pads(m.pads, base.pads)}))};
}

/* ---------- engine ---------- */
const WORKLET = `registerProcessor('beat-fx', class extends AudioWorkletProcessor {
  static get parameterDescriptors() { return [{name: 'crush', defaultValue: 0, minValue: 0, maxValue: 1, automationRate: 'k-rate'}]; }
  constructor() {
    super(); this.size = Math.ceil(sampleRate * 6); this.ring = [new Float32Array(this.size), new Float32Array(this.size)];
    this.mark = -1; this.next = []; this.loop = 0; this.on = 0; this.bits = 7; this.hold = [0, 0]; this.at = 0;
    this.port.onmessage = e => { const m = e.data; if (m.mark !== undefined) { this.next.push(Math.round(m.mark * sampleRate)); this.next.sort((a, b) => a - b); if (this.next.length > 64) this.next.shift(); } if (m.loop !== undefined) this.loop = Math.round(m.loop * sampleRate); if (m.bits) this.bits = m.bits; };
  }
  process(inputs, outputs, params) {
    const input = inputs[0], out = outputs[0], n = out[0].length, crush = params.crush[0], fade = 1 / (sampleRate * .004);
    const step = 1 - .93 * Math.sqrt(crush), q = 2 ** (15 - (16 - this.bits) * crush);
    for (let i = 0; i < n; i++) {
      const t = currentFrame + i, w = t % this.size;
      while (this.next.length && this.next[0] <= t) this.mark = this.next.shift();
      const start = this.mark >= 0 && t - this.mark < this.size - this.loop * 2 ? this.mark : (this.mark = t);
      this.on = Math.max(0, Math.min(1, this.on + (this.loop ? fade : -fade)));
      const len = this.loop || this.last || 1; if (this.loop) this.last = this.loop;
      const phase = (t - start) % len, edge = t - start < len ? 1 : Math.min(1, phase / 96, (len - phase) / 96), r = (start + phase) % this.size;
      this.at += step; const take = this.at >= 1; if (take) this.at -= 1;
      for (let c = 0; c < 2; c++) {
        const x = input.length ? (input[c] || input[0])[i] : 0; this.ring[c][w] = x;
        const y = this.on ? x * (1 - this.on) + this.ring[c][r] * edge * this.on : x;
        if (crush < .001) { out[c][i] = y; continue; }
        if (take) this.hold[c] = Math.round(y * q) / q;
        out[c][i] = this.hold[c];
      }
    }
    return true;
  }
});`;

class BeatEngine {
  constructor(ctx) { this.ctx = ctx; this.voices = new Set(); this.buffers = new Map(); this.amount = {}; this.opt = {}; this.bpm = 92; }

  async build() {
    const x = this.ctx, g = (v = 1) => { const n = x.createGain(); n.gain.value = v; return n; };
    const f = (type, freq, q = .7) => { const n = x.createBiquadFilter(); n.type = type; n.frequency.value = freq; n.Q.value = q; return n; };
    const url = URL.createObjectURL(new Blob([WORKLET], {type: 'text/javascript'}));
    await x.audioWorklet.addModule(url); URL.revokeObjectURL(url);
    const n = this.n = {};
    n.bus = g(); n.speed = x.createConstantSource(); n.speed.offset.value = 0; n.speed.start();
    n.lp = f('lowpass', 21000); n.hp = f('highpass', 10);
    n.hot = g(1); n.shape = x.createWaveShaper(); n.shape.curve = this.curve(v => Math.tanh(v * 1.5)); n.driveDry = g(1); n.driveWet = g(0); n.driveOut = g();
    n.work = new AudioWorkletNode(x, 'beat-fx', {outputChannelCount: [2]});
    n.phaseOut = g(); n.phaseWet = g(0); n.phaseLfo = x.createOscillator(); n.phaseLfo.start(); n.phaseBack = g(.45);
    n.pump = g(); n.pumpDepth = g(0); n.pan = x.createStereoPanner(); n.panDepth = g(0); n.panLfo = x.createOscillator(); n.panLfo.start();
    n.dry = g(); n.echoIn = g(0); n.echo = x.createDelay(4); n.echoBack = g(.5); n.echoHp = f('highpass', 180); n.echoLp = f('lowpass', 4200);
    n.spaceIn = g(0); n.space = x.createConvolver(); n.vol = g(.85); n.clip = x.createWaveShaper(); n.clip.curve = this.curve(v => Math.abs(v) < .7 ? v : Math.sign(v) * (.7 + .28 * Math.tanh((Math.abs(v) - .7) / .28)));
    n.bus.connect(n.lp).connect(n.hp); n.hp.connect(n.driveDry).connect(n.driveOut); n.hp.connect(n.hot).connect(n.shape).connect(n.driveWet).connect(n.driveOut);
    n.driveOut.connect(n.work); n.work.connect(n.phaseOut);
    let node = n.work; n.phaseStages = [];
    for (const freq of [320, 620, 1100, 2100]) { const a = f('allpass', freq, .8), d = g(freq * .6); n.phaseLfo.connect(d).connect(a.frequency); node.connect(a); node = a; n.phaseStages.push(a); }
    node.connect(n.phaseWet).connect(n.phaseOut);
    n.phaseOut.connect(n.pump).connect(n.pan); n.panLfo.connect(n.panDepth).connect(n.pan.pan); n.pumpDepth.connect(n.pump.gain);
    n.pan.connect(n.dry).connect(n.vol); n.pan.connect(n.echoIn).connect(n.echo).connect(n.echoHp).connect(n.echoLp); n.echoLp.connect(n.echoBack).connect(n.echo); n.echoLp.connect(n.vol);
    n.pan.connect(n.spaceIn).connect(n.space).connect(n.vol); n.echoLp.connect(n.spaceIn);
    n.vol.connect(n.clip).connect(x.destination);
    this.restartPump(x.currentTime);
    return this;
  }
  // The curve covers -4..4 so that loud sums bend instead of folding.
  curve(fn) { const c = new Float32Array(4097); for (let i = 0; i < c.length; i++) c[i] = fn(i / 2048 - 1); return c; }

  restartPump(when) {
    const x = this.ctx, n = this.n; if (n.pumpLfo) { try { n.pumpLfo.stop(when); } catch (e) { /* not started */ } }
    if (!this.pumpShape) { const b = this.pumpShape = x.createBuffer(1, 8000, 8000), d = b.getChannelData(0); for (let i = 0; i < 8000; i++) { const t = i / 8000; d[i] = -Math.min(1, t / .015) * (1 - Math.min(1, t / .75) ** 1.7); } }
    n.pumpLfo = x.createBufferSource(); n.pumpLfo.buffer = this.pumpShape; n.pumpLfo.loop = true; n.pumpLfo.playbackRate.value = this.bpm / 60 / (this.opt.pump ? this.opt.pump.beat : 1); n.pumpLfo.connect(n.pumpDepth); n.pumpLfo.start(when);
  }

  setBpm(bpm) { this.bpm = bpm; for (const id of ['echo', 'stutter', 'pump', 'sway']) this.option(id); }
  smooth(param, v, tau = .012) { param.setTargetAtTime(v, this.ctx.currentTime, tau); }

  option(id, opt = this.opt[id]) {
    if (!opt) return; this.opt[id] = opt; const n = this.n, beat = 60 / this.bpm;
    if (id === 'echo') { this.smooth(n.echo.delayTime, opt.beat * beat, .05); this.smooth(n.echoBack.gain, opt.fb); }
    if (id === 'space' && this.spaceSize !== opt.size) { this.spaceSize = opt.size; n.space.buffer = this.hall(opt.size); }
    if (id === 'crush') n.work.port.postMessage({bits: opt.bits});
    if (id === 'phase') this.smooth(n.phaseLfo.frequency, opt.rate);
    if (id === 'pump') n.pumpLfo.playbackRate.value = this.bpm / 60 / opt.beat;
    if (id === 'sway') this.smooth(n.panLfo.frequency, this.bpm / 60 / opt.beat);
    this.set(id, this.amount[id] || 0);
  }

  set(id, v) {
    this.amount[id] = v; const n = this.n, o = this.opt[id] || {};
    if (id === 'filter') { this.smooth(n.lp.frequency, v < 0 ? 21000 * (190 / 21000) ** (-v) : 21000); this.smooth(n.hp.frequency, v > 0 ? 10 * (5200 / 10) ** v : 10); this.smooth(n.lp.Q, v < 0 ? o.res : 0); this.smooth(n.hp.Q, v > 0 ? o.res : 0); }
    if (id === 'echo') this.smooth(n.echoIn.gain, v * .8);
    if (id === 'space') { this.smooth(n.spaceIn.gain, v * 1.1); this.smooth(n.dry.gain, 1 - v * .35); }
    if (id === 'stutter') n.work.port.postMessage({loop: v > 0 ? 60 / this.bpm * o.div / 2 ** Math.min(3, Math.floor(v * 3.999)) : 0});
    if (id === 'tape') this.smooth(n.speed.offset, v < 0 ? Math.max(-1, v) : v * o.up, .06);
    if (id === 'crush') this.smooth(n.work.parameters.get('crush'), v);
    if (id === 'drive') { this.smooth(n.hot.gain, 1 + v * o.hot); this.smooth(n.driveWet.gain, Math.min(1, v * 1.5) * (.85 - v * .35)); this.smooth(n.driveDry.gain, 1 - Math.min(1, v * 1.5)); }
    if (id === 'phase') this.smooth(n.phaseWet.gain, v);
    if (id === 'pump') this.smooth(n.pumpDepth.gain, v * .95);
    if (id === 'sway') this.smooth(n.panDepth.gain, v);
  }

  hall(seconds) {
    const x = this.ctx, b = x.createBuffer(2, Math.ceil(x.sampleRate * seconds), x.sampleRate);
    for (let c = 0; c < 2; c++) {
      const d = b.getChannelData(c); let low = 0, sum = 0;
      for (let i = 0; i < d.length; i++) { const t = i / d.length, k = .75 * (1 - t) ** 2 + .06; low += (Math.random() * 2 - 1 - low) * k; d[i] = low * Math.exp(-6.2 * t) * Math.min(1, i / (x.sampleRate * .008)); sum += d[i] * d[i]; }
      const gain = .75 / Math.sqrt(sum); for (let i = 0; i < d.length; i++) d[i] *= gain;
    }
    this.n.space.normalize = false; return b;
  }

  buffer(id, samples) { if (samples) { const b = this.ctx.createBuffer(1, samples.length, SOUNDS.SR); b.copyToChannel(samples, 0); this.buffers.set(id, b); } else if (!this.buffers.has(id) && SOUNDS.LIB[id]) this.buffer(id, SOUNDS.LIB[id].make()); return this.buffers.get(id); }

  hit(key, pad, when = 0, level = 1) {
    const x = this.ctx, at = Math.max(when, x.currentTime), buf = this.buffer(pad.snd); if (!buf) return null;
    for (const v of this.voices) if (v.key === key || pad.choke && v.choke === pad.choke) this.end(v, at, .004);
    // Real drummers never hit twice the same; a hair of variation avoids the machine-gun sound.
    const src = x.createBufferSource(), gain = x.createGain(), rate = 2 ** (pad.tune / 12), by = x.createGain();
    src.buffer = buf; src.loop = pad.mode === 'loop'; src.playbackRate.value = rate; by.gain.value = rate; this.n.speed.connect(by).connect(src.playbackRate);
    gain.gain.value = (pad.vol / 100) ** 1.6 * level * (.96 + Math.random() * .04); src.connect(gain).connect(this.n.bus);
    const v = {key, choke: pad.choke, src, gain, by, mode: pad.mode}; this.voices.add(v);
    src.onended = () => { this.voices.delete(v); gain.disconnect(); by.disconnect(); try { this.n.speed.disconnect(by); } catch (e) { /* already gone */ } };
    src.start(at); this.n.work.port.postMessage({mark: at}); return v;
  }
  retune(v, tune) { const r = 2 ** (tune / 12); this.smooth(v.src.playbackRate, r, .005); this.smooth(v.by.gain, r, .005); }
  end(v, when = 0, tau = .02) { const at = Math.max(when, this.ctx.currentTime); v.gain.gain.setTargetAtTime(0, at, tau); try { v.src.stop(at + tau * 6); } catch (e) { /* already over */ } }
  stopAll() { for (const v of this.voices) this.end(v); }
}

/* ---------- state and playing ---------- */
const B = {on: false, tab: 'pads', sel: 4, setup: null, samples: {}, play: {on: false, keys: 'off', note: ''}, engine: null, amount: {}, cur: 0, held: {}, loops: {}, cat: 'KICK', transit: null, demo: null, busy: false};
const PC_KEYS = ['1', '2', '3', '4', 'q', 'w', 'e', 'r'];
const rack = () => B.setup.fx.filter(f => f.on);
let beatsSaver = 0;
function saveBeats() { clearTimeout(beatsSaver); beatsSaver = setTimeout(() => api('beatsSave', B.setup).catch(e => toast(e.message, true)), 400); }

async function startEngine() {
  if (!B.engine) { B.engine = await new BeatEngine(new AudioContext({latencyHint: 'interactive'})).build(); }
  const ctx = B.engine.ctx; applySetup();
  // Without an output device resume() never settles; it starts by itself once there is one.
  await Promise.race([ctx.resume(), new Promise(r => setTimeout(r, 1500))]);
  if (ctx.state !== 'running') toast('没找到能出声的设备，接上耳机或音箱就有声音', true);
}
function applySetup() {
  const e = B.engine; if (!e) return; e.setBpm(B.setup.bpm); e.smooth(e.n.vol.gain, (B.setup.vol / 100) ** 1.6);
  for (const f of B.setup.fx) { if (!f.on) B.amount[f.id] = 0; e.option(f.id, f.opt); e.set(f.id, B.amount[f.id] || 0); }
  B.setup.pads.forEach(p => prepare(p.snd));
}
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
      B.amount = {}; B.cur = 0; await startEngine();
    }
    enterMode(on);
    B.play = await api('playMode', on); if (B.play.on !== on) enterMode(B.play.on);
  } catch (e) { enterMode(false); toast(e.message || '没切成', true); }
  B.busy = false; paintMode(); if (B.on) renderBeats();
}
function enterMode(on) {
  B.on = on; document.body.classList.toggle('play', on); paintMode();
  if (on) { $$('.spread').forEach(s => s.classList.toggle('on', s.id === 's-play')); renderBeats(); }
  else { stopDemo(); if (B.engine) { B.engine.stopAll(); setTimeout(() => { if (!B.on) B.engine.ctx.suspend(); }, 300); } B.held = {}; B.loops = {}; if (B.cut) { stopCut(); SND.cut = null; B.cut = false; } showTab(current); }
}
function paintMode() { $$('#mode button').forEach(b => { b.classList.toggle('on', (b.dataset.mode === 'play') === B.on); b.disabled = B.busy; }); }
// The tray or a failed switch can also change the mode.
function onPlayEvent(p) { B.play = p; if (B.busy) return; if (p.on !== B.on) { setMode(p.on); return; } if (B.on) paintStatus(); }

function padDown(i, from) {
  if (!B.on || B.held[i]) return; const pad = B.setup.pads[i], e = B.engine; if (!pad || !e) return;
  B.held[i] = {from, voice: null}; if (B.sel !== i) { B.sel = i; if (B.tab === 'sounds' && !B.cut) renderBeatsRight(); markSel(); }
  if (pad.mode === 'loop' && B.loops[i]) { e.end(B.loops[i]); delete B.loops[i]; light(i, false); return; }
  const v = e.hit('pad' + i, pad); B.held[i].voice = v; if (pad.mode === 'loop' && v) B.loops[i] = v;
  light(i, true); splash(i);
}
function padUp(i) { const h = B.held[i]; if (!h) return; delete B.held[i]; const pad = B.setup.pads[i]; if (pad.mode === 'hold' && h.voice) B.engine.end(h.voice, 0, .03); if (pad.mode !== 'loop' || !B.loops[i]) light(i, false); }
function light(i, on) { const p = $(`#beatPads [data-pad="${i}"]`); if (p) p.classList.toggle('hit', on); }
function markSel() { $$('#beatPads [data-pad]').forEach(p => p.classList.toggle('sel', +p.dataset.pad === B.sel)); }
function splash(i) {
  const p = $(`#beatPads [data-pad="${i}"]`); if (!p) return; const s = document.createElement('i'); s.className = 'splash';
  s.innerHTML = splatSVG(['#D8FF3E', '#FF7EB6', '#4DA3FF', '#FFC83D'][i % 4], 9, 130, (Math.random() * 1e6) | 0); p.appendChild(s); setTimeout(() => s.remove(), 380);
}

let lastTurn = 0;
function turn(dir) {
  if (!B.on) return; const now = performance.now(), quick = now - lastTurn < 45 ? 2 : 1; lastTurn = now;
  const held = Object.keys(B.held)[0];
  if (held !== undefined) { // a held pad borrows the knob: tune it
    const pad = B.setup.pads[held]; pad.tune = Math.max(-24, Math.min(24, pad.tune + dir)); const v = B.held[held].voice || B.loops[held]; if (v) B.engine.retune(v, pad.tune);
    saveBeats(); const t = $(`#beatPads [data-pad="${held}"] .tn`); if (t) t.textContent = tuneText(pad.tune); if (B.tab === 'sounds' && !B.cut) renderBeatsRight(); return;
  }
  const f = rack()[B.cur]; if (!f) return; const min = FX[f.id].two ? -1 : 0;
  setAmount(f.id, Math.max(min, Math.min(1, Math.round(((B.amount[f.id] || 0) + dir * quick * .05) * 20) / 20)));
}
function setAmount(id, v) { B.amount[id] = v; if (B.engine) B.engine.set(id, v); paintKnob(); }
function nextFx() { if (!B.on) return; if (Object.keys(B.held).length) return clearFx(); B.cur = (B.cur + 1) % rack().length; paintKnob(); }
function clearFx() { for (const f of B.setup.fx) { B.amount[f.id] = 0; if (B.engine) B.engine.set(f.id, 0); } paintKnob(); toast('效果全关了'); }
const tuneText = t => t ? (t > 0 ? '+' : '') + t : '';
function onPadEvent(p) {
  if (p.t) { const d = Date.now() - p.t; if (d >= 0 && d < 500) B.transit = B.transit === null ? d : B.transit * .8 + d * .2; }
  if (p.k.startsWith('pad')) { if (p.down) { padDown(+p.k[3], 'kb'); paintLatency(); } else padUp(+p.k[3]); }
  else if (p.down) p.k === 'fx_next' ? nextFx() : turn(p.k === 'fx_up' ? 1 : -1);
}

/* ---------- a beat to play over ---------- */
function toggleDemo() {
  if (B.demo) return stopDemo(); const kit = SOUNDS.KITS.find(k => k.id === B.setup.kit) || SOUNDS.KITS[0], e = B.engine;
  const d = B.demo = {step: 0, at: e.ctx.currentTime + .08, kit}; e.restartPump(d.at);
  d.timer = setInterval(() => {
    while (d.at < e.ctx.currentTime + .14) {
      const len = 15 / B.setup.bpm, late = d.step % 2 ? len * (kit.id === 'street' || kit.id === 'night' ? .16 : 0) : 0;
      for (const [i, row] of Object.entries(kit.beat)) {
        const c = row[d.step % row.length], pad = B.setup.pads[i]; if (c === '.' || !pad || pad.mode === 'loop') continue;
        const v = e.hit('pad' + i, pad, d.at + late, c === 'o' ? .45 : .9); if (v && pad.mode === 'hold') e.end(v, d.at + len * 2);
        const wait = (d.at + late - e.ctx.currentTime) * 1000; setTimeout(() => { if (B.demo === d && !B.held[i]) { light(i, true); setTimeout(() => { if (!B.held[i] && !B.loops[i]) light(i, false); }, 90); } }, wait);
      }
      const bar = d.step % 16; setTimeout(() => { if (B.demo === d) $$('#beatSteps i').forEach((s, k) => s.classList.toggle('on', k === bar)); }, (d.at - e.ctx.currentTime) * 1000);
      d.step++; d.at += len;
    }
  }, 25); paintDemo();
}
function stopDemo() { if (!B.demo) return; clearInterval(B.demo.timer); B.demo = null; $$('#beatSteps i').forEach(s => s.classList.remove('on')); paintDemo(); }
function paintDemo() { const b = $('#beatDemo'); if (b) { b.textContent = B.demo ? '停' : '放一段节奏'; b.classList.toggle('on', !!B.demo); } }

/* ---------- pages ---------- */
const soundName = snd => !snd ? '空着' : snd.startsWith('own:') ? (B.samples[snd.slice(4)] || {}).name || '不见了' : (SOUNDS.LIB[snd] || {}).name || '不见了';
function kitName() { const k = [...SOUNDS.KITS, ...B.setup.mine].find(x => x.id === B.setup.kit); return k ? (k.cn || k.name) : '自己搭的'; }

function renderBeats() {
  const s = B.setup;
  fill('#playL', `<div class="sp" data-splat="#FF7EB6|14|82|80|120"></div><h2 data-drip="#D8FF3E|3|20">BEATS<span class="cn">${esc(kitName())}</span></h2>
    <div id="beatPads">${s.pads.map((p, i) => `<button class="bp ${i === B.sel ? 'sel' : ''} ${B.loops[i] ? 'hit' : ''}" data-pad="${i}"><span class="n">${i + 1}</span><span class="k">${PC_KEYS[i].toUpperCase()}</span><b>${esc(soundName(p.snd))}</b><span class="tn">${tuneText(p.tune)}</span></button>`).join('')}</div>
    <div id="beatSteps">${'<i></i>'.repeat(16)}</div>
    <div class="row"><button class="btn acid sm" id="beatDemo"></button><label>速度 <input class="inp" id="beatBpm" type="number" min="50" max="200" value="${s.bpm}"></label><button class="btn sm lite" id="beatTap">跟着点</button>
      <label>音量 <input type="range" id="beatVol" min="0" max="100" value="${s.vol}"></label></div>
    <p id="beatStatus"></p>`);
  const pads = $('#beatPads');
  pads.onpointerdown = e => { const b = e.target.closest('[data-pad]'); if (!b) return; e.preventDefault(); const i = +b.dataset.pad; padDown(i, 'mouse'); const up = () => { padUp(i); removeEventListener('pointerup', up); removeEventListener('pointercancel', up); }; addEventListener('pointerup', up); addEventListener('pointercancel', up); };
  $('#beatDemo').onclick = toggleDemo;
  const bpm = v => { s.bpm = Math.max(50, Math.min(200, Math.round(v) || 92)); $('#beatBpm').value = s.bpm; B.engine.setBpm(s.bpm); saveBeats(); };
  $('#beatBpm').onchange = e => { bpm(+e.target.value); e.target.blur(); };
  let taps = []; $('#beatTap').onclick = () => { const t = performance.now(); if (taps.length && t - taps[taps.length - 1] > 1500) taps = []; taps.push(t); taps = taps.slice(-6); if (taps.length > 2) bpm(60000 * (taps.length - 1) / (t - taps[0])); };
  $('#beatVol').oninput = e => { s.vol = +e.target.value; B.engine.smooth(B.engine.n.vol.gain, (s.vol / 100) ** 1.6); saveBeats(); }; $('#beatVol').onchange = e => e.target.blur();
  paintDemo(); paintStatus(); renderBeatsRight();
}
function paintStatus() {
  const el = $('#beatStatus'); if (!el) return; const p = B.play;
  const kb = p.keys === 'all' ? '键盘接上了：八个键打，旋钮调效果，按一下换效果。' : p.keys === 'pads' ? '键盘的八个键能打。旋钮要新固件才能直接用；现在把鼠标放在这个窗口上转它也行。' : esc(p.note || (B.busy ? '正在给键盘换键位…' : '插上 USB，键盘就能打。'));
  el.innerHTML = `${kb}<br>没有键盘也能玩：1234 和 QWER 打，← → 转旋钮，空格换效果。<br><span id="beatLate"></span>`; paintLatency();
}
function paintLatency() {
  const el = $('#beatLate'), c = B.engine && B.engine.ctx; if (!el || !c) return; const out = Math.round(((c.baseLatency || 0) + (c.outputLatency || 0)) * 1000), way = B.transit === null ? '' : `，按键传过来 ${Math.round(B.transit)} 毫秒`;
  el.textContent = out ? `出声延迟约 ${out} 毫秒${way}${out > 90 ? '。偏大，蓝牙音箱都这样，换有线的会跟手很多' : ''}` : '';
}

function renderBeatsRight() {
  $$('#playTabs button').forEach(b => b.classList.toggle('on', b.dataset.b === B.tab));
  if (B.cut) return; ({pads: renderKnob, sounds: renderSoundLib, fx: renderFxLib})[B.tab]();
}
function renderKnob() {
  fill('#playR', `<div class="fxtag" id="fxTag"></div><div id="fxAbout"></div>
    <div id="bigKnob" tabindex="-1"><svg viewBox="0 0 220 220"><path id="ringBg" d="${arc(-1, 1)}"/><path id="ring"/></svg><div class="cap" id="knobCap"><i></i></div></div><div id="fxSay"></div>
    <div class="row" id="fxChips">${rack().map((f, i) => `<button class="fxc" data-i="${i}">${FX[f.id].tag}<small>${FX[f.id].cn}</small></button>`).join('')}</div>
    <div class="row" style="justify-content:center;margin-top:12px"><button class="btn sm" id="fxClear">效果全关</button></div>
    <p class="tip">转旋钮调多少，按一下换下一个。按住一个垫子再转，调它的音高；按住垫子再按旋钮，效果全关。</p>`);
  $('#fxChips').onclick = e => { const b = e.target.closest('[data-i]'); if (b) { B.cur = +b.dataset.i; paintKnob(); } };
  $('#fxClear').onclick = clearFx;
  const k = $('#bigKnob');
  k.onpointerdown = e => { k.setPointerCapture(e.pointerId); let y = e.clientY, x = e.clientX, moved = false; k.onpointermove = m => { const d = Math.trunc((y - m.clientY + m.clientX - x) / 9); if (d) { moved = true; for (let i = 0; i < Math.abs(d); i++) turn(Math.sign(d)); y = m.clientY; x = m.clientX; } }; k.onpointerup = k.onpointercancel = () => { k.onpointermove = k.onpointerup = k.onpointercancel = null; if (!moved) nextFx(); }; };
  paintKnob();
}
function arc(a, b) { const at = v => { const t = v * 135 * Math.PI / 180; return `${(110 + 98 * Math.sin(t)).toFixed(1)} ${(110 - 98 * Math.cos(t)).toFixed(1)}`; }; if (b < a) [a, b] = [b, a]; return `M${at(a)}A98 98 0 ${(b - a) * 135 > 180 ? 1 : 0} 1 ${at(b)}`; }
function paintKnob() {
  const f = rack()[B.cur]; if (!f || !$('#bigKnob')) return; const m = FX[f.id], v = B.amount[f.id] || 0, pos = m.two ? v : v * 2 - 1;
  $('#fxTag').innerHTML = `${m.tag}<span>${m.cn}</span>`; $('#fxAbout').textContent = m.about;
  $('#ring').setAttribute('d', arc(m.two ? 0 : -1, pos === (m.two ? 0 : -1) ? pos + .004 : pos)); $('#knobCap').style.transform = `rotate(${pos * 135}deg)`;
  $('#fxSay').textContent = m.say ? m.say(v) : v ? Math.round(v * 100) : '原声';
  $$('#fxChips [data-i]').forEach((b, i) => { const g = rack()[i]; b.classList.toggle('on', i === B.cur); b.classList.toggle('live', !!B.amount[g.id]); });
}

function pickKit(kit) {
  B.setup.kit = kit.id; B.setup.pads = kit.pads.map(p => ({...p})); B.setup.bpm = kit.bpm; for (const i in B.loops) { B.engine.end(B.loops[i]); } B.loops = {}; applySetup(); saveBeats(); renderBeats();
  if (B.demo) { stopDemo(); toggleDemo(); }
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
    else if (e.target.id === 'fxReset') { B.setup.fx = freshFx(); B.amount = {}; B.cur = 0; changed(); }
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
  });
  addEventListener('keyup', e => { const i = PC_KEYS.indexOf(e.key.toLowerCase()); if (B.on && i >= 0) padUp(i); });
  addEventListener('blur', () => { for (const i of Object.keys(B.held)) if (B.held[i].from !== 'kb') padUp(+i); });
  // Older firmware: the knob still scrolls, so a scroll over the pads or the knob turns it.
  addEventListener('wheel', e => { if (!B.on || B.cut || !e.target.closest('#playL,#bigKnob')) return; e.preventDefault(); const d = e.deltaY || e.deltaX; if (d) turn(d > 0 ? 1 : -1); }, {passive: false});
}
