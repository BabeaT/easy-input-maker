'use strict';
/* BabeaT Studio BLACKBOOK UI. Talks to the Python core through QWebChannel. */
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const S = {settings: null, flows: {}, editPrompt: '', today: {stats: {}, entries: []}, meeting: {}, engine: {state: 'loading'},
  kb: {usb: 0, read: false, keys: null, platform: null, busy: false}, devices: {mics: [], cables: []}, catalog: null, version: ''};
const TAG = {raw: 'RAW', clean: 'CLEAN', bars: 'BARS', remix: 'REMIX', dm: 'DM', edit: 'EDIT'};
const WEEK = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
const FACTORY_KEYS = ['开麦（出厂 · 右 Win）', '回车', '开麦（出厂 · 右 Alt）', '退格', '全选', '复制', '粘贴', '撤销']
  .map((label, i) => ({index: i, label, kind: i === 0 || i === 2 ? 'voice' : 'native'}));
let studio = null, seq = 0, current = 'today';
const pending = {};

function api(method, ...args) {
  return new Promise((res, rej) => {
    if (!studio && window.previewApi) return window.previewApi(method, args).then(res, rej);
    if (!studio) return rej(new Error('还没连上后端'));
    const id = 'r' + (++seq);
    pending[id] = {res, rej};
    studio.call(id, method, JSON.stringify(args));
  });
}
function toast(msg, err) {
  const t = $('#toast');
  t.textContent = msg; t.className = 'toast on' + (err ? ' err' : '');
  clearTimeout(t._h); t._h = setTimeout(() => t.className = 'toast', 2800);
}
async function attempt(fn, okMsg) {
  try { const r = await fn(); if (okMsg) toast(okMsg); return r; }
  catch (e) { toast(e.message || String(e), true); return undefined; }
}
async function setS(key, value, okMsg) {
  const r = await attempt(() => api('setSetting', key, value), okMsg);
  if (r) S.settings = r;
  return r;
}

