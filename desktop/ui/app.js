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
  current = t;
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
  $('#usbTxt').textContent = S.kb.usb ? 'USB' : 'USB —';
  $('#liveDot').className = S.meeting.on ? '' : 'off';
  $('#liveTop').textContent = S.meeting.on ? (S.meeting.muted ? 'LIVE MUTED' : 'LIVE ON') : 'LIVE OFF';
}

/* ---------- shared pieces ---------- */
function flowClass(flow) { return flow === 'bars' ? 'BARS' : flow === 'clean' ? 'CLEAN' : 'RAW'; }
function entryHTML(e) {
  const cut = e.status === 'cancel';
  const note = e.status === 'copied' ? ' · 已复制，没贴进去' : e.status === 'failed' ? ' · 没贴上' : '';
  const opts = Object.entries(S.flows).map(([id, f]) => `<option value="${id}">${f.tag} ${f.name}</option>`).join('');
  return `<div class="entry" data-id="${e.id}"><span class="tm">${esc(e.time)}</span>
    <div class="meta"><span class="tag ${cut ? 'CUT' : flowClass(e.flow)}">${cut ? 'CUT' : (TAG[e.flow] || 'RAW')}</span>
      <span>${esc(e.app || '—')} · ${fmtDur(e.duration)}${note}</span>
      <button class="cas" ${e.audio ? `data-play="${e.id}"` : 'disabled title="录音已消磁（只保留 1 天）"'}>${e.audio ? 'PLAY' : '消磁'}</button></div>
    <div class="txt">${esc(e.text || e.raw || '')}</div>
    <div class="actions"><button class="act" data-copy="${e.id}">复制</button>
      <select class="act" data-rewrite="${e.id}"><option value="">换笔法重写…</option>${opts}</select>
      ${e.audio ? `<button class="act" data-retx="${e.id}">重新转写</button>` : ''}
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

document.addEventListener('click', async ev => {
  const t = ev.target;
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
  if (S.engine.state === 'error') warns.push(`识别模型不可用：${esc(S.engine.msg)}<br>运行 <b>setup-models.ps1</b> 后重启 Studio。`);
  if (S.settings && !S.settings.ai_key) warns.push(`还没填 DeepSeek Key，CLEAN / BARS 会先贴原话。<br><button class="btn sm fill" data-go="flow" style="margin-top:4px">去 FLOW 填 Key</button>`);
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
    fill('#tapesR', `<div class="h-date"><span class="d" style="font-size:44px">${title}</span></div>
      ${this.list.map(entryHTML).join('') || '<p class="empty">这天没开麦。</p>'}`);
    $('#cal').onclick = e => { const d = e.target.closest('[data-day]'); if (d) { this.day = +d.dataset.day; this.q = ''; this.load(); } };
    $$('#tapesL [data-mon]').forEach(b => b.onclick = () => {
      this.m += +b.dataset.mon; if (this.m < 1) { this.m = 12; this.y--; } if (this.m > 12) { this.m = 1; this.y++; }
      this.day = 1; this.load();
    });
    $('#tapeQ').onkeydown = e => { if (e.key === 'Enter') { this.q = e.target.value.trim(); this.load(); } };
  },
};

/* ---------- FLOW ---------- */
const FLOWV = {sel: null, test: null};
function renderFlow() {
  const st = S.settings || {}, sel = FLOWV.sel || st.default_flow || 'clean';
  FLOWV.sel = sel;
  const items = Object.entries(S.flows).map(([id, f]) => `<button class="flow ${id === sel ? 'on' : ''}" data-f="${id}"><span class="nm">${f.tag}</span><span class="ds"><b>${f.name}${id === st.default_flow ? ' · KEY1 默认' : ''}${id === 'bars' ? ' · PAD 2' : ''}</b><br>${f.desc}</span></button>`).join('')
    + `<button class="flow ${sel === 'edit' ? 'on' : ''}" data-f="edit"><span class="nm">EDIT</span><span class="ds"><b>AI 改选中 · PAD 3</b><br>先选中文字，按住说怎么改</span></button>`;
  fill('#flowL', `${h2('FLOW', '笔法')}<p class="sub">说完之后用哪支笔改。RAW 全在本地；其他交给 DeepSeek，边改边出字，20 秒没回就直接贴原话。</p><div class="flows" id="flows">${items}</div>`);
  const meta = S.flows[sel], isEdit = sel === 'edit';
  const prompt = (st.prompts || {})[sel] || (isEdit ? S.editPrompt : meta && meta.prompt) || '';
  const test = FLOWV.test && FLOWV.test.flow === sel ? FLOWV.test : null;
  const out = test ? (sel === 'bars' ? '<ol class="bars">' + test.text.split('\n').map(l => `<li>${esc(l)}</li>`).join('') + '</ol>' : `<div class="edit">${esc(test.text)}</div>`) : '';
  fill('#flowR', `<div class="sp" data-splat="#FF3B2F|12|94|92|90"></div>
    <div class="row"><span class="tag ${flowClass(sel)}" style="font-size:16px">${isEdit ? 'EDIT' : meta.tag}</span><span style="font:20px var(--hand)">${isEdit ? 'AI 改选中' : meta.name}</span>
      ${!isEdit && sel !== st.default_flow ? `<button class="btn sm fill" id="mkDefault">设为 KEY1 默认</button>` : ''}</div>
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
  $('#flows').onclick = e => { const b = e.target.closest('[data-f]'); if (b) { FLOWV.sel = b.dataset.f; renderFlow(); } };
  const on = (id, fn) => { const el = $(id); if (el) el.onclick = fn; };
  on('#mkDefault', async () => { if (await setS('default_flow', sel, `KEY1 默认笔法 → ${meta.tag}`)) renderFlow(); });
  on('#savePrompt', async () => { const p = Object.assign({}, st.prompts || {}, {[sel]: $('#promptBox').value}); if (await setS('prompts', p, '提示词存好了')) renderFlow(); });
  on('#resetPrompt', async () => { const p = Object.assign({}, st.prompts || {}); delete p[sel]; if (await setS('prompts', p, '恢复默认提示词')) renderFlow(); });
  on('#tryFlow', async () => { $('#tryFlow').textContent = '改稿中…'; const r = await attempt(() => api('testFlow', sel)); if (r) { FLOWV.test = Object.assign({flow: sel}, r); } renderFlow(); });
  on('#saveKey', async () => { const v = $('#keyBox').value.trim(); if (!v) return toast('Key 是空的', true); const r = await attempt(() => api('setApiKey', v), 'Key 存好了'); if (r) { S.settings = r; renderFlow(); } });
  on('#saveAi', async () => { if (await setS('ai_url', $('#urlBox').value.trim())) { if (await setS('ai_model', $('#modelBox').value.trim(), '接口设置存好了')) renderFlow(); } });
}

