'use strict';
/* Browser preview: when index.html is opened outside Studio (no QWebChannel),
   this fake backend serves sample data so every page can be clicked through.
   Nothing here touches the microphone, clipboard, network APIs or the keyboard. */
(function () {
  const fontCss = ['anton', 'permanent-marker', 'rubik-spray-paint', 'rubik-wet-paint', 'sedgwick-ave-display',
    'zcool-qingke-huangyou', 'zhi-mang-xing'].map(f => `https://cdn.jsdelivr.net/npm/@fontsource/${f}/index.css`)
    .concat(['https://cdn.jsdelivr.net/npm/lxgw-wenkai-screen-webfont/style.css']);
  for (const href of fontCss) {
    const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = href; document.head.appendChild(l);
  }

  const FLOWS = {
    raw: {tag: 'RAW', name: '原话', desc: '只划掉口头禅，全在本地，不上网', prompt: null},
    clean: {tag: 'CLEAN', name: '润色', desc: '改错字、补标点，意思一个字不动；短句留在本机直接上屏', prompt: '修正下面口述里的错字、标点和口头禅。保留原意、语气和专有名词，不要增删观点。只返回修改后的正文。\n{{voice}}'},
    bars: {tag: 'BARS', name: '口播稿', desc: '按停顿分行，留住口语感', prompt: '把下面的口述整理成口播稿：\n- 去掉口头禅和重复，保留我的语气和口语感\n- 按说话的停顿分行，每行不超过 20 个字\n- 不添加我没说过的观点、数据或承诺\n只返回稿子正文，不要标题和解释。\n{{voice}}'},
    remix: {tag: 'REMIX', name: '翻译', desc: '说中文，出英文', prompt: 'Translate the following into natural, concise English. Keep product names. Return only the translation.\n{{voice}}'},
    dm: {tag: 'DM', name: '微信回复', desc: '短、自然、不乱许诺', prompt: '把下面的话整理成一条自然、简短的微信回复，保持原意，不添加承诺。只返回回复内容。\n{{voice}}'},
  };
  const ACTIONS = {
    voice: ['开麦说话', 'voice'], bars: ['BARS 口播稿', 'voice'], edit: ['AI 改选中', 'voice'],
    again: ['再贴一次', 'studio'], mute: ['会议静音', 'studio'], pause: ['暂停 / 继续录音', 'studio'],
    flow_prev: ['上一个笔法', 'studio'], flow_next: ['下一个笔法', 'studio'],
    step: ['流程 · 贴下一步', 'studio'], step_b: ['固定流程 A', 'studio'], step_c: ['固定流程 B', 'studio'],
    copy: ['复制', 'native'], paste: ['粘贴', 'native'], select_all: ['全选', 'native'], undo: ['撤销', 'native'],
    enter: ['回车', 'native'], backspace: ['退格', 'native'],
    hotkey: ['快捷键…', 'diy'], text: ['固定文字…', 'diy'], none: ['空着', 'diy'],
  };
  const pad = n => String(n).padStart(2, '0');
  const dayOf = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const now = Date.now();
  let nextId = 1;
  const entries = [];
  function add(minsAgo, app, dur, flow, raw, text, extra) {
    const d = new Date(now - minsAgo * 60000);
    entries.push(Object.assign({id: nextId++, ts: d.getTime() / 1000, day: dayOf(d), time: `${pad(d.getHours())}:${pad(d.getMinutes())}`,
      app, duration: dur, flow, raw, text, status: 'done', latency_ms: 420, audio: minsAgo < 1440}, extra || {}));
  }
  add(5, '口播稿-第12期.docx - Word', 72, 'bars', '嗯先说结论吧，这个键盘最有用的其实不是按键，是那颗麦克风。', '先说结论：\n这个键盘最有用的不是按键，\n是那颗麦克风。', {latency_ms: 1200});
  add(20, '微信', 6, 'clean', '好的那个明早十点我把稿子发你', '好的，明早十点我把稿子发你。', {latency_ms: 380});
  add(45, '腾讯会议 · 会中笔记', 21, 'raw', '蓝牙转发三十三秒断流需要复现一次记录时间点', '蓝牙转发 33 秒断流，需要复现一次，记录时间点。', {status: 'copied'});
  add(70, 'VS Code', 9, 'raw', '把扣得克斯的输出整理成任务清单', '把 Codex 的输出整理成任务清单。', {latency_ms: 300});
  add(90, '记事本', 4, 'clean', '嗯这段不要了', '', {status: 'cancel', latency_ms: null});
  add(1500, '口播稿-第11期', 220, 'bars', '今天不聊参数只聊一个问题', '今天不聊参数，\n只聊一个问题。');
  add(4400, '微信', 8, 'dm', '收到我晚点看', '收到，我晚点看。');

  const S2 = {
    settings: {trigger_mode: 'smart', default_flow: 'clean', paste_mode: 'paste', auto_enter: false, sounds: true, autostart: false,
      max_minutes: 30, meeting_mute_on_dictation: true, device: '', cable: '', ns: 2, agc: true, echo: false, delay: 100,
      rules: '扣得克斯 => Codex\n巴比特 => BabeaT', prompts: {}, onboarded: true,
      triggers: {F13: 'voice', F14: 'bars', F15: 'edit', F16: 'again', F17: 'mute', F18: 'pause', F19: 'flow_prev', F20: 'flow_next', F21: 'step', F22: 'step_b', F24: 'step_c', RWIN: 'voice', RALT: 'voice'},
      ai_url: 'https://api.deepseek.com/chat/completions', ai_model: 'deepseek-flash', ai_key: false,
      terms: 'BabeaT\nDeepSeek\n张姗', local_max_chars: 30, asr_language: 'auto', lights: true, ble_keepalive: true, knob_enter: true, auto_mic: true, meeting_ns: 1, meeting_agc: false,
      apps: {'wechat.exe': {flow: 'dm', paste: null}}, recent_apps: ['wechat.exe', 'code.exe', 'windowsterminal.exe']},
    meeting: {on: false, on_air: false, muted: false},
    snd: {boot: 'factory', slots: {key1: {name: 'kick-808', ms: 420}, press: {name: 'vinyl-scratch', ms: 610}}},
    kb: {usb: 1, read: false, platform: null, keys: null, busy: false, knob: null, sleep: null, studio_fw: null, link: 'off', battery: {percent: 82, usb: true, low: false}},
  };
  const factoryKeys = () => [['voice', '开麦（出厂 · 右 Win）', 'voice'], ['enter', '回车', 'native'], ['voice', '开麦（出厂 · 右 Alt）', 'voice'],
    ['backspace', '退格', 'native'], ['select_all', '全选', 'native'], ['copy', '复制', 'native'], ['paste', '粘贴', 'native'], ['undo', '撤销', 'native']]
    .map(([action, label, kind], index) => ({index, action, label, kind, param: ''}));

  const strip = t => t.replace(/^(嗯+|呃+|那个，?|就是，?)+/, '').replace(/([，。])(嗯+|呃+|那个，|就是，)/g, '$1');
  function rewrite(flow, raw) {
    const base = strip(raw);
    if (flow === 'bars') return base.split(/[，。]/).filter(Boolean).join('，\n') + '。';
    if (flow === 'remix') return '(预览) English version of: ' + base;
    if (flow === 'dm') return base.slice(0, 30);
    return base;
  }
  function today() {
    const d = dayOf(new Date()), list = entries.filter(e => e.day === d).sort((a, b) => b.ts - a.ts);
    const done = list.filter(e => e.status === 'done' || e.status === 'copied');
    const chars = done.reduce((n, e) => n + e.text.replace(/\s/g, '').length, 0);
    const lat = done.map(e => e.latency_ms).filter(x => x != null);
    return {date: d, entries: list, stats: {chars, count: done.length, minutes: Math.round(chars / 70), streak: 12,
      longest: Math.max(0, ...done.map(e => e.duration)), latency_ms: lat.length ? Math.round(lat.reduce((a, b) => a + b) / lat.length) : null}};
  }
  const find = id => entries.find(e => e.id === id);
  let levelTimer = null;

  const soundState = () => Object.assign({used: 42435, max: 524288, problem: null, keys: Object.keys(S2.snd.slots).some(k => k !== 'boot'), written: false, pending: true, job: null}, S2.snd);
  const API = {
    boot: () => ({version: '3.4.0 · 浏览器预览', terminals: ['windowsterminal.exe'], nav: location.hash.slice(1) || null, engine: {state: 'ready', msg: ''},
      settings: S2.settings, flows: FLOWS, edit_prompt: '按照我的口头指令修改下面这段文字。只返回修改后的完整文字，不要解释。\n指令：{{voice}}\n文字：\n{{selection}}',
      meeting: S2.meeting, keyboard: S2.kb, today: today(),
      devices: {mics: ['EasyInput AI Microphone', '麦克风阵列 (Realtek)', 'BabeaT Studio · 蓝牙键盘麦克风'], cables: ['CABLE Input (VB-Audio Virtual Cable)']},
      catalog: {actions: Object.fromEntries(Object.entries(ACTIONS).map(([k, [label, kind]]) => [k, {label, kind}])),
        categories: [['VOICE 语音', ['voice', 'bars', 'edit']], ['STUDIO', ['step', 'step_b', 'step_c', 'again', 'mute', 'pause', 'flow_prev', 'flow_next']],
          ['NATIVE 键盘原生', ['copy', 'paste', 'select_all', 'undo', 'enter', 'backspace']], ['DIY', ['hotkey', 'text', 'none']]],
        trigger_labels: {RWIN: '右 Win（出厂 KEY1）', RALT: '右 Alt（出厂 KEY3 / 电脑键盘）'}}}),
    today,
    history: ([day, q]) => entries.filter(e => (!day || e.day === day) && (!q || (e.text + e.raw).includes(q))).sort((a, b) => b.ts - a.ts),
    month: ([y, m]) => [...new Set(entries.filter(e => e.day.startsWith(`${y}-${pad(m)}-`)).map(e => +e.day.slice(-2)))],
    setSetting: ([k, v]) => { S2.settings[k] = v; return S2.settings; },
    setApiKey: () => { S2.settings.ai_key = true; return S2.settings; },
    copy: () => true,
    delete: ([id]) => { entries.splice(entries.indexOf(find(id)), 1); return true; },
    rewrite: ([id, flow]) => { const e = find(id); e.text = rewrite(flow, e.raw); e.flow = flow; return {id, text: e.text, flow, warn: null}; },
    retranscribe: ([id]) => ({id, raw: find(id).raw}),
    play: () => { throw new Error('预览模式不播放录音'); },
    stopPlay: () => true,
    testFlow: ([flow]) => { const raw = '嗯那个，大家好，今天我们来聊一下，就是，为什么我会自己做一个语音键盘。'; return {raw, text: rewrite(flow, raw), warn: null}; },
    meeting: ([on]) => {
      Object.assign(S2.meeting, {on, on_air: on, muted: false});
      clearInterval(levelTimer);
      if (on) levelTimer = setInterval(() => onEvent('meeting_level', JSON.stringify({v: S2.meeting.muted ? 0 : Math.random() * .5})), 120);
      return S2.meeting;
    },
    mute: () => { S2.meeting.muted = !S2.meeting.muted; return S2.meeting; },
    devices: () => API.boot().devices,
    kbRead: () => Object.assign(S2.kb, {read: true, platform: 'macos', keys: factoryKeys(), knob: 'scroll', sleep: 30, studio_fw: true}),
    kbSync: ([drafts]) => {
      for (const [i, d] of Object.entries(drafts)) {
        if (i === 'knob' || i === 'sleep') { S2.kb[i] = d.action; continue; }
        const label = d.action === 'hotkey' ? d.param : d.action === 'text' ? '固定文字' : ACTIONS[d.action][0];
        S2.kb.keys[+i] = {index: +i, action: d.action, label, kind: ACTIONS[d.action][1], param: d.param};
      }
      return S2.kb;
    },
    kbWindows: () => Object.assign(S2.kb, {platform: 'windows'}),
    sounds: () => soundState(),
    soundPut: ([slot, name, pcm]) => { S2.snd.slots[slot] = {name, ms: Math.round(atob(pcm).length / 96)}; if (slot === 'boot') S2.snd.boot = 'file'; return soundState(); },
    soundClear: ([slot]) => { delete S2.snd.slots[slot]; return soundState(); },
    soundBoot: ([mode]) => { S2.snd.boot = mode; return soundState(); },
    soundPlay: () => { throw new Error('预览模式不放键盘声音'); },
    soundWrite: () => { throw new Error('预览模式不写键盘'); },
    soundCancel: () => true,
    playMode: ([on]) => ({on, keys: 'off', note: on ? '浏览器预览：用电脑键盘打' : '', waiting: false}),
    pageReady: () => true,
    painted: () => true,
    beats: () => ({setup: S2.beats || null, samples: {}}),
    songs: () => [], sessions: () => [], songsPick: () => { throw new Error('浏览器预览里不能选歌'); }, songLearn: () => true, songRemove: () => [],
    beatsSave: ([setup]) => { S2.beats = setup; return true; },
    beatOut: () => { throw new Error('预览模式不存文件'); },
    beatAdd: () => { throw new Error('预览模式不存文件'); },
    reloadEngine: () => ({state: 'ready', msg: ''}),
    pasteEntry: () => { throw new Error('预览模式不能贴到别的窗口'); },
    exportDay: () => { throw new Error('预览模式不写文件'); },
    addTerm: ([w]) => { S2.settings.terms += '\n' + w; return S2.settings; },
    compareLanguage: ([id]) => ['auto', 'zh', 'yue', 'en'].map(language => ({language, text: find(id).raw})),
    workflow: ([op]) => {
      if (op !== 'view') throw new Error('预览模式不改流程文件');
      return {folder: '', current: 'demo', keys: {}, made: null, flows: [{id: 'demo', title: '示例流程', note: '', version: '1', at: 1, builtin: false, problems: [],
        cards: [{name: '开场', text: '你是我的写作搭档。'}, {name: '大纲', text: '现在做第 1 步：列大纲。'}, {name: '成稿', text: '现在做第 2 步：写成稿。'}]}]};
    },
    setup: () => ({models: false, cable: false, autostart: false, speaker_is_cable: false, usb: 1, link: 'off', key: true, where: 'C:\\Users\\你\\AppData\\Local\\BabeaVoice\\Models', inside: '', other: null, job: null, notes: {}, seen: true}),
    exportAll: () => { throw new Error('预览模式不存文件'); }, importAll: () => { throw new Error('预览模式不读文件'); },
    checkUpdate: () => ({new: false, version: '3.3.0'}), openDownloads: () => true,
    exportLog: () => { throw new Error('预览模式没有日志'); },
    openData: () => { throw new Error('预览模式没有数据文件夹'); },
  };
  window.previewApi = (method, args) => new Promise((res, rej) => setTimeout(() => {
    try { res(JSON.parse(JSON.stringify(API[method](args)))); } catch (e) { rej(e); }
  }, 120));

  /* Simulated dictation so TODAY / TAPES update like the real app. */
  const samples = [
    ['bars', '口播稿-第12期.docx - Word', '嗯那个，大家好，今天我们来聊一下，为什么我会自己做一个语音键盘。'],
    ['clean', '微信', '呃好的没问题，周五之前给你。'],
    ['raw', 'VS Code', '把这个函数拆成两个，一个只负责读配置。'],
  ];
  let k = 0;
  const btn = document.createElement('button');
  btn.textContent = '▶ 模拟一次听写（预览）';
  btn.style.cssText = 'position:fixed;left:24px;bottom:58px;z-index:98;font:15px var(--hand);padding:8px 14px;background:#D8FF3E;color:#111;border:2px solid #111;box-shadow:3px 3px 0 #111;cursor:pointer;transform:rotate(-1.5deg)';
  btn.onclick = () => {
    const [flow, app, raw] = samples[k++ % samples.length];
    add(0, app, 4 + k, flow, raw, rewrite(flow, raw));
    toast(`塞进《${app}》了 · ${flow.toUpperCase()}（真实应用里这里是底部的胶带悬浮条）`);
    onEvent('session', JSON.stringify({state: 'done'}));
  };
  document.body.appendChild(btn);
})();