/* ---------- graffiti decorations (same as prototype) ---------- */
function rng(a) { return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; }; }
function splatSVG(c, n, size, seed) {
  const r = rng(seed); let h = `<circle cx="50" cy="50" r="${13 + r() * 7}" fill="${c}"/>`;
  for (let i = 0; i < n; i++) {
    const a = r() * Math.PI * 2, d = 12 + r() * 36, rad = .7 + r() * (i < 5 ? 5.5 : 2.4);
    if (i < 6) h += `<line x1="50" y1="50" x2="${50 + Math.cos(a) * d * .85}" y2="${50 + Math.sin(a) * d * .85}" stroke="${c}" stroke-width="${1.2 + r() * 2.6}" stroke-linecap="round"/>`;
    h += `<circle cx="${50 + Math.cos(a) * d}" cy="${50 + Math.sin(a) * d}" r="${rad}" fill="${c}"/>`;
  }
  return `<svg viewBox="0 0 100 100" width="${size}" height="${size}" style="overflow:visible">${h}</svg>`;
}
function decorate(root) {
  root.querySelectorAll('[data-splat]:not([data-done])').forEach((el, i) => {
    el.dataset.done = 1; const [c, n, x, y, s] = el.dataset.splat.split('|');
    const d = document.createElement('div'); d.className = 'splat'; d.style.left = x + '%'; d.style.top = y + '%';
    d.innerHTML = splatSVG(c, +n, +s, i * 97 + 13); el.appendChild(d);
  });
  root.querySelectorAll('[data-drip]:not([data-done])').forEach((el, k) => {
    el.dataset.done = 1; const [c, n, max] = el.dataset.drip.split('|'); const r = rng(k * 31 + 7);
    if (getComputedStyle(el).position === 'static') el.style.position = 'relative';
    for (let i = 0; i < +n; i++) {
      const s = document.createElement('span'); s.className = 'dr'; const w = 3 + r() * 4;
      s.style.cssText = `--c:${c};--w:${w.toFixed(1)}px;--h:${(8 + r() * (+max)).toFixed(0)}px;left:${(6 + r() * 84).toFixed(1)}%;animation-delay:${(r() * 1.1).toFixed(2)}s`;
      el.appendChild(s);
    }
  });
}
const h2 = (en, cn) => `<h2 data-drip="#111|3|20">${en}<span class="cn">${cn}</span></h2>`;
const fmtDur = s => { s = Math.round(s || 0); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
function fill(id, html) { const el = $(id); el.innerHTML = html; decorate(el); }

/* ---------- tabs ---------- */
function showTab(t) {
  if (t === 'prep') return PREP.open();  // a page inside RULES
  current = t;
  if (B.on) return;
  $$('#tabs button').forEach(b => b.classList.toggle('on', b.dataset.t === t));
  $$('.spread').forEach(s => s.classList.toggle('on', s.id === 's-' + t));
  (RENDER[t] || (() => {}))();
}
$$('#tabs button').forEach(b => b.onclick = () => showTab(b.dataset.t));

/* ---------- top bar ---------- */
function renderTop() {
  const e = S.engine.state;
  $('#engDot').className = e === 'ready' ? '' : e === 'error' ? 'off' : 'off';
  $('#engTxt').textContent = e === 'ready' ? 'ENGINE READY' : e === 'error' ? 'ENGINE ✗' : 'ENGINE LOADING…';
  $('#usbDot').className = S.kb.usb ? '' : 'off';
  const link = S.kb.link;
  if (!S.kb.usb && link === 'ready') $('#usbDot').className = '';
  $('#usbTxt').textContent = S.kb.usb ? 'USB' : link === 'ready' ? '蓝牙麦 ✓' : link === 'connecting' ? '蓝牙连接中…' : 'USB —';
  const bat = S.kb.battery || {};
  $('#batBox').hidden = bat.percent == null;
  $('#batDot').className = bat.low ? 'off' : '';
  $('#batTxt').textContent = `电量 ${bat.percent}%`;
  $('#liveDot').className = S.meeting.on ? '' : 'off';
  $('#liveTop').textContent = S.meeting.on ? (S.meeting.muted ? 'LIVE MUTED' : 'LIVE ON') : 'LIVE OFF';
}

/* ---------- shared pieces ---------- */
function flowClass(flow) { return flow === 'bars' ? 'BARS' : flow === 'clean' ? 'CLEAN' : 'RAW'; }
function entryHTML(e) {
  const cut = e.status === 'cancel';
  const note = e.status === 'copied' ? ' · 已复制，没贴进去' : e.status === 'failed' ? ' · 没贴上' : e.status === 'recovered' ? ' · 意外退出后找回' : '';
  const opts = Object.entries(S.flows).map(([id, f]) => `<option value="${id}">${f.tag} ${f.name}</option>`).join('');
  return `<div class="entry" data-id="${e.id}"><span class="tm">${esc(e.time)}</span>
    <div class="meta"><span class="tag ${cut ? 'CUT' : flowClass(e.flow)}">${cut ? 'CUT' : (TAG[e.flow] || 'RAW')}</span>
      <span>${esc(e.app || '—')} · ${fmtDur(e.duration)}${note}</span>
      <button class="cas" ${e.audio ? `data-play="${e.id}"` : 'disabled title="录音已消磁（只保留 1 天）"'}>${e.audio ? 'PLAY' : '消磁'}</button></div>
    <div class="txt">${esc(e.text || e.raw || '')}</div>
    <div class="actions"><button class="act" data-copy="${e.id}">复制</button>
      <button class="act" data-paste="${e.id}" title="贴到打开本子之前的那个窗口">贴到光标处</button>
      <button class="act" data-term title="先在上面的文字里选中一个词">选中的词加进词库</button>
      <select class="act" data-rewrite="${e.id}"><option value="">换笔法重写…</option>${opts}</select>
      ${e.audio ? `<button class="act" data-retx="${e.id}">重新转写</button><button class="act" data-lang="${e.id}">语言对比</button>` : ''}
      <button class="act dim" data-del="${e.id}">删除</button></div></div>`;
}
function deviceHTML(keys, sel) {
  const caps = keys.map((key, i) => {
    const draft = PADS.drafts[i];
    const k = draft || key;
    return `<button class="capk ${k.kind === 'voice' ? 'voice' : k.kind === 'studio' ? 'studio' : ''} ${i === sel ? 'sel' : ''} ${draft ? 'changed' : ''}" data-k="${i}"><span class="draft"></span><span class="face"><span class="n">PAD ${i + 1}</span><span class="a">${esc(k.label)}</span></span></button>`;
  }).join('');
  return `<div class="hw-tray">${caps}</div><div class="hw-knob ${sel === -1 ? 'sel' : ''}" data-knob></div><div class="hw-leds"><i></i><i></i><i></i><i></i><i></i></div><div class="hw-mic"></div>`;
}
function liveKeys() { return S.kb.keys || FACTORY_KEYS; }

// Clicking a button clears the selection, so remember it on the way down.
let picked = '';
document.addEventListener('mousedown', ev => { if (ev.target.closest('[data-term]')) { picked = String(getSelection()).trim(); ev.preventDefault(); } });
const LANGS = {auto: '自动', zh: '普通话', yue: '粤语', en: '英语', ja: '日语', ko: '韩语'};
document.addEventListener('click', async ev => {
  const t = ev.target;
  if (t.closest('#goPrep')) return PREP.open();
  if (t.closest('#reloadEngine')) { const r = await attempt(() => api('reloadEngine')); if (r) { S.engine = r; renderTop(); RENDER[current](); } return; }
  const ps = t.closest('[data-paste]');
  if (ps) { await attempt(() => api('pasteEntry', +ps.dataset.paste)); return; }
  if (t.closest('[data-term]')) {
    if (!picked) return toast('先用鼠标选中文字里的一个词', true);
    if (picked.length > 40 || picked.includes('\n')) return toast('选短一点，一次加一个词', true);
    const r = await attempt(() => api('addTerm', picked), `「${picked}」进词库了，以后都这样写`);
    if (r) S.settings = r;
    return;
  }
  const lg = t.closest('[data-lang]');
  if (lg) {
    lg.textContent = '对比中…'; lg.disabled = true;
    const r = await attempt(() => api('compareLanguage', +lg.dataset.lang));
    lg.textContent = '语言对比'; lg.disabled = false;
    if (r) {
      const box = lg.closest('.entry'); box.querySelectorAll('.langs').forEach(x => x.remove());
      const d = document.createElement('div'); d.className = 'langs';
      d.innerHTML = r.map(x => `<div class="row"><button class="btn sm ${x.language === S.settings.asr_language ? 'fill' : ''}" data-uselang="${x.language}">${LANGS[x.language]}</button><span>${esc(x.text) || '（没听出来）'}</span></div>`).join('')
        + '<small>点左边的按钮，以后就固定用这个语言识别。</small>';
      box.appendChild(d);
    }
    return;
  }
  const ul = t.closest('[data-uselang]');
  if (ul) { if (await setS('asr_language', ul.dataset.uselang, `识别语言 → ${LANGS[ul.dataset.uselang]}`)) $$('[data-uselang]').forEach(b => b.classList.toggle('fill', b.dataset.uselang === ul.dataset.uselang)); return; }
  const play = t.closest('[data-play]');
  if (play) {
    if (play.classList.contains('on')) { await attempt(() => api('stopPlay')); play.classList.remove('on'); play.textContent = 'PLAY'; return; }
    $$('[data-play].on').forEach(x => { x.classList.remove('on'); x.textContent = 'PLAY'; });
    if (await attempt(() => api('play', +play.dataset.play))) { play.classList.add('on'); play.textContent = 'STOP'; }
    return;
  }
  const cp = t.closest('[data-copy]');
  if (cp) { await attempt(() => api('copy', +cp.dataset.copy), '已复制，去哪儿 Ctrl+V 都行'); return; }
  const rt = t.closest('[data-retx]');
  if (rt) {
    rt.textContent = '转写中…';
    const r = await attempt(() => api('retranscribe', +rt.dataset.retx), '重新转写好了（原文已更新）');
    rt.textContent = '重新转写'; if (r) refreshToday();
    return;
  }
  const del = t.closest('[data-del]');
  if (del) {
    if (!del.dataset.armed) { del.dataset.armed = 1; del.textContent = '再点一次删除'; setTimeout(() => { delete del.dataset.armed; del.textContent = '删除'; }, 2500); return; }
    if (await attempt(() => api('delete', +del.dataset.del), '删掉了')) { refreshToday(); if (current === 'tapes') TAPES.load(); }
  }
});
document.addEventListener('change', async ev => {
  const sel = ev.target.closest('[data-rewrite]');
  if (!sel || !sel.value) return;
  const id = +sel.dataset.rewrite, flow = sel.value;
  sel.disabled = true;
  const r = await attempt(() => api('rewrite', id, flow));
  sel.disabled = false; sel.value = '';
  if (r) {
    const box = sel.closest('.entry').querySelector('.txt'); box.textContent = r.text;
    toast(r.warn || `用 ${TAG[flow]} 重写好了`, !!r.warn);
  }
});

/* ---------- TODAY ---------- */
async function refreshToday() {
  const t = await attempt(() => api('today'));
  if (t) { S.today = t; if (current === 'today') renderToday(); }
}
function renderToday() {
  const t = S.today, st = t.stats || {}, d = new Date();
  const list = (t.entries || []).map(entryHTML).join('') ||
    `<p class="empty">今天还没开麦。按住键盘的 KEY1（出厂就是右 Win）或电脑键盘的右 Alt，说一句试试 →</p>`;
  fill('#todayL', `<div class="h-date"><span class="d">${d.getMonth() + 1}.${String(d.getDate()).padStart(2, '0')}</span><span class="w">${WEEK[d.getDay()].toLowerCase()}</span><span class="t">今天</span></div>
    <p class="sub">今天说了 <span class="hl">${(st.chars || 0).toLocaleString()} 个字</span>，${st.count || 0} 段。 <span class="gtag" style="font-size:22px;color:var(--rec);display:inline-block;transform:rotate(-4deg)">keep it real</span></p>
    ${list}`);
  const warns = [];
  if (S.engine.state === 'error') warns.push(S.engine.kind === 'missing'
    ? '这台电脑上还没有语音模型，装好才能出字。约 300 MB，断了会接着下。<br><button class="btn sm fill" id="goPrep" style="margin-top:4px">去下载</button>'
    : `模型文件在，但没加载成功：${esc(S.engine.msg)}<br><button class="btn sm fill" id="reloadEngine" style="margin-top:4px">重新加载</button> <button class="btn sm" id="goPrep" style="margin-top:4px">去装机检查</button>`);
  if (S.settings && !S.settings.ai_key) warns.push(`还没填 DeepSeek Key，长一点的 CLEAN 和 BARS 会先贴原话。<br><button class="btn sm fill" data-go="flow" style="margin-top:4px">去 FLOW 填 Key</button>`);
  if (S.kb.platform === 'macos') warns.push(`键盘还在 <b>macOS 模式</b>，复制粘贴会变成 Win 组合键。<br><button class="btn sm fill" data-go="pads" style="margin-top:4px">去 PADS 改成 Windows</button>`);
  const eng = S.engine.state === 'ready' ? '引擎醒着 ✓' : S.engine.state === 'error' ? '引擎没起来 ✗' : '引擎热身中…';
  fill('#todayR', `<div class="sp" data-splat="#D8FF3E|14|92|86|120"></div><div class="sp" data-splat="#111|9|8|96|60"></div>
    ${warns.map(w => `<div class="redbox" style="margin-bottom:14px">⚠ ${w}</div>`).join('')}
    <div style="display:flex;gap:22px;align-items:flex-start">
      <div class="polaroid" style="transform:rotate(-3deg)"><div class="gaff" style="left:20px;transform:rotate(-14deg)"></div><div class="hw" style="zoom:.46" id="hwToday">${deviceHTML(liveKeys(), -2)}</div><div class="cap">HOLD PAD 1 · 按住说</div></div>
      <div class="sticky" style="transform:rotate(3deg);width:190px;margin-top:10px"><b>状态</b><br>${eng}<br>${S.kb.usb ? '键盘在 USB 上 ✓' : '键盘没插 USB'}<br>会议麦克风 ${S.meeting.on ? 'ON AIR' : 'OFF'}<br>DeepSeek ${S.settings && S.settings.ai_key ? '✓' : '没 Key'}</div>
    </div>
    <div style="display:flex;gap:28px;margin-top:26px;align-items:flex-end">
      <div><div class="big">${st.minutes || 0}<small>MIN</small></div><div style="font:15px var(--hand);color:var(--ink-2)">今天少打了 ${st.minutes || 0} 分钟字</div></div>
      <div style="transform:rotate(-4deg)"><div class="big wet" style="color:var(--rec)">${st.streak || 0}<small>DAYS</small></div><div style="font:15px var(--hand);color:var(--ink-2)">连续开麦 ${st.streak || 0} 天</div></div>
      <div><div class="big">${st.latency_ms != null ? (st.latency_ms / 1000).toFixed(2) : '—'}<small>S</small></div><div style="font:15px var(--hand);color:var(--ink-2)">松开到上屏（平均）</div></div>
    </div>
    <p style="margin:22px 0 0;transform:rotate(-2.5deg)"><span class="gtag" style="font-size:26px">tip:</span> <span class="brush" style="font-size:28px;color:var(--rec)">点一下 PAD 1，一口气说完一整篇 →</span></p>`);
  $('#hwToday').onclick = () => showTab('pads');
}
document.addEventListener('click', ev => { const g = ev.target.closest('[data-go]'); if (g) showTab(g.dataset.go); });

/* ---------- TAPES ---------- */
const TAPES = {
  y: new Date().getFullYear(), m: new Date().getMonth() + 1, day: new Date().getDate(), q: '', days: [], list: [],
  async load() {
    this.days = (await attempt(() => api('month', this.y, this.m))) || [];
    const day = `${this.y}-${String(this.m).padStart(2, '0')}-${String(this.day).padStart(2, '0')}`;
    this.list = (await attempt(() => api('history', this.q ? null : day, this.q || null))) || [];
    this.render();
  },
  render() {
    const first = (new Date(this.y, this.m - 1, 1).getDay() + 6) % 7, n = new Date(this.y, this.m, 0).getDate();
    const now = new Date(), isNow = now.getFullYear() === this.y && now.getMonth() + 1 === this.m;
    let cal = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'].map(x => `<div class="h">${x}</div>`).join('');
    for (let i = 0; i < first; i++) cal += '<div class="d empty"></div>';
    for (let d = 1; d <= n; d++) cal += `<div class="d ${this.days.includes(d) ? 'has' : ''} ${isNow && d === now.getDate() ? 'today' : ''} ${d === this.day && !this.q ? 'sel' : ''}" data-day="${d}">${d}</div>`;
    const months = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
    fill('#tapesL', `<div class="sp" data-splat="#D8FF3E|12|88|90|110"></div>${h2('TAPES', '往日')}
      <p class="sub">文字一直留着；录音（磁带）只留 1 天，过期就消磁。</p>
      <div class="row" style="margin-top:6px"><span class="cal nav" data-mon="-1">‹</span><span style="font:400 22px var(--display);letter-spacing:1px">${months[this.m - 1]} ${this.y}</span><span class="cal nav" data-mon="1">›</span></div>
      <div class="cal" id="cal">${cal}</div>
      <div class="row" style="margin-top:12px"><span>⌕</span><input class="inp" id="tapeQ" placeholder="找一句话…" value="${esc(this.q)}" style="flex:1"></div>`);
    const title = this.q ? `“${esc(this.q)}”` : `${this.m}.${String(this.day).padStart(2, '0')}`;
    fill('#tapesR', `<div class="h-date"><span class="d" style="font-size:44px">${title}</span>
        ${!this.q && this.list.length ? '<span class="row" style="margin-left:auto"><button class="btn sm" data-exp="md">导出 Markdown</button><button class="btn sm" data-exp="docx">导出 Word</button></span>' : ''}</div>
      ${this.list.map(entryHTML).join('') || '<p class="empty">这天没开麦。</p>'}`);
    $('#cal').onclick = e => { const d = e.target.closest('[data-day]'); if (d) { this.day = +d.dataset.day; this.q = ''; this.load(); } };
    $$('#tapesR [data-exp]').forEach(b => b.onclick = async () => {
      const r = await attempt(() => api('exportDay', `${this.y}-${String(this.m).padStart(2, '0')}-${String(this.day).padStart(2, '0')}`, b.dataset.exp));
      if (r) toast(`存到「文档 / BabeaT / ${r.name}」了`);
    });
    $$('#tapesL [data-mon]').forEach(b => b.onclick = () => {
      this.m += +b.dataset.mon; if (this.m < 1) { this.m = 12; this.y--; } if (this.m > 12) { this.m = 1; this.y++; }
      this.day = 1; this.load();
    });
    $('#tapeQ').onkeydown = e => { if (e.key === 'Enter') { this.q = e.target.value.trim(); this.load(); } };
  },
};

/* ---------- FLOW ---------- */
const FLOWV = {sel: null, test: null, page: 'pens'};
function renderFlow() {
  if (FLOWV.page === 'steps') return renderSteps();
  const st = S.settings || {}, sel = FLOWV.sel || st.default_flow || 'clean';
  FLOWV.sel = sel;
  const items = Object.entries(S.flows).map(([id, f]) => `<button class="flow ${id === sel ? 'on' : ''}" data-f="${id}"><span class="nm">${f.tag}</span><span class="ds"><b>${f.name}${id === st.default_flow ? ' · KEY1 默认' : ''}${id === 'bars' ? ' · PAD 2' : ''}</b><br>${f.desc}</span></button>`).join('')
    + `<button class="flow ${sel === 'edit' ? 'on' : ''}" data-f="edit"><span class="nm">EDIT</span><span class="ds"><b>AI 改选中 · PAD 3</b><br>先选中文字，按住说怎么改</span></button>`;
  fill('#flowL', `${h2('FLOW', '笔法')}${flowSeg('pens')}<p class="sub">说完之后用哪支笔改。RAW 全在本地；CLEAN 的短句也在本地；其他交给 DeepSeek，边改边出字。8 秒没有新字，或者你按 Esc，就直接贴原话。录音时转旋钮换笔法；贴完 1 分钟内再转，就换成另一版。</p><div class="flows" id="flows">${items}</div>`);
  const meta = S.flows[sel], isEdit = sel === 'edit';
  const prompt = (st.prompts || {})[sel] || (isEdit ? S.editPrompt : meta && meta.prompt) || '';
  const test = FLOWV.test && FLOWV.test.flow === sel ? FLOWV.test : null;
  const out = test ? (sel === 'bars' ? '<ol class="bars">' + test.text.split('\n').map(l => `<li>${esc(l)}</li>`).join('') + '</ol>' : `<div class="edit">${esc(test.text)}</div>`) : '';
  fill('#flowR', `<div class="sp" data-splat="#FF3B2F|12|94|92|90"></div>
    <div class="row"><span class="tag ${flowClass(sel)}" style="font-size:16px">${isEdit ? 'EDIT' : meta.tag}</span><span style="font:20px var(--hand)">${isEdit ? 'AI 改选中' : meta.name}</span>
      ${!isEdit && sel !== st.default_flow ? `<button class="btn sm fill" id="mkDefault">设为 KEY1 默认</button>` : ''}</div>
    ${sel === 'clean' ? `<div class="row" style="margin-top:8px"><span style="font:15px var(--hand)">多短的话不用 AI</span><select class="inp" id="localSel">${[[0, '都交给 AI'], [15, '15 字以内'], [30, '30 字以内'], [60, '60 字以内'], [120, '120 字以内']].map(([v, l]) => `<option value="${v}" ${+st.local_max_chars === v ? 'selected' : ''}>${l}</option>`).join('')}</select><span style="font:12px var(--ui);color:var(--ink-3)">改过下面的提示词后，每句都会交给 AI</span></div>` : ''}
    ${sel === 'raw' ? '<p class="sub">RAW 不联网：只划掉句首的「嗯、呃、那个，就是，」这类口头禅，句子中间的词保持不动。</p>' :
      `<div style="font:400 14px var(--display);letter-spacing:1px;color:var(--ink-3);margin-top:12px">提示词 · {{voice}} = 你说的话${isEdit ? ' · {{selection}} = 选中的文字' : ''}</div>
       <textarea class="inp" id="promptBox">${esc(prompt)}</textarea>
       <div class="row" style="margin-top:6px"><button class="btn sm fill" id="savePrompt">保存提示词</button><button class="btn sm" id="resetPrompt">恢复默认</button></div>`}
    ${isEdit ? '' : `<div class="row" style="margin-top:14px"><button class="btn sm" id="tryFlow">用最近一条试一下</button></div>`}
    ${test ? `<div style="font:400 14px var(--display);letter-spacing:1px;color:var(--ink-3);margin-top:10px">你说的</div><div class="edit">${esc(test.raw)}</div>
      <div style="font:400 14px var(--display);letter-spacing:1px;color:var(--ink-3);margin-top:10px">出来的${test.warn ? ' · ' + esc(test.warn) : ''}</div><div style="padding-left:44px">${out}</div>` : ''}
    <div class="card" style="margin-top:20px;background:#fff">
      <div class="row"><span class="tag RAW">DEEPSEEK</span><span style="font:15px var(--hand)">${st.ai_key ? 'Key 已保存在 Windows 凭据管理器 ✓' : '还没填 Key'}</span></div>
      <div class="row" style="margin-top:8px"><input class="inp" id="keyBox" type="password" placeholder="sk-…（只存本机）" style="flex:1"><button class="btn sm fill" id="saveKey">保存 Key</button></div>
      <div class="row" style="margin-top:8px"><input class="inp" id="urlBox" value="${esc(st.ai_url || '')}" style="flex:2"><input class="inp" id="modelBox" value="${esc(st.ai_model || '')}" style="flex:1"><button class="btn sm" id="saveAi">保存</button></div>
    </div>`);
  wireFlowSeg();
  $('#flows').onclick = e => { const b = e.target.closest('[data-f]'); if (b) { FLOWV.sel = b.dataset.f; renderFlow(); } };
  const on = (id, fn) => { const el = $(id); if (el) el.onclick = fn; };
  const ls = $('#localSel'); if (ls) ls.onchange = () => setS('local_max_chars', +ls.value, '改好了');
  on('#mkDefault', async () => { if (await setS('default_flow', sel, `KEY1 默认笔法 → ${meta.tag}`)) renderFlow(); });
  on('#savePrompt', async () => { const p = Object.assign({}, st.prompts || {}, {[sel]: $('#promptBox').value}); if (await setS('prompts', p, '提示词存好了')) renderFlow(); });
  on('#resetPrompt', async () => { const p = Object.assign({}, st.prompts || {}); delete p[sel]; if (await setS('prompts', p, '恢复默认提示词')) renderFlow(); });
  on('#tryFlow', async () => { $('#tryFlow').textContent = '改稿中…'; const r = await attempt(() => api('testFlow', sel)); if (r) { FLOWV.test = Object.assign({flow: sel}, r); } renderFlow(); });
  on('#saveKey', async () => { const v = $('#keyBox').value.trim(); if (!v) return toast('Key 是空的', true); const r = await attempt(() => api('setApiKey', v), 'Key 存好了'); if (r) { S.settings = r; renderFlow(); } });
  on('#saveAi', async () => { if (await setS('ai_url', $('#urlBox').value.trim())) { if (await setS('ai_model', $('#modelBox').value.trim(), '接口设置存好了')) renderFlow(); } });
}

/* ---------- PADS ---------- */
const PADS = {sel: 0, drafts: {}, pending: false, error: '', view: 'keys'};
const SLEEPS = [[5, '5 分钟'], [15, '15 分钟'], [30, '30 分钟'], [60, '1 小时'], [120, '2 小时'], [0, '不休眠']];

function sleepHTML(busy) {
  if (!S.kb.read) return '';
  const cur = PADS.drafts.sleep ? PADS.drafts.sleep.action : S.kb.sleep;
  const known = SLEEPS.some(([m]) => m === cur);
  const note = !S.kb.studio_fw ? '要先烧录新固件才能改，现在固定 30 分钟' : cur === 0 ? '不插线时会一直耗电，记得自己关' : '不插线、没按键盘这么久就睡；醒来要 2–4 秒重连';
  return `<div class="row" style="margin-top:10px;font:15px var(--hand)"><label for="sleepSel">多久没用就休眠</label>
    <select class="inp" id="sleepSel" ${busy || !S.kb.studio_fw ? 'disabled' : ''}>${known ? '' : `<option selected>${cur} 分钟</option>`}${SLEEPS.map(([m, name]) => `<option value="${m}" ${m === cur ? 'selected' : ''}>${name}</option>`).join('')}</select>
    <small style="font:12px var(--ui);color:var(--ink-3)">${note}</small></div>`;
}

async function padJob(method, message, ...args) {
  if (PADS.pending) return;
  PADS.pending = true;
  PADS.error = '';
  renderPads();
  try {
    S.kb = await api(method, ...args);
    if (method === 'kbSync') PADS.drafts = {};
    if (method === 'kbRead') {
      for (const [index, draft] of Object.entries(PADS.drafts)) {
        if (index === 'knob' || index === 'sleep') { if (S.kb[index] === draft.action) delete PADS.drafts[index]; continue; }
        const key = S.kb.keys[index];
        if (key && key.action === draft.action && key.param === draft.param) delete PADS.drafts[index];
      }
    }
    toast(message);
  } catch (error) {
    PADS.error = error.message || String(error);
    toast(PADS.error, true);
  } finally {
    PADS.pending = false;
    renderPads();
  }
}

function renderPads() {
  const keys = liveKeys().map(key => {
    if (S.kb.platform !== 'windows') return key;
    if (key.action === 'factory_voice') return {...key, kind: 'native', label: '键盘语音快捷键'};
    if (key.action === 'factory_edit') return {...key, kind: 'native', label: '键盘语音编辑快捷键'};
    return key;
  }), cat = S.catalog;
  const busy = PADS.pending || S.kb.busy;
  const k = PADS.sel >= 0 ? (PADS.drafts[PADS.sel] || keys[PADS.sel]) : null;
  const platform = S.kb.platform ? (S.kb.platform === 'windows' ? 'Windows 模式 ✓' : 'macOS 模式') : '模式未读取';
  fill('#padsL', `${h2('PADS', '键盘')}<p class="sub">这块键盘就是你的打击垫。先「读取键盘」，点 PAD 在右页贴动作，再 SYNC。</p>
    <div style="display:grid;place-items:center;margin:14px 0 10px"><div class="hw" id="hwPads" style="zoom:.78">${deviceHTML(keys, PADS.sel)}</div></div>
    <div class="row" style="font:14px var(--hand);color:var(--ink-2)"><span><span class="tag BARS">ACID</span> 语音（Studio 接管）</span><span><span class="tag CLEAN">BLUE</span> Studio 功能</span><span><span class="tag RAW">WHITE</span> 键盘原生</span></div>
    <div class="row" style="margin-top:12px"><button class="btn sm fill" id="kbRead" ${busy ? 'disabled' : ''}>${S.kb.read ? '重新读取' : '读取键盘（USB）'}</button>
      <span style="font:14px var(--hand);color:${S.kb.platform === 'macos' ? 'var(--rec)' : 'var(--ink-2)'}">${S.kb.usb ? 'USB ✓' : '没插 USB'} · ${platform}</span>
      ${S.kb.platform === 'macos' ? `<button class="btn sm" id="kbWin" ${busy ? 'disabled' : ''}>切换为 Windows 模式</button>` : ''}</div>
    ${sleepHTML(busy)}
    <p style="font:13px var(--ui);color:var(--ink-3);margin-top:10px">Windows 模式下，出厂语音键会发送系统组合键。八个 PAD 都可以选「开麦说话」交给 Studio。荧光和蓝色动作需要支持 F13–F24 的固件。</p>`);
  const views = `<div class="row views" role="tablist"><button class="btn sm ${PADS.view === 'keys' ? 'on' : ''}" data-view="keys">动作</button><button class="btn sm ${PADS.view === 'sound' ? 'on' : ''}" data-view="sound">声音</button></div>`;
  const wire = () => {
    $('#hwPads').onclick = e => { const c = e.target.closest('[data-k]'), knob = e.target.closest('[data-knob]'); if (!c && !knob) return; PADS.sel = c ? +c.dataset.k : -1; renderPads(); };
    $('#kbRead').onclick = () => padJob('kbRead', '读到了，原配置已备份');
    const win = $('#kbWin'); if (win) win.onclick = () => padJob('kbWindows', '已切到 Windows 模式，键盘回读一致');
    const sleep = $('#sleepSel'); if (sleep) sleep.onchange = () => {
      const minutes = +sleep.value;
      if (minutes === S.kb.sleep) delete PADS.drafts.sleep; else PADS.drafts.sleep = {action: minutes};
      PADS.view = 'keys'; renderPads();
    };
    $$('#padsR [data-view]').forEach(b => b.onclick = () => { PADS.view = b.dataset.view; renderPads(); });
  };
  if (PADS.view === 'sound') { renderSounds(views, busy); wire(); return; }
  let sheet = '';
  if (PADS.sel >= 0 && cat) {
    sheet = cat.categories.map(([name, ids]) => `<div class="cat">${name}</div><div class="row">${ids.map(id =>
        `<button class="sk ${cat.actions[id].kind === 'voice' ? 'voice' : cat.actions[id].kind === 'studio' ? 'studio' : ''} ${k && k.action === id ? 'on' : ''}" data-a="${id}" ${busy ? 'disabled' : ''}>${cat.actions[id].label}</button>`).join('')}</div>`).join('');
    if (k && (k.action === 'hotkey' || k.action === 'text')) {
      sheet += `<div class="row" style="margin-top:10px"><input class="inp" id="paramBox" style="flex:1" placeholder="${k.action === 'hotkey' ? '例如 Ctrl+Shift+A' : '一键输入的文字（单行）'}" value="${esc(k.param || '')}"><button class="btn sm fill" id="paramOk">贴上</button></div>`;
    }
  } else {
    const cur = (PADS.drafts.knob || {}).action || S.kb.knob;
    sheet = [['studio', '听写旋钮', '录音时：按一下暂停 / 继续，转动换笔法。刚贴完：转动换另一版。其他时候：按一下是回车发送（RULES 里能关），转动照常滚动页面。按住流程键时：转动选步骤，按一下换流程。', '需要新固件；Studio 没开时，旋钮不会滚动。'],
      ['scroll', '只管滚动', '出厂的样子：转动滚动页面，按一下切换横竖。', '']].map(([id, name, what, note]) =>
      `<button class="flow ${cur === id ? 'on' : ''}" data-knobset="${id}" ${busy || !S.kb.read ? 'disabled' : ''}><span class="ds"><b>${name}</b><br>${what}${note ? `<br><small>${note}</small>` : ''}</span></button>`).join('')
      + (S.kb.read ? cur === 'other' ? '<p class="empty">现在是你自己配的旋钮，选上面任意一个会替换它。</p>' : '' : '<p class="empty">先读取键盘，再选旋钮怎么用。</p>');
  }
  const n = Object.keys(PADS.drafts).length;
  fill('#padsR', `${views}<div style="font:400 13px var(--display);letter-spacing:1px;color:var(--ink-3)">${PADS.sel >= 0 ? 'PAD ' + (PADS.sel + 1) : 'KNOB'}</div>
    <div style="font:26px/1.2 var(--hand)">${k ? esc(k.label) : '旋钮'}</div>
    <div class="sheet" style="overflow:auto;flex:1;min-height:0">${sheet}</div>
    ${PADS.error ? `<p role="alert" style="color:var(--rec)">${esc(PADS.error)}</p>` : ''}
    <div class="row" style="margin-top:14px"><span style="font:14px var(--hand);color:var(--ink-2);flex:1">${busy ? '正在和键盘通信…' : n ? `改了 ${n} 处，还没同步` : S.kb.read ? '跟键盘是同步的' : '还没读取键盘'}</span>
      ${n ? `<button class="btn sm" id="padUndo" ${busy ? 'disabled' : ''}>撤销草稿</button>` : ''}
      <button class="stamp fill" id="padSync" ${n && S.kb.read && !busy ? '' : 'disabled'}>SYNC</button></div>`);
  wire();
  const pick = $('#padsR .sheet');
  pick.onclick = e => {
    const kn = e.target.closest('[data-knobset]');
    if (kn) { if (kn.dataset.knobset === S.kb.knob) delete PADS.drafts.knob; else PADS.drafts.knob = {action: kn.dataset.knobset}; renderPads(); return; }
    const b = e.target.closest('[data-a]'); if (!b || PADS.sel < 0) return;
    const id = b.dataset.a, meta = S.catalog.actions[id];
    if (id === 'hotkey' || id === 'text') { PADS.drafts[PADS.sel] = {action: id, label: meta.label, kind: 'diy', param: ''}; }
    else if (keys[PADS.sel] && keys[PADS.sel].action === id) { delete PADS.drafts[PADS.sel]; }
    else { PADS.drafts[PADS.sel] = {action: id, label: meta.label, kind: meta.kind, param: ''}; }
    renderPads();
  };
  const ok = $('#paramOk'); if (ok) { ok.disabled = busy; ok.onclick = () => { const d = PADS.drafts[PADS.sel]; if (d) { d.param = $('#paramBox').value.trim(); d.label = d.action === 'hotkey' ? d.param : '固定文字'; } renderPads(); }; }
  const undo = $('#padUndo'); if (undo) undo.onclick = () => { PADS.drafts = {}; renderPads(); };
  $('#padSync').onclick = () => {
    const drafts = {}; for (const [i, d] of Object.entries(PADS.drafts)) drafts[i] = {action: d.action, param: d.param || ''};
    return padJob('kbSync', '写好了，键盘回读一致', drafts);
  };
}

/* ---------- PADS: the keyboard's own sounds ---------- */
const SOUND_SLOTS = [['boot', '开机声', 8], ...[1, 2, 3, 4, 5, 6, 7, 8].map(n => ['key' + n, 'PAD ' + n, 2]), ['left', '旋钮左转', 2], ['right', '旋钮右转', 2], ['press', '旋钮按下', 2]];
const SND = {state: null, cut: null, error: '', loading: false};
const SND_RATE = 48000;

async function soundJob(fn, message) {
  SND.error = '';
  try { SND.state = await fn(); if (message) toast(message); }
  catch (e) { SND.error = e.message || String(e); toast(SND.error, true); const now = await attempt(() => api('sounds')); if (now) SND.state = now; }
  if (current === 'pads') renderPads();
}

function renderSounds(views, busy) {
  if (!SND.state) {
    fill('#padsR', `${views}<p class="empty">${SND.error ? esc(SND.error) : '正在读取…'}</p>`);
    if (!SND.loading && !SND.error) { SND.loading = true; api('sounds').then(s => { SND.state = s; }, e => { SND.error = e.message; }).finally(() => { SND.loading = false; if (current === 'pads') renderPads(); }); }
    return;
  }
  if (SND.cut) return renderCut(views);
  const st = SND.state, job = st.job, lock = busy || job ? 'disabled' : '';
  const picked = PADS.sel >= 0 ? 'key' + (PADS.sel + 1) : '';
  const rows = SOUND_SLOTS.map(([id, name, max]) => {
    const s = st.slots[id], boot = id === 'boot';
    const has = boot ? st.boot !== 'off' : !!s;
    const what = boot && st.boot === 'factory' ? '出厂的声音' : boot && st.boot === 'off' ? '关掉了' : s ? `${esc(s.name)} · ${(s.ms / 1000).toFixed(2)} 秒` : '没有声音';
    return `<div class="snd ${id === picked ? 'on' : ''}"><b>${name}</b><span class="nm ${has ? '' : 'none'}" title="${s ? esc(s.name) : ''}">${what}</span>
      ${has ? `<button class="act" data-hear="${id}">试听</button>` : ''}<button class="act" data-pick="${id}" ${lock}>${s || boot ? '换' : '选声音'}</button>
      ${boot && st.boot !== 'factory' ? `<button class="act dim" data-boot="factory" ${lock}>用出厂的</button>` : ''}${has ? `<button class="act dim" ${boot ? 'data-boot="off"' : `data-clear="${id}"`} ${lock}>${boot ? '关掉' : '去掉'}</button>` : ''}</div>`;
  }).join('');
  const old = st.keys && S.kb.read && S.kb.studio_fw === false;
  fill('#padsR', `${views}<div style="font:26px/1.2 var(--hand)">键盘自己的声音</div>
    <p style="font:13px/1.5 var(--ui);color:var(--ink-2);margin:4px 0 0">从键盘上的小喇叭放。每次写入会换掉键盘里的整套声音，包括用别的软件写进去的；键盘里原来的声音读不出来。开麦的键，声音会在麦克风打开时停下。</p>
    <div class="sheet snds">${rows}</div>
    ${old ? '<p style="font:13px var(--ui);color:var(--rec);margin:8px 0 0">键盘还是旧固件：开机声会响，按键和旋钮的声音要烧录新固件才会响。</p>' : ''}
    ${st.problem || SND.error ? `<p role="alert" style="color:var(--rec);margin:8px 0 0">${esc(st.problem || SND.error)}</p>` : ''}
    <div class="row" style="margin-top:12px"><span style="font:14px var(--hand);color:var(--ink-2);flex:1" id="sndNote">${job ? soundNote(job) : `用了 ${Math.ceil(st.used / 1024)} / ${st.max / 1024} KB · ${st.pending ? '还没写进键盘' : '和上次写进键盘的一样'}`}</span>
      ${job ? '<button class="btn sm" id="sndStop">取消</button>' : `<button class="stamp fill" id="sndWrite" ${lock || st.problem || !S.kb.usb ? 'disabled' : ''}>${S.kb.usb ? '写进键盘' : '先插 USB'}</button>`}</div>
    <input type="file" id="sndFile" accept=".mp3,.wav,.ogg,.flac,audio/*" hidden>`);
  const box = $('#padsR .snds');
  box.onclick = e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.hear) attempt(() => api('soundPlay', b.dataset.hear));
    else if (b.dataset.boot) soundJob(() => api('soundBoot', b.dataset.boot));
    else if (b.dataset.clear) soundJob(() => api('soundClear', b.dataset.clear));
    else if (b.dataset.pick) { const f = $('#sndFile'); f.value = ''; f.onchange = () => { if (f.files[0]) openCut(b.dataset.pick, f.files[0]); }; f.click(); }
  };
  const write = $('#sndWrite'); if (write) write.onclick = () => { SND.state.job = {done: 0, total: 1}; renderPads(); soundJob(() => api('soundWrite'), '写进键盘了，回读一致'); };
  const stop = $('#sndStop'); if (stop) stop.onclick = () => { stop.disabled = true; attempt(() => api('soundCancel')); };
}
function soundNote(job) { return `正在写 ${Math.floor(100 * job.done / Math.max(1, job.total))}%，先别拔线；写的时候按键照常能用`; }