/* ---------- PADS ---------- */
const PADS = {sel: 0, drafts: {}, pending: false, error: ''};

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
    <p style="font:13px var(--ui);color:var(--ink-3);margin-top:10px">Windows 模式下，出厂语音键会发送系统组合键。八个 PAD 都可以选「开麦说话」交给 Studio。荧光和蓝色动作需要支持 F13–F24 的固件。</p>`);
  let sheet = '';
  if (PADS.sel >= 0 && cat) {
    sheet = cat.categories.map(([name, ids]) => `<div class="cat">${name}</div><div class="row">${ids.map(id =>
        `<button class="sk ${cat.actions[id].kind === 'voice' ? 'voice' : cat.actions[id].kind === 'studio' ? 'studio' : ''} ${k && k.action === id ? 'on' : ''}" data-a="${id}" ${busy ? 'disabled' : ''}>${cat.actions[id].label}</button>`).join('')}</div>`).join('');
    if (k && (k.action === 'hotkey' || k.action === 'text')) {
      sheet += `<div class="row" style="margin-top:10px"><input class="inp" id="paramBox" style="flex:1" placeholder="${k.action === 'hotkey' ? '例如 Ctrl+Shift+A' : '一键输入的文字（单行）'}" value="${esc(k.param || '')}"><button class="btn sm fill" id="paramOk">贴上</button></div>`;
    }
  } else {
    sheet = '<p class="empty">旋钮的转动和按压由键盘自己处理，这里先不改。</p>';
  }
  const n = Object.keys(PADS.drafts).length;
  fill('#padsR', `<div style="font:400 13px var(--display);letter-spacing:1px;color:var(--ink-3)">${PADS.sel >= 0 ? 'PAD ' + (PADS.sel + 1) : 'KNOB'}</div>
    <div style="font:26px/1.2 var(--hand)">${k ? esc(k.label) : '旋钮'}</div>
    <div class="sheet" style="overflow:auto;flex:1;min-height:0">${sheet}</div>
    ${PADS.error ? `<p role="alert" style="color:var(--rec)">${esc(PADS.error)}</p>` : ''}
    <div class="row" style="margin-top:14px"><span style="font:14px var(--hand);color:var(--ink-2);flex:1">${busy ? '正在和键盘通信…' : n ? `改了 ${n} 个 PAD，还没同步` : S.kb.read ? '跟键盘是同步的' : '还没读取键盘'}</span>
      ${n ? `<button class="btn sm" id="padUndo" ${busy ? 'disabled' : ''}>撤销草稿</button>` : ''}
      <button class="stamp fill" id="padSync" ${n && S.kb.read && !busy ? '' : 'disabled'}>SYNC</button></div>`);
  $('#hwPads').onclick = e => { const c = e.target.closest('[data-k]'); if (c) { PADS.sel = +c.dataset.k; renderPads(); return; } if (e.target.closest('[data-knob]')) { PADS.sel = -1; renderPads(); } };
  $('#kbRead').onclick = () => padJob('kbRead', '读到了，原配置已备份');
  const win = $('#kbWin'); if (win) win.onclick = () => padJob('kbWindows', '已切到 Windows 模式，键盘回读一致');
  const pick = $('#padsR .sheet');
  pick.onclick = e => {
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

/* ---------- WORDS ---------- */
function parseRules(text) { return (text || '').split('\n').map(l => l.split('=>')).filter(p => p.length === 2 && p[0].trim()).map(p => [p[0].trim(), p[1].trim()]); }
function renderWords() {
  const rules = parseRules(S.settings && S.settings.rules);
  fill('#wordsL', `${h2('WORDS', '词库')}<p class="sub">总听错的词，教它一次就记住。左边被红笔划掉的是听错的。</p>
    <table class="voc">${rules.map(([a, b], i) => `<tr><td>${esc(a)}</td><td>${esc(b)}</td><td class="n"><button class="act dim" data-rm="${i}">×</button></td></tr>`).join('') || '<tr><td class="empty" style="text-decoration:none">还没有词</td></tr>'}</table>
    <div class="row" style="margin-top:12px"><input class="inp" id="wFrom" placeholder="听成（例如 扣得克斯）" style="flex:1"><span>→</span><input class="inp" id="wTo" placeholder="写成（Codex）" style="flex:1"><button class="btn sm fill" id="wAdd">加</button></div>`);
  fill('#wordsR', `<div class="sp" data-splat="#FF7EB6|12|80|78|120"></div><div class="sticky" style="transform:rotate(-2deg);max-width:380px"><b>怎么用</b><br>替换在 AI 改稿之前生效，全在本机完成。<br>TAPES 里看到识别错的词，回来加一条就行。</div>`);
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
    <div class="onair ${m.on ? 'on' : ''}" id="onair" style="margin:14px 0 10px"><span class="box">ON AIR</span><div><div style="font:16px var(--hand)">${m.on ? (m.muted ? '已静音 · 按 PAD 8 或下面的按钮恢复' : m.on_air ? '正在送进会议 · 按 PAD 8 静音' : '正在连接麦克风和虚拟声卡…') : '点灯牌开播'}</div><div class="meter"><i id="lv"></i></div></div></div>
    ${m.on ? `<button class="btn sm" id="muteBtn">${m.muted ? '取消静音' : '会议静音'}</button>` : ''}
    <div class="route"><span class="n hot">键盘麦克风</span><span class="ar">→</span><span class="n hot">Studio 降噪</span><span class="ar">→</span><span class="n">CABLE Output</span><span class="ar">→</span><span class="n">腾讯会议</span><span class="ar">→</span><span class="n">蓝牙音箱 🔊</span></div>
    <p class="sub">开会时按 PAD 1 记笔记，会议那头自动静音，松开就恢复。</p>
    <div class="row"><span style="font:15px var(--hand)">虚拟声卡</span><select class="inp" id="cableSel" style="flex:1"><option value="">${cables ? '自动' : '没找到 VB-CABLE（先装）'}</option>${cables}</select></div>`);
  fill('#liveR', `<div style="font:400 18px var(--display);letter-spacing:1px">MIX 声音处理</div>
    ${chk('meeting_mute_on_dictation', '说话记笔记时，会议自动静音', '开会时口述笔记，对方听不到')}
    ${chk('agc', '自动增益', '离键盘远近音量一致')}
    ${chk('echo', '回声消除', '音箱声音进麦时再开')}
    <div class="row" style="margin:6px 0 10px"><span style="font:15px var(--hand)">降噪</span><select class="inp" id="nsSel">${ns.map((n, i) => `<option value="${i}" ${+st.ns === i ? 'selected' : ''}>${n}</option>`).join('')}</select><span style="font:12px var(--ui);color:var(--ink-3)">下次开播 / 开麦生效</span></div>
    <div style="font:400 18px var(--display);letter-spacing:1px;margin-top:10px">腾讯会议这样设</div>
    <p class="sub">1. 麦克风选 <b>CABLE Output</b><br>2. 扬声器保持 <b>蓝牙音箱</b><br>3. <span style="color:var(--rec)">别选</span>音箱自带的麦克风 / 耳机，不然音箱会变成电话音质<br>4. 不想经过 Studio：直接选 <b>EasyInput AI Microphone</b>（没有听写静音）</p>`);
  $('#onair').onclick = async () => { const r = await attempt(() => api('meeting', !S.meeting.on)); if (r) { S.meeting = r; renderTop(); renderLive(); } };
  const mb = $('#muteBtn'); if (mb) mb.onclick = async () => { const r = await attempt(() => api('mute')); if (r) { S.meeting = r; renderTop(); renderLive(); } };
  $('#cableSel').onchange = e => setS('cable', e.target.value, '虚拟声卡存好了');
  $('#nsSel').onchange = e => setS('ns', +e.target.value, '降噪存好了');
}
document.addEventListener('click', async ev => {
  const c = ev.target.closest('[data-set]'); if (!c) return;
  const key = c.dataset.set, on = !c.classList.contains('on');
  if (await setS(key, on)) c.classList.toggle('on', on);
});

