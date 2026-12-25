'use strict';
/* The ways to play, in the order the keys choose them. beats.js owns the drum
   pads and the five tracks; a way with cells() of its own is complete here:
   down/up: a key; turn: the knob, true when taken; paint: every 60 ms;
   stop: everything quiet; chain/amount: what the knob's effects work on. */
const WAYS = {
  easy: {name: '简单玩法', about: '一个键一段音乐'},
  pads: {name: '鼓机', about: '八个鼓垫随便打'},
  tracks: {name: '五轨', about: '录一段自己循环'},
};

/* ---------- 简单玩法: a key brings a phrase in on the next bar ---------- */
{
  const E = {start: 0, bar: 0, on: Array(8).fill(null), made: new Map(), hold: 0, warm: 0};
  const live = () => E.on.some(Boolean), now = () => B.engine.ctx.currentTime;
  function phrase(i, bar) {
    const key = [B.setup.style, i, bar.toFixed(6)].join(); if (E.made.has(key)) return E.made.get(key);
    const parts = GROOVES.render(B.setup.style, i, bar), b = B.engine.ctx.createBuffer(2, parts[0].length, GROOVES.SR); parts.forEach((d, c) => b.copyToChannel(d, c));
    while (E.made.size >= 16) E.made.delete(E.made.keys().next().value); E.made.set(key, b); return b;
  }
  const bpm = () => SOUNDS.KITS.find(k => k.id === B.setup.style).bpm;
  // The rest of the style is computed while nobody waits for it.
  function warm() { clearTimeout(E.warm); const g = grid(true), bar = g ? g.bar : 240 / bpm(); let i = 0; const next = () => { if (!B.on || B.layer !== 'easy' || i > 7) return; phrase(i++, bar); E.warm = setTimeout(next, 30); }; E.warm = setTimeout(next, 60); }
  function edge() { const past = (((now() - E.start) % E.bar) + E.bar) % E.bar; return past < .09 && now() > E.start ? now() + .005 : now() + E.bar - past; }
  function enter(i, at) {
    const x = B.engine.ctx, b = phrase(i, E.bar), src = x.createBufferSource(), gain = x.createGain(), into = (((at - E.start) % (4 * E.bar)) + 4 * E.bar) % (4 * E.bar); at = Math.max(at, now() + .004);
    src.buffer = b; src.loop = true; gain.gain.setValueAtTime(0, at); gain.gain.linearRampToValueAtTime(1, at + .003); src.connect(gain).connect(B.engine.rack('easy').n.bus); src.start(at, 4 * E.bar - into < 1e-6 ? 0 : into);
    E.on[i] = {src, gain, at, until: 0};
  }
  function leave(i, at) { const c = E.on[i]; c.until = at; c.gain.gain.cancelScheduledValues(at); c.gain.gain.setValueAtTime(1, at); c.gain.gain.linearRampToValueAtTime(0, at + .012); }
  function drop(i) { const c = E.on[i]; E.on[i] = null; try { c.src.stop(now() + .03); } catch (e) { /* over */ } }
  function toggle(i) {
    const c = E.on[i];
    if (c && c.until) { c.gain.gain.cancelScheduledValues(0); c.gain.gain.setValueAtTime(1, now()); c.until = 0; return; } // changed your mind
    if (c && c.at > now() + .01) { c.gain.gain.cancelScheduledValues(0); c.gain.gain.setValueAtTime(0, now()); drop(i); return; }
    if (c) return leave(i, edge());
    const first = !live(), g = first ? grid() : null;
    if (g) Object.assign(E, g); else if (first) { B.setup.bpm = bpm(); B.engine.setBpm(B.setup.bpm); E.bar = 240 / B.setup.bpm; phrase(i, E.bar); E.start = now() + .04; }
    phrase(i, E.bar); enter(i, first && !g ? E.start : edge());
  }
  function restyle(id) {
    if (B.setup.style === id) return; const on = E.on.map((c, i) => c && !c.until ? i : -1).filter(i => i >= 0); B.setup.style = id; saveBeats();
    if (on.length) {
      const own = loopEmpty() && !WAYS.easy.led(), bar = own ? 240 / bpm() : E.bar; on.forEach(i => phrase(i, bar)); const at = edge(), old = E.on.slice();
      on.forEach(i => leave(i, at)); setTimeout(() => old.forEach(c => { if (c) try { c.src.stop(); } catch (e) { /* over */ } }), (at - now()) * 1000 + 60);
      if (own) { E.start = at; E.bar = bar; B.setup.bpm = bpm(); B.engine.setBpm(B.setup.bpm); } E.on = Array(8).fill(null); on.forEach(i => enter(i, at));
    }
    renderGrid(); warm();
  }
  const state = i => { const c = E.on[i], t = B.engine ? now() : 0; return !c ? '' : c.until ? 'leave' : c.at > t ? 'next' : 'play'; };
  const SAY = {'': '按一下加进来', next: '下一小节进', leave: '下一小节停', play: '在放'};
  Object.assign(WAYS.easy, {
    amount: {}, chain: () => B.engine.rack('easy'), tabs: ['pads', 'fx'], busy: live, grid: () => ({start: E.start, bar: E.bar}), led: () => false,
    title: () => SOUNDS.KITS.find(k => k.id === B.setup.style).cn,
    cells: () => GROOVES.PARTS.map((name, i) => ({name, state: state(i), say: SAY[state(i)]})),
    how: () => '<b>一个键是一段音乐。</b>按一下加进来，再按一下拿掉，它会自己对上拍子。按住任意键一秒，全部停止。',
    box(el) {
      el.innerHTML = `<div class="stylebox"><div class="kits">${SOUNDS.KITS.map(k => `<button class="kit ${k.id === B.setup.style ? 'on' : ''}" data-style="${k.id}" title="${k.about}"><b>${k.name}</b><small>${k.cn}</small></button>`).join('')}</div></div>`;
      el.onclick = e => { const b = e.target.closest('[data-style]'); if (b && B.layer === 'easy') restyle(b.dataset.style); }; warm();
    },
    down(i) { toggle(i); clearTimeout(E.hold); E.hold = setTimeout(() => { if (B.held[i]) stopEverything(); }, 1000); this.paint(); },
    up() { clearTimeout(E.hold); },
    stop() { clearTimeout(E.hold); E.on.forEach((c, i) => { if (c) { c.gain.gain.cancelScheduledValues(0); c.gain.gain.setTargetAtTime(0, now(), .004); drop(i); } }); },
    paint() {
      E.on.forEach((c, i) => { if (c && c.until && now() > c.until + .03) drop(i); });
      $$('#beatPads .bp').forEach((el, i) => { const s = state(i); if (el.dataset.state !== s) { el.dataset.state = s; el.querySelector('em').textContent = SAY[s]; } });
    },
  });
  setInterval(() => { if (B.on && B.layer !== 'easy' && live()) E.on.forEach((c, i) => { if (c && c.until && now() > c.until + .03) drop(i); }); }, 200);
}
if (typeof module !== 'undefined') module.exports = WAYS;