/* use: where the editor is shown and what happens to the result (娱乐模式 brings its own). */
async function openCut(slot, file, use) {
  const [, name, max] = use ? [0, use.name, use.max] : SOUND_SLOTS.find(s => s[0] === slot);
  use = use || {box: '#padsR', open: () => current === 'pads' && !B.on, close: () => renderPads(),
    save: (title, pcm) => soundJob(async () => { const s = await api('soundPut', slot, title, pcm); SND.cut = null; return s; }, '存好了，记得写进键盘')};
  if (file.size > 60 * 1048576) return toast('文件太大了，选 60 MB 以内的', true);
  toast('正在打开…');
  try {
    // Decoding in this context also resamples to 48 kHz.
    const audio = await new OfflineAudioContext(1, 1, SND_RATE).decodeAudioData(await file.arrayBuffer());
    const mono = new Float32Array(audio.length);
    for (let c = 0; c < audio.numberOfChannels; c++) { const d = audio.getChannelData(c); for (let i = 0; i < d.length; i++) mono[i] += d[i] / audio.numberOfChannels; }
    if (mono.length < SND_RATE / 100) throw new Error('short');
    // Start at the first audible moment instead of the silence most files begin with.
    let peak = 0; for (const v of mono) peak = Math.max(peak, Math.abs(v));
    let from = peak ? mono.findIndex(v => Math.abs(v) > peak * .05) : 0;
    from = Math.max(0, Math.min(from - SND_RATE * .005, mono.length - SND_RATE / 100)) | 0;
    SND.cut = {use, name, max, peak: peak || 1, file: file.name, mono, from, len: Math.min(max * SND_RATE, mono.length - from), gain: 100};
    if (use.open()) use.box === '#padsR' ? renderPads() : renderCut('');
  } catch (e) { toast('这个文件打不开，换成 MP3 或 WAV 试试', true); }
}

