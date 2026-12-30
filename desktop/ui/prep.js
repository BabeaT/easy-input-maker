'use strict';
/* RULES page, second half: what this computer still needs, moving to another
   one, and new versions. Python does the work (prepare.py, moving.py). */
const PREP = {
  page: false, d: null, update: null,
  async call(op) {
    const r = await attempt(() => api('setup', op));
    if (r) { this.d = r; S.settings.autostart = r.autostart; if (this.shown()) renderPrep(); }
    return r;
  },
  shown() { return this.page && current === 'rules'; },
  open() { this.page = true; this.d = null; showTab('rules'); },
  /* A new computer starts here, once. One that has everything is left alone. */
  async first() {
    if (!S.settings || S.settings.onboarded) return;
    const r = await attempt(() => api('setup', 'seen'));
    if (r && !(r.models && r.cable)) this.open();
  },
  news(job) {
    if (!this.d) return;
    this.d.job = job;
    if (!job) { if (this.shown()) this.call('look'); else this.d = null; return; }
    const t = this.shown() && $('#pjText');
    if (!t) { if (this.shown()) renderPrep(); return; }
    t.textContent = this.words(job);
    $('#pjBar').style.width = (job.total ? job.done * 100 / job.total : 0) + '%';
  },
  words(j) {
    const mb = n => Math.round(n / 1e6);
    return j.what === '下载' && j.total ? `下载 ${mb(j.done)} / ${mb(j.total)} MB` : j.what + '…';
  },
  moved(p) {
    if (!p.ok) return toast(p.error, true);
    STEPS.data = null; STEPS.dirty = false;
    toast(`导入好了：${p.settings} 项设置、${p.flows} 个流程${p.left ? `，${p.left} 项没认出来，跳过了` : ''}。DeepSeek Key 要重新填`);
    if (this.shown()) this.call('look');
  },
};
const rulesSeg = prep => `<div class="seg" id="rulesSeg" style="max-width:320px;margin-bottom:10px"><button data-p="" class="${prep ? '' : 'on'}">规矩</button><button data-p="1" class="${prep ? 'on' : ''}">装机</button></div>`;
function wireRulesSeg() {
  $('#rulesSeg').onclick = e => { const b = e.target.closest('[data-p]'); if (!b) return; PREP.page = !!b.dataset.p; PREP.d = null; renderRules(); };
}
function renderPrep() {
  const head = `${h2('RULES', '装机')}${rulesSeg(true)}`, d = PREP.d;
  if (!d) { fill('#rulesL', `${head}<p class="empty">正在检查这台电脑…</p>`); fill('#rulesR', ''); wireRulesSeg(); PREP.call('look'); return; }
  const j = d.job, busy = j ? 'disabled' : '';
  const row = (id, ok, name, text, buttons) => `<div class="card" style="margin-bottom:10px;background:#fff">
    <div class="row"><span style="font:20px var(--hand);color:${ok ? 'var(--ink)' : 'var(--rec)'}">${ok ? '✓' : '✗'}</span><b style="font:17px var(--hand)">${name}</b></div>
    <p class="sub" style="margin:4px 0">${text}</p>
    ${j && j.id === id ? `<div style="height:8px;border:2px solid var(--ink);margin:6px 0"><i id="pjBar" style="display:block;height:100%;background:var(--ink);width:${j.total ? j.done * 100 / j.total : 0}%"></i></div><div class="row"><span id="pjText" style="font:13px var(--mono)">${esc(PREP.words(j))}</span>${j.what === '下载' ? '<button class="btn sm" data-op="stop">停下</button>' : ''}</div>`
      : `${d.notes[id] ? `<p class="sub" style="margin:4px 0"><span class="hl">${esc(d.notes[id])}</span></p>` : ''}<div class="row">${buttons}</div>`}</div>`;
  const b = (op, label, fill) => `<button class="btn sm ${fill ? 'fill' : ''}" data-op="${op}" ${busy}>${label}</button>`;
  const kb = d.usb || d.link === 'ready';
  fill('#rulesL', `${head}<p class="sub">换了新电脑，从上往下把 ✗ 变成 ✓ 就能用。</p>
    ${d.inside ? row('inside', false, `现在是从 ${esc(d.inside)} 里打开的`, 'Windows 会把这次存的设置和模型放进它的私人文件夹，平时双击打开就看不到。先退出 Studio，再双击图标打开。', '') : ''}
    ${row('models', d.models, '语音识别', (d.models ? '模型在这台电脑上，断网也能识别。' : '要下载约 300 MB，断了会接着下。') + (d.where ? `<br><span style="font:12px var(--mono);word-break:break-all">位置：${esc(d.where)}</span>` : ''), d.models ? '' : b('models', '下载并装好', 1) + b('by_hand', '太慢？自己下'))}
    ${!d.models ? '<p class="sub" style="margin:-4px 0 10px">自己下：浏览器会下两个文件，下完放进打开的文件夹，再点「下载并装好」。</p>' : ''}
    ${row('cable', d.cable, '虚拟声卡 VB-CABLE', d.cable ? '蓝牙开会用它。会议软件的麦克风选「CABLE Output」。' : '走蓝牙开会才需要。从作者官网下载并核对签名，然后在它的窗口里点「Install Driver」，Windows 会问你两次，最后重启电脑。', d.cable ? '' : b('cable', '下载并安装', 1) + b('cable_page', '去官网'))}
    ${d.speaker_is_cable ? row('speaker', false, '电脑没声音？', '默认扬声器变成了虚拟声卡，改回你的音箱或耳机。', b('sound', '打开声音设置', 1)) : ''}
    ${row('kb', kb, '键盘', d.usb ? 'USB 接好了。' : kb ? '蓝牙连好了。' : '插上 USB 线，或者在 Windows 蓝牙设置里配对一次。', kb ? '' : b('bluetooth', '打开蓝牙设置', 1))}
    <div class="card" style="background:#fff">${chk('autostart', '开机自动放进托盘', '走蓝牙开会，Studio 要在后台开着')}${d.key ? '' : '<p class="sub" style="margin:6px 0 0">想用 AI 改稿，再去 FLOW 填 DeepSeek Key。</p>'}</div>`);
  const u = PREP.update;
  fill('#rulesR', `<div style="font:400 18px var(--display);letter-spacing:1px">MOVE <span style="font:17px var(--hand)">换电脑</span></div>
    <p class="sub">一个文件带走设置、词库、流程、每个软件的规矩、娱乐模式存的局和键盘声音。键位存在键盘里，不用搬。</p>
    <p class="sub">不会带走：DeepSeek Key、录音和说过的文字。<b>文件里有你的提示词，别公开发。</b></p>
    <div class="row"><button class="btn sm fill" id="mvOut">导出</button><button class="btn sm" id="mvIn">导入</button></div>
    <p class="sub">导入会换掉这台电脑现在的设置，换之前自动留一份备份。</p>
    ${d.other ? `<div class="card" style="background:#fff;margin-top:8px"><b style="font:17px var(--hand)">还有一份 Studio 数据</b><p class="sub" style="margin:4px 0">在 ${esc(d.other.who || '另一个文件夹')} 里，最后改动 ${esc(d.other.when)}。从那边打开 Studio 或让 AI 改流程时，存到了那里，这边看不到。</p><div class="row"><button class="btn sm" id="mvTake">把设置和流程拿过来</button></div></div>` : ''}
    <div style="font:400 18px var(--display);letter-spacing:1px;margin-top:22px">UPDATE <span style="font:17px var(--hand)">新版本</span></div>
    <p class="sub">现在是 ${esc(S.version)}。${!u ? '' : u.new ? `<span class="hl">有新版 ${esc(u.version)}</span>。下载后直接装，设置和流程都留着。` : '已经是最新的。'}</p>
    <div class="row"><button class="btn sm ${u && u.new ? '' : 'fill'}" id="upCheck">检查更新</button>${u && u.new ? '<button class="btn sm fill" id="upGo">去下载</button>' : ''}</div>
    ${d.speaker_is_cable || !d.cable ? '' : '<p class="sub" style="margin-top:22px">装完虚拟声卡后电脑没声音，多半是默认扬声器被换了。<button class="btn sm" data-op="sound">打开声音设置</button></p>'}`);
  wireRulesSeg();
  $$('#s-rules [data-op]').forEach(x => x.onclick = () => PREP.call(x.dataset.op));
  $('#mvOut').onclick = async () => { const r = await attempt(() => api('exportAll')); if (r) toast(`存到「文档 / BabeaT / ${r.name}」了`); };
  const take = $('#mvTake');
  if (take) take.onclick = async () => {
    if (!take.dataset.armed) { take.dataset.armed = 1; take.textContent = '会换掉现在的设置，再点一次'; return; }
    take.disabled = true;
    const r = await attempt(() => api('takeOver'));
    if (r) PREP.moved(Object.assign({ok: true}, r)); else renderPrep();
  };
  $('#mvIn').onclick = () => attempt(() => api('importAll'));
  $('#upCheck').onclick = async () => { $('#upCheck').textContent = '在查…'; PREP.update = await attempt(() => api('checkUpdate')); renderPrep(); };
  const go = $('#upGo'); if (go) go.onclick = () => attempt(() => api('openDownloads'));
}
