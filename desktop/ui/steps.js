'use strict';
/* FLOW page, second half: prompt workflows. The files belong to Python
   (workflows.py); this page only shows them and sends single edits. */
const STEPS = {
  data: null, id: null, card: 0, dirty: false, base: null, saving: null, versions: null, mode: '',
  flow() { return this.data && (this.data.flows.find(f => f.id === this.id) || this.data.flows[0]); },
  async call(op, ...args) {
    const r = await attempt(() => api('workflow', op, ...args));
    if (r) this.data = r;
    return r;
  },
  async load() {
    if (!await this.call('view')) return;
    if (!this.id || !this.data.flows.some(f => f.id === this.id)) { this.id = this.data.current; this.card = 0; }
    this.versions = null;
    renderFlow();
  },
  /* An AI agent or an editor saved a file, or a key moved on. What is being
     typed stays; save() then finds its card in the new file. */
  arrived() {
    if (current !== 'flow' || FLOWV.page !== 'steps') { this.data = null; return; }
    if (!this.dirty) this.load();
  },
  /* Leaving a card saves it, so clicking around cannot lose text. */
  async save(quiet) {
    if (this.saving) await this.saving;
    if (!this.dirty) return true;
    this.saving = this.store();
    const ok = await this.saving;
    this.saving = null;
    if (!ok) return false;
    if (!quiet) toast('存好了，下次按键就用新的');
    return true;
  },
  async store() {
    const name = $('#stName'), text = $('#stText'), old = this.base;
    if (!name || !text || !old) return true;
    const now = [name.value, text.value];
    if (!await this.call('view')) return false;
    const f = this.data.flows.find(x => x.id === old.id);
    const i = f ? f.cards.findIndex(c => c.name === old.name && c.text === old.text) : -1;
    if (i < 0) { toast('这张卡刚被别的程序改过。先复制你写的，再点「放弃修改」看新内容', true); return false; }
    this.card = i;
    if (!await this.call('save_card', f.id, f.version, i, ...now)) return false;
    const c = this.flow().cards[i];
    this.base = {id: f.id, name: c.name, text: c.text};
    this.dirty = name.value !== now[0] || text.value !== now[1];   // typed on meanwhile
    return true;
  },
};
const flowSeg = page => `<div class="seg" id="flowSeg" style="max-width:320px;margin-bottom:10px"><button data-p="pens" class="${page === 'steps' ? '' : 'on'}">笔法</button><button data-p="steps" class="${page === 'steps' ? 'on' : ''}">流程</button></div>`;
function wireFlowSeg() {
  $('#flowSeg').onclick = async e => {
    const b = e.target.closest('[data-p]');
    if (!b || !await STEPS.save(true)) return;
    FLOWV.page = b.dataset.p; renderFlow();
  };
}
function armed(b, label) {   // destructive buttons ask once more in place
  if (b.dataset.armed) return true;
  const old = b.textContent;
  b.dataset.armed = 1; b.textContent = label;
  setTimeout(() => { if (b.isConnected) { delete b.dataset.armed; b.textContent = old; } }, 2600);
  return false;
}
function renderSteps() {
  if (!STEPS.data) {
    fill('#flowL', `${h2('FLOW', '流程')}${flowSeg('steps')}<p class="empty">正在读流程文件…</p>`); fill('#flowR', ''); wireFlowSeg();
    STEPS.load(); return;
  }
  const typed = STEPS.dirty && $('#stText') ? [$('#stName').value, $('#stText').value] : null;
  const d = STEPS.data, f = STEPS.flow();
  STEPS.id = f ? f.id : null;
  const cards = f ? f.cards : [];
  STEPS.card = Math.max(0, Math.min(STEPS.card, cards.length - 1));
  const at = x => x.cards.length ? `下次贴 ${x.at} ${esc(x.cards[x.at].name)}` : '还没有卡片';
  const list = d.flows.map(x => `<button class="flow ${f && x.id === f.id ? 'on' : ''}" data-w="${esc(x.id)}"><span class="ds"><b>${esc(x.title)}${x.id === d.current ? ' · 流程键正在用' : ''}</b><br>${x.cards.length} 步 · ${at(x)}</span></button>`).join('');
  const keyRow = (slot, name) => `<tr><td>${name}</td><td><select class="inp" data-slot="${slot}"><option value="">不用</option>${d.flows.map(x => `<option value="${esc(x.id)}" ${d.keys[slot] === x.id ? 'selected' : ''}>${esc(x.title)}</option>`).join('')}</select></td></tr>`;
  const ask = STEPS.mode ? `<div class="row" style="margin-top:8px"><input class="inp" id="stTitle" maxlength="40" style="flex:1" placeholder="流程名" value="${STEPS.mode === 'rename' && f ? esc(f.title) : STEPS.mode === 'copy' && f ? esc(f.title + ' 2') : ''}"><button class="btn sm fill" id="stTitleOk">${{new: '新建', copy: '复制', rename: '改名'}[STEPS.mode]}</button><button class="btn sm" id="stTitleNo">算了</button></div>` : '';
  fill('#flowL', `${h2('FLOW', '流程')}${flowSeg('steps')}
    <p class="sub">按一下流程键，贴出当前这一步的提示词，下次自动到下一步。按住转旋钮选别的步骤，松手贴出；按住时按旋钮换流程。键在 PADS 里配。</p>
    <div class="flows" id="stFlows">${list || '<p class="empty">还没有流程，新建一个。</p>'}</div>
    <div class="row" style="margin-top:10px"><button class="btn sm fill" data-m="new">新建</button>${f ? '<button class="btn sm" data-m="copy">复制</button><button class="btn sm" data-m="rename">改名</button><button class="btn sm" id="stDel">删除</button>' : ''}</div>${ask}
    ${f ? `<div class="card" style="margin-top:16px;background:#fff"><div class="row"><span class="tag RAW">AI</span><span style="font:15px var(--hand)">让 Codex、Claude 帮你改</span></div>
      <p class="sub" style="margin:6px 0">流程就是一个文本文件。点「复制说明」，粘给 AI，写上想改什么就行；它存盘后这里自动更新，旧版本都留着。</p>
      <div class="row"><button class="btn sm fill" id="stBrief">复制说明</button><button class="btn sm" id="stOpen">打开文件位置</button></div></div>` : ''}
    <div style="font:15px var(--hand);color:var(--ink-3);margin-top:16px">固定流程键</div>
    <table class="trig">${keyRow('step_b', '固定流程 A')}${keyRow('step_c', '固定流程 B')}</table>`);
  const c = cards[STEPS.card];
  const chips = cards.map((x, i) => `<button class="btn sm ${i === STEPS.card ? 'fill' : ''}" data-c="${i}">${i} ${esc(x.name)}${i === f.at ? ' ◀' : ''}</button>`).join('');
  const vers = STEPS.versions ? `<div class="card" style="margin-top:12px;background:#fff"><div style="font:15px var(--hand)">整个流程的旧版本，恢复后现在这版也会留底</div>
      ${STEPS.versions.slice(0, 12).map((v, i) => `<div class="row" style="margin-top:6px"><span style="font:13px var(--mono)">${v.time}</span>${i ? `<button class="btn sm" data-v="${v.name}">恢复</button>` : '<span style="font:13px var(--hand)">现在用的</span>'}</div>`).join('')}
      ${f.builtin ? '<div class="row" style="margin-top:8px"><button class="btn sm" id="stReset">恢复成自带的初始版</button></div>' : ''}</div>` : '';
  fill('#flowR', !f ? '' : `<div class="row" id="stChips" style="flex-wrap:wrap;gap:6px">${chips}<button class="btn sm" id="stAdd">＋ 加一步</button></div>
    ${f.problems.length ? `<p role="alert" style="font:13px/1.6 var(--ui);color:var(--rec);margin:8px 0 0">${f.problems.slice(0, 3).map(esc).join('<br>')}</p>` : ''}
    ${c ? `<div class="row" style="margin-top:12px;flex-wrap:nowrap"><input class="inp" id="stName" maxlength="40" style="flex:1;min-width:0;font-size:18px" value="${esc(c.name)}"><button class="btn sm" id="stUp" ${STEPS.card ? '' : 'disabled'}>前移</button><button class="btn sm" id="stDown" ${STEPS.card < cards.length - 1 ? '' : 'disabled'}>后移</button></div>
    <textarea class="inp" id="stText" style="margin-top:8px;height:46vh" placeholder="这一步要贴给 AI 的提示词">${esc(c.text)}</textarea>
    <div class="row" style="margin-top:8px"><button class="btn sm fill" id="stSave">保存</button><button class="btn sm" id="stDrop" hidden>放弃修改</button><button class="btn sm" id="stGo" ${f.id === d.current && STEPS.card === f.at ? 'disabled' : ''}>下次从这步贴</button><button class="btn sm" id="stVers">${STEPS.versions ? '收起旧版本' : '旧版本'}</button><button class="btn sm" id="stDelCard">删掉这步</button></div>` : ''}${vers}`);
  wireFlowSeg();
  const on = (id, fn) => { const el = $(id); if (el) el.onclick = () => fn(el); };
  const act = async (op, ...args) => { if (!await STEPS.save(true)) return null; const now = STEPS.flow(); const r = await STEPS.call(op, ...args.map(a => a === '@v' ? now.version : a)); if (STEPS.data) renderFlow(); return r; };
  $('#stFlows').onclick = async e => { const b = e.target.closest('[data-w]'); if (!b || !await STEPS.save(true)) return; Object.assign(STEPS, {id: b.dataset.w, card: 0, versions: null, mode: ''}); renderFlow(); };
  $$('#flowL [data-m]').forEach(b => b.onclick = async () => { if (!await STEPS.save(true)) return; STEPS.mode = b.dataset.m; renderFlow(); $('#stTitle').focus(); });
  $$('#flowL [data-slot]').forEach(s => s.onchange = () => act('assign', s.dataset.slot, s.value));
  on('#stTitleNo', () => { STEPS.mode = ''; renderFlow(); });
  on('#stTitleOk', async () => {
    const title = $('#stTitle').value, mode = STEPS.mode;
    const r = mode === 'rename' ? await STEPS.call('rename', f.id, f.version, title) : await STEPS.call('create', title, mode === 'copy' ? f.id : null);
    if (!r) return;
    if (r.made) Object.assign(STEPS, {id: r.made, card: 0, versions: null});
    STEPS.mode = ''; renderFlow();
  });
  on('#stDel', async b => { if (!armed(b, '再点一次删除')) return; STEPS.dirty = false; if (await STEPS.call('delete', f.id)) { Object.assign(STEPS, {id: null, card: 0, versions: null}); renderFlow(); } });
  on('#stBrief', async () => { if (await STEPS.save(true) && await STEPS.call('brief', f.id)) { renderFlow(); toast('复制好了，粘给 AI，再写上想改什么'); } });
  on('#stOpen', () => STEPS.call('open', f.id));
  $('#stChips') && ($('#stChips').onclick = async e => { const b = e.target.closest('[data-c]'); if (!b || !await STEPS.save(true)) return; STEPS.card = +b.dataset.c; renderFlow(); });
  on('#stAdd', async () => { if (await act('add_card', f.id, '@v', STEPS.card)) { STEPS.card = Math.min(STEPS.card + 1, STEPS.flow().cards.length - 1); renderFlow(); $('#stName').select(); } });
  if (!c) return;
  const touched = () => { STEPS.dirty = true; $('#stSave').textContent = '保存 •'; $('#stDrop').hidden = false; };
  if (typed) { [$('#stName').value, $('#stText').value] = typed; touched(); }
  else STEPS.base = {id: f.id, name: c.name, text: c.text};
  $('#stName').oninput = $('#stText').oninput = touched;
  on('#stDrop', () => { STEPS.dirty = false; STEPS.load(); });
  on('#stSave', async () => { if (await STEPS.save()) renderFlow(); });
  on('#stGo', () => act('go', f.id, STEPS.card));
  const move = async to => { if (await act('move_card', f.id, '@v', STEPS.card, to)) { STEPS.card = to; renderFlow(); } };
  on('#stUp', () => move(STEPS.card - 1));
  on('#stDown', () => move(STEPS.card + 1));
  on('#stDelCard', async b => { if (!armed(b, '再点一次删掉')) return; STEPS.dirty = false; await act('delete_card', f.id, '@v', STEPS.card); });
  on('#stVers', async () => { if (STEPS.versions) { STEPS.versions = null; return renderFlow(); } if (!await STEPS.save(true)) return; const v = await attempt(() => api('workflow', 'versions', f.id)); if (v) { STEPS.versions = v; renderFlow(); } });
  on('#stReset', async b => { if (!armed(b, '再点一次恢复')) return; STEPS.dirty = false; STEPS.versions = null; await act('reset', f.id); });
  $$('#flowR [data-v]').forEach(b => b.onclick = async () => { STEPS.dirty = false; STEPS.versions = null; if (await act('restore', f.id, b.dataset.v)) toast('恢复好了'); });
}