function cutSamples() {
  const c = SND.cut, part = c.mono.slice(c.from, c.from + c.len);
  let peak = 0; for (const v of part) peak = Math.max(peak, Math.abs(v));
  const gain = peak ? .89 / peak * c.gain / 100 : 0, fadeIn = Math.min(96, part.length >> 2), fadeOut = Math.min(480, part.length >> 2);
  for (let i = 0; i < part.length; i++) part[i] *= gain * Math.min(1, i / fadeIn || 0, (part.length - 1 - i) / fadeOut);
  return part;
}

let cutPlayer = null;
function stopCut() { if (cutPlayer) { try { cutPlayer.stop(); } catch (e) { /* already over */ } cutPlayer = null; } }
let cutCtx = null;
function playCut() {
  stopCut();
  cutCtx = cutCtx || new AudioContext();
  const part = cutSamples(), buf = cutCtx.createBuffer(1, part.length, SND_RATE);
  buf.copyToChannel(part, 0);
  cutPlayer = cutCtx.createBufferSource(); cutPlayer.buffer = buf; cutPlayer.connect(cutCtx.destination); cutPlayer.start();
}

function drawWave(canvas, from, len, mark) {
  const c = SND.cut, w = canvas.width = canvas.clientWidth * devicePixelRatio, h = canvas.height = canvas.clientHeight * devicePixelRatio, g = canvas.getContext('2d');
  const a = (mark.from - from) / len * w, b = (mark.from + mark.len - from) / len * w;
  g.fillStyle = '#D8FF3E'; g.fillRect(a, 0, Math.max(2, b - a), h);
  g.fillStyle = '#111';
  for (let x = 0; x < w; x++) {
    const s = Math.floor(from + x / w * len), e = Math.floor(from + (x + 1) / w * len), step = Math.max(1, (e - s) >> 6);
    let top = 0; for (let i = Math.max(0, s); i <= e && i < c.mono.length; i += step) top = Math.max(top, Math.abs(c.mono[i]));
    top *= .92 / c.peak; g.fillRect(x, h / 2 - top * h / 2, 1, Math.max(1, top * h));
  }
  if (len < c.mono.length || canvas.id === 'cutNear') { g.fillRect(a - 2, 0, 4, h); g.fillRect(b - 2, 0, 4, h); }
}

