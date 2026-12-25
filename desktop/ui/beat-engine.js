'use strict';
/* Sound for 娱乐模式: pads and five loops, each through its own effects, on Web Audio.

   pads  -> FxChain ----+-> mix -> volume -> soft clip -> speakers
                        +-> looper (records) -> 5 x FxChain -> fader -> mix
   mic -> gate -> looper (and to the headphones, if wanted)
   rhythm (click, or the kit's beat while looping) --------------> mix      */
const WORKLET = `registerProcessor('beat-fx', class extends AudioWorkletProcessor {
  static get parameterDescriptors() { return [{name: 'crush', defaultValue: 0, minValue: 0, maxValue: 1, automationRate: 'k-rate'}]; }
  constructor() {
    super(); this.size = Math.ceil(sampleRate * 6); this.ring = [new Float32Array(this.size), new Float32Array(this.size)];
    this.mark = -1; this.next = []; this.loop = 0; this.on = 0; this.bits = 7; this.hold = [0, 0]; this.at = 0;
    this.port.onmessage = e => { const m = e.data; if (m.mark !== undefined) { this.next.push(Math.round(m.mark * sampleRate)); this.next.sort((a, b) => a - b); if (this.next.length > 64) this.next.shift(); } if (m.loop !== undefined) this.loop = Math.round(m.loop * sampleRate); if (m.bits) this.bits = m.bits; if (m.flush) { this.mark = -1; this.next = []; this.ring.forEach(r => r.fill(0)); this.hold = [0, 0]; } };
  }
  process(inputs, outputs, params) {
    const input = inputs[0], out = outputs[0], n = out[0].length, crush = params.crush[0], fade = 1 / (sampleRate * .004);
    const step = 1 - .93 * Math.sqrt(crush), q = 2 ** (15 - (16 - this.bits) * crush);
    for (let i = 0; i < n; i++) {
      const t = currentFrame + i, w = t % this.size;
      while (this.next.length && this.next[0] <= t) this.mark = this.next.shift();
      // A slice too old to keep: take the next one where something is struck, never from silence or a fading tail.
      if (this.mark >= 0 && t - this.mark >= this.size - this.loop * 2) this.mark = -1;
      if (this.mark < 0 && input.length && Math.max(Math.abs(input[0][i]), Math.abs((input[1] || input[0])[i])) > .04) this.mark = t;
      const start = this.mark < 0 ? t : this.mark;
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


/* One rack of effects. The pads have one, and so does every track. */
class FxChain {
  constructor(host, out) {
    this.host = host; this.ctx = host.ctx; this.amount = {}; this.opt = {}; this.bpm = host.bpm; this.onTape = () => {};
    const x = this.ctx, g = (v = 1) => { const n = x.createGain(); n.gain.value = v; return n; };
    const f = (type, freq, q = .7) => { const n = x.createBiquadFilter(); n.type = type; n.frequency.value = freq; n.Q.value = q; return n; };
    const n = this.n = {}; n.bus = g();
    n.lp = f('lowpass', 21000); n.hp = f('highpass', 10);
    n.hot = g(.25); n.shape = x.createWaveShaper(); n.shape.curve = host.curve(v => Math.tanh(v * 1.5)); n.driveDry = g(1); n.driveWet = g(0); n.driveOut = g();
    n.work = new AudioWorkletNode(x, 'beat-fx', {outputChannelCount: [2]});
    n.phaseOut = g(); n.phaseWet = g(0); n.phaseLfo = x.createOscillator(); n.phaseLfo.start(); n.phaseBack = g(.45);
    n.pump = g(); n.pumpDepth = g(0); n.pan = x.createStereoPanner(); n.panDepth = g(0); n.panLfo = x.createOscillator(); n.panLfo.start();
    n.dry = g(); n.echoIn = g(0); n.echo = x.createDelay(4); n.echoBack = g(.5); n.echoHp = f('highpass', 180); n.echoLp = f('lowpass', 4200);
    n.spaceIn = g(0); n.space = new ConvolverNode(x, {buffer: host.hall(this.spaceSize = 1.8), disableNormalization: true, channelCount: 2, channelCountMode: 'explicit'}); n.out = out;
    n.bus.connect(n.lp).connect(n.hp); n.hp.connect(n.driveDry).connect(n.driveOut); n.hp.connect(n.hot).connect(n.shape).connect(n.driveWet).connect(n.driveOut);
    n.driveOut.connect(n.work); n.work.connect(n.phaseOut);
    let node = n.work; n.phaseStages = [];
    for (const freq of [320, 620, 1100, 2100]) { const a = f('allpass', freq, .8), d = g(freq * .6); n.phaseLfo.connect(d).connect(a.frequency); node.connect(a); node = a; n.phaseStages.push(a); }
    node.connect(n.phaseWet).connect(n.phaseOut);
    n.phaseOut.connect(n.pump).connect(n.pan); n.panLfo.connect(n.panDepth).connect(n.pan.pan); n.pumpDepth.connect(n.pump.gain);
    n.pan.connect(n.dry).connect(n.out); n.pan.connect(n.echoIn).connect(n.echo).connect(n.echoHp).connect(n.echoLp); n.echoLp.connect(n.echoBack).connect(n.echo); n.echoLp.connect(n.out);
    n.pan.connect(n.spaceIn).connect(n.space).connect(n.out); n.echoLp.connect(n.spaceIn);
    this.restartPump(x.currentTime);
  }
  smooth(param, v, tau = .012) { param.setTargetAtTime(v, this.ctx.currentTime, tau); }
  setBpm(bpm) { this.bpm = bpm; for (const id of ['echo', 'stutter', 'pump', 'sway']) this.option(id); }

  restartPump(when) {
    const x = this.ctx, n = this.n; if (n.pumpLfo) { try { n.pumpLfo.stop(when); } catch (e) { /* not started */ } }
    if (!this.host.pumpShape) { const b = this.host.pumpShape = x.createBuffer(1, 8000, 8000), d = b.getChannelData(0); for (let i = 0; i < 8000; i++) { const t = i / 8000; d[i] = -Math.min(1, t / .015) * (1 - Math.min(1, t / .75) ** 1.7); } }
    n.pumpLfo = x.createBufferSource(); n.pumpLfo.buffer = this.host.pumpShape; n.pumpLfo.loop = true; n.pumpLfo.playbackRate.value = this.bpm / 60 / (this.opt.pump ? this.opt.pump.beat : 1); n.pumpLfo.connect(n.pumpDepth); n.pumpLfo.start(when);
  }

  /* Forgets everything still ringing: the held slice, the echo, the room. Settings stay. */
  flush() {
    const x = this.ctx, n = this.n, echo = x.createDelay(4), space = new ConvolverNode(x, {buffer: this.host.hall(this.spaceSize), disableNormalization: true, channelCount: 2, channelCountMode: 'explicit'});
    echo.delayTime.value = this.opt.echo ? this.opt.echo.beat * 60 / this.bpm : n.echo.delayTime.value;
    for (const k of ['echoIn', 'echo', 'echoBack', 'spaceIn', 'space']) n[k].disconnect();
    n.echo = echo; n.space = space; n.echoIn.connect(echo).connect(n.echoHp); n.echoBack.connect(echo); n.spaceIn.connect(space).connect(n.out);
    n.work.port.postMessage({flush: true});
  }

  option(id, opt = this.opt[id]) {
    if (!opt) return; this.opt[id] = opt; const n = this.n, beat = 60 / this.bpm;
    if (id === 'echo') { this.smooth(n.echo.delayTime, opt.beat * beat, .05); this.smooth(n.echoBack.gain, opt.fb); }
    if (id === 'space' && this.spaceSize !== opt.size) { this.spaceSize = opt.size; n.space.normalize = false; n.space.buffer = this.host.hall(opt.size); }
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
    if (id === 'stutter') { if (v > 0 && !this.cutting && this.sliceAt) n.work.port.postMessage({mark: this.sliceAt(60 / this.bpm * o.div)}); this.cutting = v > 0; n.work.port.postMessage({loop: v > 0 ? 60 / this.bpm * o.div / 2 ** Math.min(3, Math.floor(v * 3.999)) : 0}); }
    if (id === 'tape') this.onTape(v < 0 ? Math.max(-1, v) : v * o.up);
    if (id === 'crush') this.smooth(n.work.parameters.get('crush'), v);
    if (id === 'drive') { this.smooth(n.hot.gain, (1 + v * o.hot) / 4); this.smooth(n.driveWet.gain, Math.min(1, v * 1.5) * (.85 - v * .35)); this.smooth(n.driveDry.gain, 1 - Math.min(1, v * 1.5)); }
    if (id === 'phase') this.smooth(n.phaseWet.gain, v);
    if (id === 'pump') this.smooth(n.pumpDepth.gain, v * .95);
    if (id === 'sway') this.smooth(n.panDepth.gain, v);
  }
}

class BeatEngine {
  constructor(ctx) { this.ctx = ctx; this.voices = new Set(); this.buffers = new Map(); this.halls = {}; this.racks = {}; this.bpm = 92; this.onloop = () => {}; this.onwav = () => {}; this.ondeck = () => {}; }

  async build() {
    const x = this.ctx, g = v => { const n = x.createGain(); n.gain.value = v; return n; };
    const glue = `registerProcessor('looper', class extends AudioWorkletProcessor {
      constructor() { super(); this.core = new LoopCore(sampleRate, m => this.port.postMessage(m)); this.port.onmessage = e => this.core.command(e.data); }
      process(inputs, outs) { this.core.process(currentFrame, inputs[0], inputs[1], outs, outs[0][0].length); return true; } });
    registerProcessor('deck', class extends AudioWorkletProcessor {
      constructor() { super(); this.decks = [0, 1].map(d => new DeckCore(sampleRate, m => this.port.postMessage({...m, d}))); this.port.onmessage = e => this.decks[e.data.d].command(e.data); }
      process(inputs, outs) { this.decks.forEach((d, i) => d.process(currentFrame, outs[i], outs[i][0].length)); return true; } });
    registerProcessor('tap', class extends AudioWorkletProcessor {
      constructor() { super(); this.tap = new MixTap(m => this.port.postMessage(m, [m.wav.buffer])); this.port.onmessage = e => this.tap.command(e.data); }
      process(inputs, outs) { this.tap.process(currentFrame, inputs[0], outs[0][0].length); return true; } });
    registerProcessor('gate', class extends AudioWorkletProcessor {
      constructor() { super(); this.gate = new Gate(sampleRate); this.port.onmessage = e => { this.gate.on = e.data; }; }
      process(inputs, outs) { this.gate.process(inputs[0][0], outs[0][0]); return true; } });`;
    const url = URL.createObjectURL(new Blob([WORKLET, LoopCore.toString(), MixTap.toString(), Gate.toString(), DeckCore.toString(), glue].map(s => s + '\n'), {type: 'text/javascript'}));
    await x.audioWorklet.addModule(url); URL.revokeObjectURL(url);
    const n = this.n = {}; n.mix = g(1); n.vol = g(.85); n.clip = x.createWaveShaper(); n.clip.curve = this.curve(v => Math.abs(v) < .7 ? v : Math.sign(v) * (.7 + .28 * Math.tanh((Math.abs(v) - .7) / .28)));
    n.quarter = g(.25); n.live = g(1); n.mix.connect(n.live).connect(n.vol).connect(n.quarter).connect(n.clip).connect(x.destination); n.click = g(.5); n.click.connect(x.destination); n.side = g(1); n.side.connect(n.mix);
    n.looper = new AudioWorkletNode(x, 'looper', {numberOfInputs: 2, numberOfOutputs: 5, outputChannelCount: [2, 2, 2, 2, 2], channelCount: 2, channelCountMode: 'explicit'});
    n.looper.port.onmessage = e => this.onloop(e.data);
    // Its own node: hung on the looper it would close a circle, and those are silent.
    n.tap = new AudioWorkletNode(x, 'tap', {channelCount: 2, channelCountMode: 'explicit'}); n.tap.port.onmessage = e => this.onwav(e.data); n.clip.connect(n.tap).connect(x.destination);
    n.padOut = g(1); n.padOut.connect(n.mix); n.padOut.connect(n.looper, 0, 0);
    this.pads = new FxChain(this, n.padOut); n.speed = x.createConstantSource(); n.speed.offset.value = 0; n.speed.start(); this.pads.onTape = v => this.smooth(n.speed.offset, v, .06);
    this.tracks = Array.from({length: 5}, (_, i) => { const fader = g(1); fader.connect(n.mix); return {fader, fx: null}; });
    n.gain = g(1); n.low = x.createBiquadFilter(); n.low.type = 'highpass'; n.low.frequency.value = 60;
    n.gate = new AudioWorkletNode(x, 'gate', {channelCount: 1, channelCountMode: 'explicit', outputChannelCount: [1]}); n.hear = g(0); n.meter = x.createAnalyser(); n.meter.fftSize = 2048;
    n.ear = new AudioWorkletNode(x, 'tap', {channelCount: 2, channelCountMode: 'explicit'});
    n.gain.connect(n.low).connect(n.gate); n.gate.connect(n.looper, 0, 1); n.gate.connect(n.hear).connect(n.mix); n.low.connect(n.meter); n.gate.connect(n.ear).connect(x.destination);
    return this;
  }

  async openMic(id) {
    this.closeMic(); const raw = {echoCancellation: false, noiseSuppression: false, autoGainControl: false};
    const stream = await navigator.mediaDevices.getUserMedia({audio: id ? {...raw, deviceId: {exact: id}} : raw});
    this.stream = stream; this.voice = this.ctx.createMediaStreamSource(stream); this.voice.connect(this.n.gain); return stream.getAudioTracks()[0];
  }
  closeMic() { if (this.voice) this.voice.disconnect(); if (this.stream) this.stream.getTracks().forEach(t => { t.onended = null; t.stop(); }); this.voice = this.stream = null; }
  /* When it has not been measured: what the browser says about both ways. */
  guessDelay() { const c = this.ctx, s = this.stream && this.stream.getAudioTracks()[0].getSettings(); return (c.baseLatency || 0) + (c.outputLatency || 0) + (s && s.latency || .02) + .004; }
  /* Plays five chirps and listens for them. Seconds, or null. */
  async measure() {
    const x = this.ctx, rate = x.sampleRate, tone = chirp(rate), b = x.createBuffer(1, tone.length, rate), start = x.currentTime + .3, marks = [0, 1, 2, 3, 4].map(k => .05 + k * .7), parts = [];
    b.copyToChannel(tone, 0); const g = x.createGain(); g.gain.value = .7; g.connect(x.destination); this.gateOn(false);
    const done = new Promise((ok, no) => { this.n.ear.port.onmessage = e => { parts.push(e.data.wav); if (e.data.last) ok(); }; setTimeout(() => no(new Error('麦克风没有声音进来')), 8000); });
    this.n.ear.port.postMessage({do: 'tap', from: this.frame(start), frames: this.frame(3.6)});
    for (const m of marks) { const s = x.createBufferSource(); s.buffer = b; s.connect(g); s.start((this.frame(start) + this.frame(m)) / rate); }
    try { await done; } finally { g.disconnect(); this.gateOn(this.gated); }
    const heard = new Float32Array(this.frame(3.6)); let k = 0; for (const p of parts) for (let i = 0; i < p.length; i += 2) heard[k++] = p[i] / 32768;
    return findDelay(heard, marks.map(m => this.frame(m)), rate);
  }
  gateOn(on) { this.n.gate.port.postMessage(on); }
  /* A track gets its effects when it is first used. */
  track(i) {
    const t = this.tracks[i]; if (t.fx) return t; t.fx = new FxChain(this, t.fader); t.fx.setBpm(this.bpm); for (const id in this.pads.opt) t.fx.option(id, this.pads.opt[id]);
    t.fx.onTape = v => this.loop({do: 'speed', i, to: 1 + v}); this.n.looper.connect(t.fx.n.bus, i); return t;
  }
  /* Effects for the phrases of 简单玩法 and for the song, made when first used. */
  rack(name) {
    const r = this.racks[name]; if (r) return r; const level = this.ctx.createGain(); level.connect(this.n.mix);
    const c = this.racks[name] = new FxChain(this, level); c.level = level; c.setBpm(this.bpm); for (const id in this.pads.opt) c.option(id, this.pads.opt[id]); return c;
  }
  /* Two songs: each with its low end and its fader, both through one rack. */
  decks() {
    if (this.pair) return this.pair; const x = this.ctx, node = new AudioWorkletNode(x, 'deck', {numberOfInputs: 0, numberOfOutputs: 2, outputChannelCount: [2, 2]}), bus = this.rack('deck').n.bus;
    const pair = this.pair = [0, 1].map(d => { const f = () => { const n = x.createBiquadFilter(); n.type = 'highpass'; n.frequency.value = 10; n.Q.value = .7; return n; }, a = f(), b = f(), shelf = x.createBiquadFilter(), fader = x.createGain(); shelf.type = 'lowshelf'; shelf.frequency.value = 200; node.connect(a, d).connect(b).connect(shelf).connect(fader).connect(bus); return {cut: [a, b], shelf, fader}; });
    pair.node = node; node.port.onmessage = e => this.ondeck(e.data); return pair;
  }
  deck(d, c) { this.decks().node.port.postMessage({...c, d}, c.pcm ? c.pcm.map(p => p.buffer) : []); }
  /* From deck a to the other one: loudness stays level, and only one of them has the low end. */
  cross(a, x) { [[a, Math.cos(x * Math.PI / 2), x], [1 - a, Math.sin(x * Math.PI / 2), 1 - x]].forEach(([d, g, away]) => { const p = this.decks()[d]; this.smooth(p.fader.gain, g, .02); this.smooth(p.shelf.gain, -28 * Math.max(0, Math.min(1, (away - .42) / .16)), .03); }); }
  bass(d, out) { for (const n of this.decks()[d].cut) this.smooth(n.frequency, out ? 260 : 10, out ? .02 : .006); }
  chains() { return [this.pads, ...Object.values(this.racks), ...this.tracks.map(t => t.fx).filter(Boolean)]; }
  setBpm(bpm) { this.bpm = bpm; this.chains().forEach(c => c.setBpm(bpm)); }
  option(id, opt) { this.chains().forEach(c => c.option(id, opt)); }
  set(id, v) { this.pads.set(id, v); }
  smooth(param, v, tau = .012) { param.setTargetAtTime(v, this.ctx.currentTime, tau); }
  frame(seconds) { return Math.round(seconds * this.ctx.sampleRate); }
  loop(c) { this.n.looper.port.postMessage(c, c.buf ? c.buf.map(b => b.buffer) : []); }
  tick(at, strong) { const x = this.ctx, o = x.createOscillator(), g = x.createGain(); o.frequency.value = strong ? 1900 : 1300; g.gain.setValueAtTime(strong ? .7 : .4, at); g.gain.exponentialRampToValueAtTime(.001, at + .045); o.connect(g).connect(this.n.click); o.start(at); o.stop(at + .05); }

  /* Samples at any rate, brought to exactly `frames` of ours. Smooth curve through four points. */
  fit([l, r], frames) {
    if (l.length === frames) return [l, r]; const n = l.length, step = n / frames;
    return [l, r].map(d => { const o = new Float32Array(frames); for (let k = 0; k < frames; k++) { const p = k * step, i = Math.floor(p), t = p - i, a = d[(i + n - 1) % n], b = d[i % n], c = d[(i + 1) % n], e = d[(i + 2) % n]; o[k] = b + t * .5 * (c - a + t * (2 * a - 5 * b + 4 * c - e + t * (3 * (b - c) + e - a))); } return o; });
  }

  // Covers -4..4 (the input is a quarter), so that loud sums bend instead of being cut off.
  curve(fn) { const c = new Float32Array(8193); for (let i = 0; i < c.length; i++) c[i] = fn(i / 1024 - 4); return c; }

  hall(seconds) {
    if (this.halls[seconds]) return this.halls[seconds];
    const x = this.ctx, b = x.createBuffer(2, Math.ceil(x.sampleRate * seconds), x.sampleRate);
    for (let c = 0; c < 2; c++) {
      const d = b.getChannelData(c); let low = 0, sum = 0;
      for (let i = 0; i < d.length; i++) { const t = i / d.length, k = .75 * (1 - t) ** 2 + .06; low += (Math.random() * 2 - 1 - low) * k; d[i] = low * Math.exp(-6.2 * t) * Math.min(1, i / (x.sampleRate * .008)); sum += d[i] * d[i]; }
      const gain = .75 / Math.sqrt(sum); for (let i = 0; i < d.length; i++) d[i] *= gain;
    }
    return this.halls[seconds] = b;
  }

  buffer(id, samples) { if (samples) { const b = this.ctx.createBuffer(1, samples.length, SOUNDS.SR); b.copyToChannel(samples, 0); this.buffers.set(id, b); } else if (!this.buffers.has(id) && SOUNDS.LIB[id]) this.buffer(id, SOUNDS.LIB[id].make()); return this.buffers.get(id); }

  hit(key, pad, when = 0, level = 1, side = false) {
    const x = this.ctx, at = Math.max(when, x.currentTime), buf = this.buffer(pad.snd); if (!buf) return null;
    for (const v of this.voices) if (v.side === side && (v.key === key || pad.choke && v.choke === pad.choke)) this.end(v, at, .004);
    // Real drummers never hit twice the same; a hair of variation avoids the machine-gun sound.
    const src = x.createBufferSource(), gain = x.createGain(), rate = 2 ** (pad.tune / 12), by = x.createGain();
    src.buffer = buf; src.loop = pad.mode === 'loop'; src.playbackRate.value = rate; by.gain.value = rate; this.n.speed.connect(by).connect(src.playbackRate);
    gain.gain.value = (pad.vol / 100) ** 1.6 * level * (.96 + Math.random() * .04); src.connect(gain).connect(side ? this.n.side : this.pads.n.bus);
    const v = {key, choke: pad.choke, side, src, gain, by, mode: pad.mode}; this.voices.add(v);
    src.onended = () => { this.voices.delete(v); gain.disconnect(); by.disconnect(); try { this.n.speed.disconnect(by); } catch (e) { /* already gone */ } };
    src.start(at); if (!side) this.pads.n.work.port.postMessage({mark: at}); return v;
  }
  retune(v, tune) { const r = 2 ** (tune / 12); this.smooth(v.src.playbackRate, r, .005); this.smooth(v.by.gain, r, .005); }
  end(v, when = 0, tau = .02) { const at = Math.max(when, this.ctx.currentTime); v.gain.gain.setTargetAtTime(0, at, tau); try { v.src.stop(at + tau * 6); } catch (e) { /* already over */ } }
  hush() { for (const v of this.voices) if (v.side) this.end(v, 0, .01); }
  /* Everything quiet now, tails and scheduled clicks included. What was recorded stays. */
  silence() {
    const x = this.ctx, n = this.n; this.loop({do: 'stop'}); for (const v of this.voices) this.end(v, 0, .005);
    const loud = n.click.gain.value; n.click.disconnect(); n.click = x.createGain(); n.click.gain.value = loud; n.click.connect(x.destination);
    if (this.quiet) return; const level = n.live.gain; level.cancelScheduledValues(x.currentTime); level.setTargetAtTime(0, x.currentTime, .004);
    this.quiet = setTimeout(() => { this.quiet = 0; this.chains().forEach(c => c.flush()); level.setTargetAtTime(1, x.currentTime + .01, .002); }, 120);
  }
}
