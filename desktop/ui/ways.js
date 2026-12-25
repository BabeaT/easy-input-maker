'use strict';
/* The ways to play, in the order the keys choose them. beats.js owns the drum
   pads and the five tracks; a way with cells() of its own is complete here:
   down/up: a key; turn: the knob, true when taken; paint: every 60 ms;
   stop: everything quiet; chain/amount: what the knob's effects work on. */
const WAYS = {
  easy: {name: '简单玩法', about: '一个键一段音乐'},
  teach: {name: '跟我打', about: '哪个亮就按哪个'},
  deck: {name: '打碟', about: '放自己的歌加花样'},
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
      const own = loopEmpty() && !WAYS.deck.busy(), bar = own ? 240 / bpm() : E.bar; on.forEach(i => phrase(i, bar)); const at = edge(), old = E.on.slice();
      on.forEach(i => leave(i, at)); setTimeout(() => old.forEach(c => { if (c) try { c.src.stop(); } catch (e) { /* over */ } }), (at - now()) * 1000 + 60);
      if (own) { E.start = at; E.bar = bar; B.setup.bpm = bpm(); B.engine.setBpm(B.setup.bpm); } E.on = Array(8).fill(null); on.forEach(i => enter(i, at));
    }
    renderGrid(); warm();
  }
  const state = i => { const c = E.on[i], t = B.engine ? now() : 0; return !c ? '' : c.until ? 'leave' : c.at > t ? 'next' : 'play'; };
  const SAY = {'': '按一下加进来', next: '下一小节进', leave: '下一小节停', play: '在放'};
  Object.assign(WAYS.easy, {
    amount: {}, chain: () => B.engine.rack('easy'), tabs: ['pads', 'fx'], busy: live, grid: () => ({start: E.start, bar: E.bar}),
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
/* ---------- 跟我打: first at your own pace, then along with a beat ---------- */
{
  /* phase: wait (the next key stays lit until it is pressed), ready (got it, start the beat),
     play (in time), again (that round did not work out), done. */
  const T = {n: 0, phase: 'wait', at: 0, round: 0, level: 0, wrong: -1, note: '', good: 0, notes: [], timer: 0, tick: 0};
  WAYS.teach.state = T;   const lesson = () => GROOVES.LESSONS[T.n], kit = () => SOUNDS.KITS.find(k => k.id === lesson().kit), steps = () => GROOVES.lessonSteps(lesson()), now = () => B.engine.ctx.currentTime;
  const WORD = i => lesson().kit === 'keys' ? ['la', 'do', 're', 'mi', 'la', 'do', 're', 'mi'][i] : ({kick: '动', snare: '打', hat: '次', shaker: '次', clap: '啪', hey: '嘿', bass: '嗡', scratch: '唰'})[kit().pads[i].snd.split('_')[0]] || '';
  const word = i => kit().pads[i].snd.endsWith('_open') || kit().pads[i].snd === 'hat_open' ? '呲' : WORD(i);
  const sound = (i, side, level = 1, at = 0) => B.engine.hit((side ? 'guide' : 'pad') + i, kit().pads[i], at, level, side);
  const first = () => steps().findIndex(k => k >= 0), later = k => { const s = steps(); do k = (k + 1) % s.length; while (s[k] < 0); return k; };
  function open(n) { halt(); Object.assign(T, {n, phase: 'wait', at: 0, round: 0, level: 0, wrong: -1, note: ''}); T.at = first(); draw(); }
  function halt() { clearInterval(T.timer); T.timer = 0; if (T.phase === 'play') { T.phase = 'ready'; T.note = ''; } if (B.engine) B.engine.hush(); }
  function draw() { if (B.on && B.layer === 'teach' && !B.pick) { renderGrid(); if (B.tab === 'pads') renderBeatsRight(); } }
  function start() {
    stopEverything(); T.phase = 'play'; const one = 30 / lesson().bpm[T.level], from = now() + .15 + one * 8, s = steps(), rounds = 32 / s.length; T.from = from; T.one = one; T.note = ''; T.good = 0;
    T.notes = []; for (let k = 0; k < 32; k++) if (s[k % s.length] >= 0) T.notes.push({key: s[k % s.length], step: k, at: from + k * one, hit: null}); T.next = 0; T.tick = -4; draw();
    T.timer = setInterval(() => {
      while (T.tick < 16 && from + T.tick * 2 * one < now() + .15) { const at = from + T.tick * 2 * one; if (at > now()) B.engine.tick(at, T.tick % 4 === 0); T.tick++; }
      while (T.next < T.notes.length && T.notes[T.next].at < now() + .15) { const m = T.notes[T.next++]; if (m.at > now()) sound(m.key, true, T.level ? .16 : .3, m.at); }
      if (now() > from + 32 * one + .1) finish(); else follow();
    }, 25);
  }
  function finish() {
    clearInterval(T.timer); T.timer = 0; const hit = T.notes.filter(m => m.hit !== null), share = hit.length / T.notes.length, lean = hit.reduce((a, m) => a + m.hit, 0) / (hit.length || 1); T.good = Math.round(share * 100);
    const say = Math.abs(lean) < .035 ? '' : lean < 0 ? '，整体抢了一点点' : '，整体慢了一点点';
    if (share < .7) { T.phase = 'again'; T.note = `打中 ${T.good}%${say}。同样的速度再来一遍就好。`; }
    else {
      B.setup.learned[lesson().id] = Math.max(B.setup.learned[lesson().id] || 0, T.level + 2); saveBeats();
      if (T.level < 2) { T.level++; T.phase = 'ready'; T.note = `打中 ${T.good}%${say}。加快一点。`; } else { T.phase = 'done'; T.note = `打中 ${T.good}%。这条你会了！`; }
    }
    draw();
  }
  // How far the song has come, and which key is due.
  const step = () => (now() - T.from) / T.one, due = () => { const t = now(); return T.notes.find(m => m.hit === null && m.at > t - Math.min(.16, T.one * .45)); };
  function press(i) {
    const el = $(`#beatPads [data-pad="${i}"]`); sound(i, false); splash(i);
    if (T.phase === 'play') {
      const t = now() - outDelay() / 1000, near = T.notes.filter(m => m.hit === null && Math.abs(m.at - t) < Math.min(.17, T.one * .6)).sort((a, b) => Math.abs(a.at - t) - Math.abs(b.at - t)), m = near.find(x => x.key === i);
      if (m) { m.hit = t - m.at; T.note = Math.abs(m.hit) < .055 ? '准！' : m.hit < 0 ? '早了一点' : '晚了一点'; if (el) el.dataset.judge = Math.abs(m.hit) < .055 ? 'good' : 'near'; } else if (near.length) T.note = `该按键 ${near[0].key + 1}`; else T.note = '再等一下';
      setTimeout(() => { if (el) delete el.dataset.judge; }, 180); follow(); return;
    }
    if (T.phase !== 'wait') return; const want = steps()[T.at];
    if (i !== want) { T.wrong = i; T.note = `这是「${soundName(kit().pads[i].snd)}」。按亮着的 <b>键 ${want + 1}</b>。`; draw(); return; }
    T.wrong = -1; T.note = ''; const to = later(T.at); if (to <= T.at) { T.round++; if (T.round >= 2) { T.phase = 'ready'; T.level = 0; T.at = first(); B.setup.learned[lesson().id] = Math.max(1, B.setup.learned[lesson().id] || 0); saveBeats(); draw(); return; } T.note = '对了，再来一遍。'; } T.at = to; draw();
  }
  function follow() { // cheap enough for every 25 ms: only what changed
    if (B.layer !== 'teach' || B.pick || T.phase !== 'play') return; const d = due(), s = step(), at = ((Math.floor(s) % steps().length) + steps().length) % steps().length, soon = d && d.at - now() < T.one * 1.05;
    $$('#beatPads .bp').forEach((el, i) => { const st = soon && d.key === i ? 'due' : ''; if (el.dataset.state !== st) el.dataset.state = st; });
    $$('#lessonStrip i').forEach((el, k) => el.classList.toggle('on', s >= 0 && k === at));
    const n = $('#lessonNote'), text = s < 0 ? `先听 ${Math.min(4, Math.ceil(-s / 2))} 下…` : T.note || '跟上！'; if (n && n.textContent !== text) n.textContent = text;
  }
  function next() { // what the big button and the knob do
    if (T.phase === 'play') { halt(); draw(); } else if (T.phase === 'ready' || T.phase === 'again') start(); else if (T.phase === 'done') open((T.n + 1) % GROOVES.LESSONS.length); else toast(`先按亮着的键 ${steps()[T.at] + 1}`);
  }
  function keep() { const l = lesson(), i = toTrack(bar => GROOVES.renderLesson(l, bar), steps().length / 8, l.bpm[2], true); if (i < 0) return; B.setup.way = 'tracks'; saveBeats(); setLayer('tracks'); toast(`放进轨道 ${i + 1} 了，在循环。按下一个键往上叠`); }
  const SPEED = ['慢', '中', '原速'];
  Object.assign(WAYS.teach, {
    tabs: ['pads'], title: () => lesson().name, busy: () => T.phase === 'play',
    cells: () => kit().pads.map((p, i) => ({name: soundName(p.snd), say: steps().includes(i) ? word(i) : '', state: T.phase === 'wait' && steps()[T.at] === i ? 'due' : T.wrong === i ? 'wrong' : steps().includes(i) ? '' : 'idle'})),
    box(el) { el.innerHTML = `<div id="lessonStrip">${steps().map((k, n) => `<i class="${k < 0 ? 'rest' : ''} ${T.phase === 'wait' && n === T.at ? 'on' : ''}"><b>${k < 0 ? '·' : k + 1}</b><small>${k < 0 ? '' : word(k)}</small></i>`).join('')}</div>`; el.onclick = null; },
    how: () => T.phase === 'wait' ? '<b>哪个键亮就按哪个。</b>不按就一直等你，慢慢来。转旋钮换一课。' : '<b>按一下旋钮</b>开始，再按一下停。屏幕上键亮的那一刻按下去。',
    right() {
      const l = lesson(), big = {wait: '', ready: `跟着音乐打 · ${SPEED[T.level]}`, play: '停下来', again: '再来一遍', done: '下一课'}[T.phase];
      const line = T.phase === 'wait' ? T.note || (T.round ? '对了，再来一遍。' : `从 <b>键 ${steps()[T.at] + 1}</b> 开始。`) : T.phase === 'ready' ? T.note || '顺序记住了！现在跟着节拍打，有很轻的示范声带着你。' : T.note;
      fill('#playR', `<div class="cat">第 ${T.n + 1} 课 · ${l.about}</div><div class="fxtag" style="text-align:left;font-size:46px;font-family:var(--hand)">${l.name}</div>
        <div id="lessonNote" class="lessonnote">${line}</div>
        <div class="row" style="margin:12px 0 18px">${big ? `<button class="btn ${T.phase === 'play' ? '' : 'acid'}" id="lessonGo">${big}</button>` : ''}${T.phase === 'wait' ? '<button class="btn sm" id="lessonHear">先听一遍</button><button class="btn sm" id="lessonSkip">直接跟音乐</button>' : '<button class="btn sm" id="lessonSlow">慢慢再认一遍</button>'}<button class="btn sm" id="lessonKeep">变成循环</button></div>
        <div class="lessons">${GROOVES.LESSONS.map((x, n) => `<button class="${n === T.n ? 'on' : ''}" data-lesson="${n}"><b>${n + 1}</b><span>${x.name}<small>${x.about}</small></span><em>${[1, 2, 3, 4].map(k => `<i class="${(B.setup.learned[x.id] || 0) >= k ? 'on' : ''}"></i>`).join('')}</em></button>`).join('')}</div>`);
      $('#playR').onclick = e => { const b = e.target.closest('[data-lesson]'), id = e.target.id; if (b) open(+b.dataset.lesson); else if (id === 'lessonGo') next(); else if (id === 'lessonSkip') { T.phase = 'ready'; T.note = ''; start(); } else if (id === 'lessonSlow') open(T.n); else if (id === 'lessonKeep') keep(); else if (id === 'lessonHear') hear(); };
    },
    down: press, press: next,
    turn(dir, held) { if (held === undefined && T.phase !== 'play') { const t = performance.now(); if (t - (T.turned || 0) > 160) { T.turned = t; open((T.n + Math.sign(dir) + GROOVES.LESSONS.length) % GROOVES.LESSONS.length); } } return true; },
    leave: halt, stop() { halt(); draw(); },
  });
  function hear() { halt(); const one = 30 / lesson().bpm[1], at = now() + .1; steps().forEach((k, n) => { if (k >= 0) { sound(k, true, .8, at + n * one); setTimeout(() => { if (B.layer === 'teach' && T.phase !== 'play') { light(k, true); setTimeout(() => light(k, false), 120); } }, (.1 + n * one) * 1000); } }); }
  T.at = first();
}
if (typeof module !== 'undefined') module.exports = WAYS;