function renderCut(views) {
  const c = SND.cut, total = c.mono.length, limit = c.max * SND_RATE, least = SND_RATE / 100;
  $(c.use.box).onclick = null;
  fill(c.use.box, `${views}<div style="font:26px/1.2 var(--hand)">${c.name}：剪一段</div>
    <p style="font:13px/1.5 var(--ui);color:var(--ink-2);margin:4px 0 0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(c.file)} · 全长 ${(total / SND_RATE).toFixed(1)} 秒，最多用 ${c.max} 秒</p>
    <div class="sheet"><small style="font:12px var(--ui);color:var(--ink-3)">整首：点一下跳到那里</small><canvas id="cutAll" style="width:100%;height:44px;display:block;cursor:pointer"></canvas>
      <small style="font:12px var(--ui);color:var(--ink-3)">放大：拖两边改长短，拖中间挪位置</small><canvas id="cutNear" style="width:100%;height:120px;display:block;cursor:ew-resize;touch-action:none"></canvas>
      <div class="row" style="margin-top:10px;font:14px var(--hand);align-items:center"><label>从 <input class="inp" type="number" id="cutFrom" min="0" step="0.01" style="width:84px"> 秒</label><label>长 <input class="inp" type="number" id="cutLen" min="0.01" max="${c.max}" step="0.01" style="width:76px"> 秒</label>
        <label>音量 <input type="range" id="cutGain" min="10" max="100" value="${c.gain}" style="width:110px;vertical-align:middle"></label></div></div>
    <div class="row" style="margin-top:14px"><button class="btn sm" id="cutPlay">试听这段</button><span style="flex:1"></span><button class="btn sm" id="cutNo">不要了</button><button class="stamp fill" id="cutOk">就用这段</button></div>`);
  let view = null;
  const near = () => { const len = Math.min(total, Math.max(c.len * 1.6, limit * .3)) | 0; return {len, from: Math.max(0, Math.min(total - len, c.from + c.len / 2 - len / 2)) | 0}; };
  const paint = keep => {
    c.len = Math.max(least, Math.min(limit, total, c.len)) | 0;
    c.from = Math.max(0, Math.min(total - c.len, c.from)) | 0;
    if (!keep) view = near();
    drawWave($('#cutAll'), 0, total, c); drawWave($('#cutNear'), view.from, view.len, c);
    if (document.activeElement !== $('#cutFrom')) $('#cutFrom').value = (c.from / SND_RATE).toFixed(2);
    if (document.activeElement !== $('#cutLen')) $('#cutLen').value = (c.len / SND_RATE).toFixed(2);
  };
  $('#cutAll').onclick = e => { c.from = e.offsetX / e.target.clientWidth * total; paint(); };
  const n = $('#cutNear');
  n.onpointerdown = e => {
    const at = x => view.from + x / n.clientWidth * view.len, edge = view.len / n.clientWidth * 10, p = at(e.offsetX), start = {from: c.from, len: c.len};
    const mode = Math.abs(p - c.from) < edge ? 'left' : Math.abs(p - c.from - c.len) < edge ? 'right' : 'move';
    n.setPointerCapture(e.pointerId);
    n.onpointermove = m => {
      const d = at(m.offsetX) - p, end = start.from + start.len;
      if (mode === 'left') { c.from = Math.max(0, end - limit, Math.min(end - least, start.from + d)); c.len = end - c.from; }
      else if (mode === 'right') c.len = Math.min(total - c.from, start.len + d);
      else c.from = start.from + d;
      paint(true);
    };
    n.onpointerup = n.onpointercancel = () => { n.onpointermove = n.onpointerup = n.onpointercancel = null; paint(); };
  };
  $('#cutFrom').onchange = e => { c.from = (+e.target.value || 0) * SND_RATE; e.target.blur(); paint(); };
  $('#cutLen').onchange = e => { c.len = (+e.target.value || c.max) * SND_RATE; e.target.blur(); paint(); };
  $('#cutGain').oninput = e => { c.gain = +e.target.value; };
  $('#cutPlay').onclick = playCut;
  $('#cutNo').onclick = () => { stopCut(); SND.cut = null; c.use.close(); };
  $('#cutOk').onclick = () => {
    stopCut();
    const part = cutSamples(), pcm = new Int16Array(part.length);
    for (let i = 0; i < part.length; i++) pcm[i] = Math.round(part[i] * 32767);
    const bytes = new Uint8Array(pcm.buffer); let text = '';
    for (let i = 0; i < bytes.length; i += 32768) text += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768));
    $('#cutOk').disabled = true;
    Promise.resolve(c.use.save(c.file.replace(/\.[^.]+$/, ''), btoa(text))).then(() => { if (SND.cut === c) SND.cut = null; }, e => { toast(e.message || '没存上', true); $('#cutOk').disabled = false; });
  };
  paint();
}