/* ---------- RULES ---------- */
function renderRules() {
  const st = S.settings || {}, labels = (S.catalog && S.catalog.trigger_labels) || {};
  const mode = st.trigger_mode || 'smart';
  const trig = st.triggers || {};
  const acts = [['voice', '开麦（默认笔法）'], ['bars', 'BARS 口播稿'], ['edit', 'AI 改选中'], ['again', '再贴一次'], ['mute', '会议静音'], ['none', '不接管']];
  const names = ['RWIN', 'RALT', 'F13', 'F14', 'F15', 'F16', 'F17'];
  const mics = (S.devices.mics || []).map(m => `<option ${m === st.device ? 'selected' : ''}>${esc(m)}</option>`).join('');
  fill('#rulesL', `<div class="sp" data-splat="#FF7EB6|12|90|84|110"></div>${h2('RULES', '本子的规矩')}
    ${chk('autostart', '开机自动把本子放进托盘')}
    ${chk('sounds', '开麦 KICK，收工 SNARE（提示音）', '从默认扬声器播放，很短')}
    ${chk('auto_enter', '上屏后自动回车', '聊天软件里等于直接发出去，默认关')}
    <div style="font:400 18px var(--display);letter-spacing:1px;margin-top:12px">TRIGGER 触发</div>
    <div class="seg" id="modeSeg" style="max-width:380px;margin:6px 0 4px"><button data-m="smart" class="${mode === 'smart' ? 'on' : ''}">智能</button><button data-m="hold" class="${mode === 'hold' ? 'on' : ''}">按住说</button><button data-m="toggle" class="${mode === 'toggle' ? 'on' : ''}">按一下切换</button></div>
    <p class="sub">${{smart: '按住超过 0.35 秒 = 按住说，松开收工；点一下 = 一直录，再点一下收工。', hold: '按住说话，松开立刻收工上屏。', toggle: '点一下开麦，再点一下收工，适合一整期口播。'}[mode]} 任何时候按 Esc 作废。</p>
    <div class="row"><span style="font:15px var(--hand)">上屏方式</span><select class="inp" id="pasteSel"><option value="paste" ${st.paste_mode !== 'type' ? 'selected' : ''}>粘贴（快，原剪贴板会还原）</option><option value="type" ${st.paste_mode === 'type' ? 'selected' : ''}>逐字输入（个别软件不认粘贴时用）</option></select></div>
    <div class="row" style="margin-top:8px"><span style="font:15px var(--hand)">一段最长</span><select class="inp" id="maxSel">${[5, 10, 30, 60].map(n => `<option value="${n}" ${+st.max_minutes === n ? 'selected' : ''}>${n} 分钟</option>`).join('')}</select></div>`);
  fill('#rulesR', `<div style="font:400 18px var(--display);letter-spacing:1px">MIC 开麦用哪个麦克风</div>
    <select class="inp" id="micSel" style="width:100%;margin:6px 0 4px"><option value="">自动（插着 USB 用 EasyInput，否则蓝牙键盘麦克风）</option>${mics}</select>
    <div style="font:400 18px var(--display);letter-spacing:1px;margin-top:14px">KEYS 接管哪些键</div>
    <table class="trig">${names.map(n => `<tr><td>${esc(labels[n] || n)}</td><td><select class="inp" data-trig="${n}">${acts.map(([a, l]) => `<option value="${a}" ${(trig[n] || 'none') === a ? 'selected' : ''}>${l}</option>`).join('')}</select></td></tr>`).join('')}</table>
    <p style="font:12px var(--ui);color:var(--ink-3)">被接管的键不会再传给其他软件。F13–F17 普通键盘上没有，由 PADS 同步后的键盘发出。</p>
    <div style="font:400 18px var(--display);letter-spacing:1px;margin-top:14px">TAPES & ENGINE</div>
    <p class="sub">录音留 <span class="hl">1 天</span>，文字一直留着。识别全在本机（SenseVoice + Zipformer）；只有 CLEAN / BARS 等笔法才发给 DeepSeek。</p>
    <div class="row"><button class="btn sm" id="openData">打开数据文件夹</button><span style="font:12px var(--ui);color:var(--ink-3)">BabeaT Studio ${esc(S.version)}</span></div>`);
  $('#modeSeg').onclick = async e => { const b = e.target.closest('button'); if (b && await setS('trigger_mode', b.dataset.m, '触发方式改好了')) renderRules(); };
  $('#pasteSel').onchange = e => setS('paste_mode', e.target.value, '上屏方式改好了');
  $('#maxSel').onchange = e => setS('max_minutes', +e.target.value, '改好了');
  $('#micSel').onchange = e => setS('device', e.target.value, '麦克风改好了，下次开麦生效');
  $$('#rulesR [data-trig]').forEach(sel => sel.onchange = async () => {
    const map = Object.assign({}, S.settings.triggers); map[sel.dataset.trig] = sel.value;
    await setS('triggers', map, '按键接管改好了');
  });
  $('#openData').onclick = () => attempt(() => api('openData'));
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
  if (kind === 'session' && ['done', 'warn', 'cancelled'].includes(p.state)) { refreshToday(); if (current === 'tapes') TAPES.load(); }
  else if (kind === 'engine') { S.engine = p; renderTop(); if (current === 'today') renderToday(); }
  else if (kind === 'meeting') { S.meeting = p; renderTop(); if (current === 'live') renderLive(); if (p.error) toast(p.error, true); }
  else if (kind === 'meeting_level') { const l = $('#lv'); if (l) l.style.width = Math.round(Math.min(1, p.v * 1.6) * 100) + '%'; }
  else if (kind === 'keyboard') { S.kb = p; renderTop(); if (current === 'pads' || current === 'today') RENDER[current](); }
  else if (kind === 'settings') { S.settings = p; }
  else if (kind === 'nav') { showTab(p.page); }
}

function boot() {
  api('boot').then(b => {
    Object.assign(S, {settings: b.settings, flows: b.flows, editPrompt: b.edit_prompt, today: b.today, meeting: b.meeting,
      engine: b.engine, kb: b.keyboard, devices: b.devices, catalog: b.catalog, version: b.version});
    renderTop(); showTab(b.nav || current); decorate(document);
  }).catch(e => toast('启动失败：' + e.message, true));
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