/* ---------- WORDS ---------- */
function parseRules(text) { return (text || '').split('\n').map(l => l.split('=>')).filter(p => p.length === 2 && p[0].trim()).map(p => [p[0].trim(), p[1].trim()]); }
function renderWords() {
  const rules = parseRules(S.settings && S.settings.rules);
  const terms = ((S.settings && S.settings.terms) || '').split('\n').filter(Boolean);
  fill('#wordsL', `${h2('WORDS', '词库')}<p class="sub">人名、产品名写在这里就行。同音的中文、大小写或空格不对的英文，会自动改成你写的样子，AI 改稿时也照着写。</p>
    <div class="terms">${terms.map((t, i) => `<span class="term">${esc(t)}<button class="act dim" data-rmterm="${i}">×</button></span>`).join('') || '<span class="empty">还没有专有名词</span>'}</div>
    <div class="row" style="margin:8px 0 18px"><input class="inp" id="termBox" placeholder="例如 DeepSeek、张姗（一次可以粘贴很多行）" style="flex:1"><button class="btn sm fill" id="termAdd">加</button></div>
    <p class="sub">听得差太远的词，直接告诉它听成什么、写成什么。</p>
    <table class="voc">${rules.map(([a, b], i) => `<tr><td>${esc(a)}</td><td>${esc(b)}</td><td class="n"><button class="act dim" data-rm="${i}">×</button></td></tr>`).join('') || '<tr><td class="empty" style="text-decoration:none">还没有词</td></tr>'}</table>
    <div class="row" style="margin-top:12px"><input class="inp" id="wFrom" placeholder="听成（例如 扣得克斯）" style="flex:1"><span>→</span><input class="inp" id="wTo" placeholder="写成（Codex）" style="flex:1"><button class="btn sm fill" id="wAdd">加</button></div>`);
  fill('#wordsR', `<div class="sp" data-splat="#FF7EB6|12|80|78|120"></div><div class="sticky" style="transform:rotate(-2deg);max-width:380px"><b>怎么用</b><br>替换在 AI 改稿之前生效，在本机完成。<br>TAPES 里选中一个词，点「选中的词加进词库」就行。<br><br>写了词库后，用 AI 笔法时，词库里的词（最多 80 个）会跟着这段话一起发给 DeepSeek。</div>`);
  const saveTerms = async list => { if (await setS('terms', list.join('\n'), '词库存好了')) renderWords(); };
  const addTerms = text => { const add = text.split(/[\n、,，]/).map(x => x.trim()).filter(Boolean); if (!add.length) return toast('先写一个词', true); saveTerms(terms.concat(add)); };
  $('#termAdd').onclick = () => addTerms($('#termBox').value);
  $('#termBox').onkeydown = e => { if (e.key === 'Enter' && !e.isComposing) addTerms(e.target.value); };
  $('#termBox').onpaste = e => { const text = e.clipboardData.getData('text'); if (text.trim().includes('\n')) { e.preventDefault(); addTerms(text); } };
  $$('#wordsL [data-rmterm]').forEach(x => x.onclick = () => saveTerms(terms.filter((_, i) => i !== +x.dataset.rmterm)));
  const save = async list => { if (await setS('rules', list.map(([a, b]) => `${a} => ${b}`).join('\n'), '词库存好了')) renderWords(); };
  $('#wAdd').onclick = () => { const a = $('#wFrom').value.trim(), b = $('#wTo').value.trim(); if (!a) return toast('先写听成什么', true); if (a.includes('=>') || b.includes('=>')) return toast('不能包含 =>', true); save(rules.concat([[a, b]])); };
  $$('#wordsL [data-rm]').forEach(x => x.onclick = () => save(rules.filter((_, i) => i !== +x.dataset.rm)));
}

/* ---------- LIVE ---------- */
function chk(key, label, hint) { const on = S.settings && S.settings[key]; return `<button class="chk ${on ? 'on' : ''}" data-set="${key}">${label}${hint ? `<small>${hint}</small>` : ''}</button>`; }
function renderLive() {
  const m = S.meeting, st = S.settings || {};
  const ns = ['关闭', '轻度', '标准', '强力'];
  const cables = (S.devices.cables || []).map(c => `<option ${c === st.cable ? 'selected' : ''}>${esc(c)}</option>`).join('');
  fill('#liveL', `<div class="sp" data-splat="#FF3B2F|14|86|80|130"></div>${h2('LIVE', '会议')}
    <p class="sub">键盘麦克风降噪后送进会议；喇叭还是你的蓝牙音箱。</p>
    <div class="onair ${m.on ? 'on' : ''}" id="onair" style="margin:14px 0 10px"><span class="box">ON AIR</span><div><div style="font:16px var(--hand)">${m.on ? (m.muted ? '已静音 · 按 PAD 8 或下面的按钮恢复' : m.on_air && m.auto && !(m.users && m.users.length) ? '没有软件在用，先留 5 分钟，再用马上有声音' : m.on_air ? '正在送进会议 · 按 PAD 8 静音' : '正在连接麦克风和虚拟声卡…') : m.users && m.users.length ? '这次先关着，点灯牌重新开播' : st.auto_mic ? '待命中，有软件用麦克风就自动开播' : '点灯牌开播'}</div><div class="meter"><i id="lv"></i></div></div></div>
    ${m.on ? `<button class="btn sm" id="muteBtn">${m.muted ? '取消静音' : '会议静音'}</button>` : ''}
    <div class="route"><span class="n hot">键盘麦克风</span><span class="ar">→</span><span class="n hot">Studio 降噪</span><span class="ar">→</span><span class="n">CABLE Output</span><span class="ar">→</span><span class="n">腾讯会议</span><span class="ar">→</span><span class="n">蓝牙音箱 🔊</span></div>
    ${m.users && m.users.length ? `<p class="sub">正在用麦克风：<b>${m.users.map(esc).join('、')}</b></p>` : ''}
    ${chk('auto_mic', '有软件要用麦克风时，自动接通', '会议软件或网页选了 CABLE Output，一开麦这里就开播；5 分钟没人用才关，这期间再用不会重新提示')}
    ${chk('autostart', '开机自动放进托盘', '走蓝牙开会，Studio 要在后台开着')}
    <p class="sub">开会时按 PAD 1 记笔记，会议那头自动静音，松开就恢复。</p>
    <div class="row"><span style="font:15px var(--hand)">虚拟声卡</span><select class="inp" id="cableSel" style="flex:1"><option value="">${cables ? '自动' : '没找到，去 RULES 的「装机」里装'}</option>${cables}</select></div>`);
  fill('#liveR', `<div style="font:400 18px var(--display);letter-spacing:1px">MIX 声音处理</div>
    ${chk('meeting_mute_on_dictation', '说话记笔记时，会议自动静音', '开会时口述笔记，对方听不到')}
    ${chk('echo', '回声消除', '音箱声音进麦时再开')}
    <table class="trig"><tr><td></td><td>降噪</td><td>自动增益</td></tr>
      ${[['会议', 'meeting_ns', 'meeting_agc'], ['听写', 'ns', 'agc']].map(([name, n, a]) => `<tr><td>${name}</td><td><select class="inp" data-num="${n}">${ns.map((x, i) => `<option value="${i}" ${+st[n] === i ? 'selected' : ''}>${x}</option>`).join('')}</select></td><td>${chk(a, st[a] ? '开' : '关')}</td></tr>`).join('')}</table>
    <p style="font:12px var(--ui);color:var(--ink-3)">腾讯会议、Zoom 自己也会降噪和调音量，两边都开重了，声音会发闷、忽大忽小。会议默认轻度、不加增益。下次开播 / 开麦生效。</p>
    <div style="font:400 18px var(--display);letter-spacing:1px;margin-top:10px">腾讯会议、浏览器这样设</div>
    <p class="sub">1. 麦克风选 <b>CABLE Output</b>，只用选一次，插线和蓝牙都不用再换<br>2. 扬声器保持 <b>蓝牙音箱</b><br>3. <span style="color:var(--rec)">别选</span>音箱自带的麦克风 / 耳机，不然音箱会变成电话音质<br>4. 插着 USB、不想经过 Studio：直接选 <b>EasyInput AI Microphone</b>（没有听写静音）<br>5. 声音还是发闷：把上面「会议」的降噪改成关闭，只留会议软件自己的降噪<br>6. 会议进行中，开麦和收工的提示音会自动关掉</p>`);
  $('#onair').onclick = async () => { const r = await attempt(() => api('meeting', !S.meeting.on)); if (r) { S.meeting = r; renderTop(); renderLive(); } };
  const mb = $('#muteBtn'); if (mb) mb.onclick = async () => { const r = await attempt(() => api('mute')); if (r) { S.meeting = r; renderTop(); renderLive(); } };
  $('#cableSel').onchange = e => setS('cable', e.target.value, '虚拟声卡存好了');
  $$('#liveR [data-num]').forEach(x => x.onchange = () => setS(x.dataset.num, +x.value, '降噪存好了'));
}
document.addEventListener('click', async ev => {
  const c = ev.target.closest('[data-set]'); if (!c) return;
  const key = c.dataset.set, on = !c.classList.contains('on');
  if (await setS(key, on)) { c.classList.toggle('on', on); if (key === 'agc' || key === 'meeting_agc') renderLive(); }
});

/* ---------- RULES ---------- */
function renderRules() {
  if (PREP.page) return renderPrep();
  const st = S.settings || {}, labels = (S.catalog && S.catalog.trigger_labels) || {};
  const mode = st.trigger_mode || 'smart';
  const trig = st.triggers || {};
  const acts = [['voice', '开麦（默认笔法）'], ['bars', 'BARS 口播稿'], ['edit', 'AI 改选中'], ['again', '再贴一次'], ['mute', '会议静音'], ['pause', '暂停 / 继续'], ['flow_prev', '上一个笔法'], ['flow_next', '下一个笔法'], ['step', '流程 · 贴下一步'], ['step_b', '固定流程 A'], ['step_c', '固定流程 B'], ['none', '不接管']];
  const names = ['RWIN', 'RALT', 'F13', 'F14', 'F15', 'F16', 'F17', 'F18', 'F19', 'F20', 'F21', 'F22', 'F24'];
  const own = st.apps || {}, exes = [...new Set([...Object.keys(own), ...(st.recent_apps || [])])].slice(0, 14);
  const optsOf = (list, now) => list.map(([v, l]) => `<option value="${v}" ${(now || '') === v ? 'selected' : ''}>${l}</option>`).join('');
  const flowOpts = [['', '默认笔法'], ...Object.entries(S.flows).map(([id, f]) => [id, `${f.tag} ${f.name}`])];
  const pasteOpts = exe => [['', (S.terminals || []).includes(exe) ? '自动（Shift+Insert）' : '默认方式'], ['paste', 'Ctrl+V'], ['shift_insert', 'Shift+Insert'], ['type', '逐字输入']];
  const mics = (S.devices.mics || []).map(m => `<option ${m === st.device ? 'selected' : ''}>${esc(m)}</option>`).join('');
  fill('#rulesL', `<div class="sp" data-splat="#FF7EB6|12|90|84|110"></div>${h2('RULES', '本子的规矩')}${rulesSeg(false)}
    ${chk('autostart', '开机自动把本子放进托盘')}
    ${chk('sounds', '开麦 KICK，收工 SNARE（提示音）', '从默认扬声器播放，很短')}
    ${chk('lights', '键盘灯跟着听写走', '录音红、改稿黄、贴好绿、出错闪红；旧固件录音是蓝色')}
    ${chk('ble_keepalive', '蓝牙麦克风一直连着', '开麦不用等；关掉更省键盘的电')}
    ${chk('knob_enter', '没录音时，按旋钮 = 回车发送', '在所有软件里都算数，微信里也会直接发出去；旋钮要设成「听写旋钮」')}
    ${chk('auto_enter', '上屏后自动回车', '聊天软件里等于直接发出去，默认关')}
    <div style="font:400 18px var(--display);letter-spacing:1px;margin-top:12px">TRIGGER 触发</div>
    <div class="seg" id="modeSeg" style="max-width:380px;margin:6px 0 4px"><button data-m="smart" class="${mode === 'smart' ? 'on' : ''}">智能</button><button data-m="hold" class="${mode === 'hold' ? 'on' : ''}">按住说</button><button data-m="toggle" class="${mode === 'toggle' ? 'on' : ''}">按一下切换</button></div>
    <p class="sub">${{smart: '按住超过 0.35 秒 = 按住说，松开收工；点一下 = 一直录，再点一下收工。', hold: '按住说话，松开立刻收工上屏。', toggle: '点一下开麦，再点一下收工，适合一整期口播。'}[mode]} 录音时按 Esc 作废；AI 改稿时按 Esc 直接贴原话。</p>
    <div class="row"><span style="font:15px var(--hand)">上屏方式</span><select class="inp" id="pasteSel"><option value="paste" ${st.paste_mode !== 'type' ? 'selected' : ''}>粘贴（快，原剪贴板会还原）</option><option value="shift_insert" ${st.paste_mode === 'shift_insert' ? 'selected' : ''}>Shift+Insert（终端常用）</option><option value="type" ${st.paste_mode === 'type' ? 'selected' : ''}>逐字输入（个别软件不认粘贴时用）</option></select></div>
    <div class="row" style="margin-top:8px"><span style="font:15px var(--hand)">一段最长</span><select class="inp" id="maxSel">${[5, 10, 30, 60].map(n => `<option value="${n}" ${+st.max_minutes === n ? 'selected' : ''}>${n} 分钟</option>`).join('')}</select></div>
    <div class="row" style="margin-top:8px"><span style="font:15px var(--hand)">识别语言</span><select class="inp" id="langSel">${optsOf(Object.entries(LANGS), st.asr_language)}</select><span style="font:12px var(--ui);color:var(--ink-3)">总被听成别的语言时再固定；TAPES 里可以拿同一段录音对比</span></div>
    <div style="font:400 18px var(--display);letter-spacing:1px;margin-top:14px">APPS 每个软件自己的规矩</div>
    ${exes.length ? `<table class="trig">${exes.map(x => `<tr><td>${esc(x)}</td><td><select class="inp" data-app="${esc(x)}" data-f="flow">${optsOf(flowOpts, (own[x] || {}).flow)}</select></td><td><select class="inp" data-app="${esc(x)}" data-f="paste">${optsOf(pasteOpts(x), (own[x] || {}).paste)}</select></td></tr>`).join('')}</table>` : '<p class="sub">在哪个软件里听写过，它就会出现在这里。</p>'}`);
  fill('#rulesR', `<div style="font:400 18px var(--display);letter-spacing:1px">MIC 开麦用哪个麦克风</div>
    <select class="inp" id="micSel" style="width:100%;margin:6px 0 4px"><option value="">自动（键盘 USB → 键盘蓝牙 → Windows 默认麦克风）</option>${mics}</select>
    <div style="font:400 18px var(--display);letter-spacing:1px;margin-top:14px">KEYS 接管哪些键</div>
    <table class="trig">${names.map(n => `<tr><td>${esc(labels[n] || n)}</td><td><select class="inp" data-trig="${n}">${acts.map(([a, l]) => `<option value="${a}" ${(trig[n] || 'none') === a ? 'selected' : ''}>${l}</option>`).join('')}</select></td></tr>`).join('')}</table>
    <p style="font:12px var(--ui);color:var(--ink-3)">被接管的键不会再传给其他软件。F13–F24 普通键盘上没有，由 PADS 同步后的键盘发出。打游戏或远程桌面要用这些键时，在托盘菜单里点「暂停接管按键」。</p>
    <div style="font:400 18px var(--display);letter-spacing:1px;margin-top:14px">TAPES & ENGINE</div>
    <p class="sub">录音留 <span class="hl">1 天</span>，文字一直留着。识别全在本机（SenseVoice + Zipformer）；只有长一点的 CLEAN 和其他笔法才把文字发给 DeepSeek，录音从不离开电脑。</p>
    <div class="row"><button class="btn sm" id="openData">打开数据文件夹</button><button class="btn sm" id="exportLog">导出排查日志</button><span style="font:12px var(--ui);color:var(--ink-3)">BabeaT Studio ${esc(S.version)}</span></div>`);
  wireRulesSeg();
  $('#modeSeg').onclick = async e => { const b = e.target.closest('button'); if (b && await setS('trigger_mode', b.dataset.m, '触发方式改好了')) renderRules(); };
  $('#pasteSel').onchange = e => setS('paste_mode', e.target.value, '上屏方式改好了');
  $('#maxSel').onchange = e => setS('max_minutes', +e.target.value, '改好了');
  $('#micSel').onchange = e => setS('device', e.target.value, '麦克风改好了，下次开麦生效');
  $$('#rulesR [data-trig]').forEach(sel => sel.onchange = async () => {
    const map = Object.assign({}, S.settings.triggers); map[sel.dataset.trig] = sel.value;
    await setS('triggers', map, '按键接管改好了');
  });
  $('#langSel').onchange = e => setS('asr_language', e.target.value, '识别语言改好了');
  $$('#rulesL [data-app]').forEach(sel => sel.onchange = async () => {
    const map = Object.assign({}, S.settings.apps), x = sel.dataset.app;
    map[x] = Object.assign({}, map[x], {[sel.dataset.f]: sel.value || null});
    await setS('apps', map, `${x} 的规矩改好了`);
  });
  $('#openData').onclick = () => attempt(() => api('openData'));
  $('#exportLog').onclick = async () => {
    const r = await attempt(() => api('exportLog'));
    if (r) toast(r.keyboard ? `存到「文档 / BabeaT / ${r.name}」了` : '存好了，但没读到键盘的记录，打开文件看原因', !r.keyboard);
  };
}

const RENDER = {today: renderToday, tapes: () => TAPES.load(), flow: renderFlow, pads: renderPads, words: renderWords, live: renderLive, rules: renderRules};

/* ---------- events from Python ---------- */
function onEvent(kind, json) {
  let p = {};
  try { p = JSON.parse(json); } catch (e) { return; }
  if (kind === 'reply') {
    const h = pending[p.id]; if (!h) return; delete pending[p.id];
    return p.ok ? h.res(p.data) : h.rej(new Error(p.error || '操作失败'));
  }
  if (kind === 'history' || (kind === 'switch' && p.state === 'done') || (kind === 'session' && ['done', 'warn', 'cancelled', 'error'].includes(p.state))) { refreshToday(); if (current === 'tapes') TAPES.load(); }
  else if (kind === 'engine') { S.engine = p; renderTop(); if (current === 'today') renderToday(); }
  else if (kind === 'meeting') { S.meeting = p; renderTop(); if (current === 'live') renderLive(); if (p.error) toast(p.error, true); }
  else if (kind === 'pad') onPadEvent(p);
  else if (kind === 'play') onPlayEvent(p);
  else if (kind === 'songs') WAYS.deck.arrived(p);
  else if (kind === 'sound') { SND.state = p; if (current === 'pads' && !SND.cut) renderPads(); }
  else if (kind === 'sound_progress') { if (SND.state) SND.state.job = p; const n = $('#sndNote'); if (n) n.textContent = soundNote(p); }
  else if (kind === 'meeting_level') { const l = $('#lv'); if (l) l.style.width = Math.round(Math.min(1, p.v * 1.6) * 100) + '%'; }
  else if (kind === 'keyboard') { S.kb = p; renderTop(); if (current === 'pads' || current === 'today') RENDER[current](); }
  else if (kind === 'settings') { S.settings = p; }
  else if (kind === 'workflows') STEPS.arrived();
  else if (kind === 'setup') PREP.news(p);
  else if (kind === 'moved') PREP.moved(p);
  else if (kind === 'devices') { S.devices = p; if (['rules', 'live'].includes(current) && !document.querySelector('.leaf :focus, .spread :focus')) RENDER[current](); }
  else if (kind === 'battery') { S.kb.battery = p; renderTop(); }
  else if (kind === 'link') { S.kb.link = p.state; renderTop(); }
  else if (kind === 'shown') shown();
  else if (kind === 'nav') { if (B.on) { current = p.page; setMode(false); } else showTab(p.page); }
}

/* The window is kept ready in the background, so it may have been drawn yesterday. */
let drawnOn = new Date().toDateString();
function shown() {
  requestAnimationFrame(() => requestAnimationFrame(() => api('painted').catch(() => {})));
  const day = new Date().toDateString();
  if (day !== drawnOn) { drawnOn = day; refreshToday(); }
}

function boot() {
  wireBeats();
  api('boot').then(b => {
    Object.assign(S, {settings: b.settings, flows: b.flows, editPrompt: b.edit_prompt, today: b.today, meeting: b.meeting,
      engine: b.engine, kb: b.keyboard, devices: b.devices, catalog: b.catalog, terminals: b.terminals, version: b.version});
    renderTop(); showTab(b.nav || current); decorate(document);
    if (b.play && b.play.on) setMode(true); else PREP.first();
  }).catch(e => toast('启动失败：' + e.message, true))
    // The window appears now, with its own lettering unless that takes too long.
    .then(() => Promise.race([document.fonts.ready, new Promise(r => setTimeout(r, 800))])).then(() => api('pageReady')).catch(() => {});
}
if (window.qt && window.qt.webChannelTransport) {
  new QWebChannel(qt.webChannelTransport, ch => { studio = ch.objects.studio; studio.push.connect(onEvent); boot(); });
} else {
  // Opened directly in a browser: load the sample-data backend (ui/preview.js).
  const pv = document.createElement('script');
  pv.src = 'preview.js';
  pv.onload = () => { boot(); setTimeout(() => toast('浏览器预览：假数据，不会录音、不会改键盘'), 600); };
  pv.onerror = () => { decorate(document); toast('预览模式：没有连接 Studio 后端', true); };
  document.body.appendChild(pv);
}
