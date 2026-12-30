"""Film one chapter of story.py in the real Studio, without a screen or a keyboard.

python film.py CHAPTER WORK_DIR    (WORK_DIR holds songs/, voice/, fonts/)
Writes WORK_DIR/film/<chapter>/: pictures with their time, the sound the app
made (sound.wav) and what the hands did (events.json). All times are those of
the audio clock, so picture, sound and hands stay together.
"""
import base64, bisect, json, os, random, sys, tempfile, threading, time, types, wave
from pathlib import Path

HERE = Path(__file__).resolve().parent; DESKTOP = HERE.parents[2] / "desktop"
SCALE, SIZE = 1.25, (1120, 760)
which, WORK = sys.argv[1], Path(sys.argv[2]).resolve()
os.environ.update(QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=str(SCALE), BABEAT_DATA_DIR=tempfile.mkdtemp(), QTWEBENGINE_DISABLE_SANDBOX="1",
                  QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox --disable-gpu --disable-audio-output --disable-dev-shm-usage --use-fake-device-for-media-stream")
# The page asks for Windows fonts; open ones stand in for them.
conf = Path(tempfile.mkdtemp()) / "fonts.conf"; alias = lambda a, b: f'<match target="pattern"><test name="family"><string>{a}</string></test><edit name="family" mode="assign" binding="strong"><string>{b}</string></edit></match>'
conf.write_text('<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig><include>/etc/fonts/fonts.conf</include>' + f"<dir>{WORK / 'fonts'}</dir>" + "".join(alias(a, "Noto Sans SC") for a in ("Segoe UI", "Microsoft YaHei UI", "sans-serif")) + "</fontconfig>", encoding="utf-8"); os.environ["FONTCONFIG_FILE"] = str(conf)
sys.dont_write_bytecode = True; sys.argv = ["studio_app.py"]; sys.path[:0] = [str(DESKTOP), str(HERE)]
import numpy as np
import padmap, services, story, test_services, voice


class Deps(test_services.FakeDeps):
    """No Windows and no keyboard here: the tests' stand-ins answer instead."""
    kmap = b"{}"
    def __init__(self, on_link=None): super().__init__(ai=""); self.docs = Path(tempfile.mkdtemp()); self.on_link = on_link
    def message(self, e, f): return str(e) if isinstance(e, (services.StudioError, ValueError)) else f
    def foreground(self): return {"hwnd": 1, "title": "", "exe": "notepad.exe"}
    def place(self, t): return (100, 100)
    def devices(self): return dict(mics=["EasyInput AI Microphone"], cables=[])
    def usb_keyboards(self): return [{"path": b"x"}]
    def battery(self, path=None): return 86
    def play(self, p): pass
    def stop_play(self): pass
    def kb_export(self, p): return self.kmap, "windows", False
    def kb_backup(self, d): pass
    def kb_patch(self, d, e): return b"ours"
    def kb_write(self, p, b, d): self.kmap = d
    def decode_sleep(self, d): return 30
    def decode_keys(self, d): return [dict(index=i, **padmap.decode(padmap.ACTIONS[a][2])) for i, a in enumerate(["voice", "bars", "edit", "again", "copy", "paste", "undo", "mute"])]


class Hook:
    last_typed = 0.0
    def __init__(self, *a): pass
    def set_bindings(self, b): pass
    def set_escape(self, on): pass
    def start(self): pass
    def stop(self): pass


sys.modules["deps_win"] = types.ModuleType("deps_win"); sys.modules["deps_win"].WinDeps = Deps
sys.modules["keyhelper"] = types.ModuleType("keyhelper"); sys.modules["keyhelper"].RemoteHook = Hook
import studio_app
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWidgets import QApplication

ERRORS = []; QWebEnginePage.javaScriptConsoleMessage = lambda self, level, msg, line, src: ERRORS.append((msg, line))
QApplication.setAttribute(Qt.AA_ShareOpenGLContexts); qt = QApplication(sys.argv); studio_app.load_fonts()
for f in (WORK / "fonts").glob("*.ttf"): QFontDatabase.addApplicationFont(str(f))
services.SETTLE_S = .05; app = studio_app.StudioApp(qt, True); app.window.resize(*SIZE)

# Everything that goes to the loudspeaker also goes to the recorder.
LISTEN = """window.FILM={parts:[],hubs:new Map()}; { const was=AudioNode.prototype.connect;
AudioNode.prototype.connect=function(to,...a){ if(to instanceof AudioDestinationNode){ let h=FILM.hubs.get(to.context); if(!h){ h=to.context.createGain(); FILM.hubs.set(to.context,h); was.call(h,to);} was.call(this,h,...a); return to;} return was.call(this,to,...a); };
FILM.start=async()=>{ const x=B.engine.ctx, u=URL.createObjectURL(new Blob([`registerProcessor('film',class extends AudioWorkletProcessor{constructor(){super();this.b=new Int16Array(16384);this.n=0;this.from=0;}
process(i){const a=i[0]; if(!this.n)this.from=currentFrame; for(let k=0;k<128;k++)for(let c=0;c<2;c++){const s=a.length?(a[c]||a[0])[k]:0; this.b[this.n++]=Math.max(-1,Math.min(1,s))*32767;} if(this.n===this.b.length){this.port.postMessage([this.from,this.b]);this.b=new Int16Array(16384);this.n=0;} return true;}})`],{type:'text/javascript'}));
await x.audioWorklet.addModule(u); const n=new AudioWorkletNode(x,'film',{channelCount:2,channelCountMode:'explicit',numberOfOutputs:0}); n.port.onmessage=e=>FILM.parts.push(e.data); was.call(FILM.hubs.get(x),n); FILM.on=true; };
FILM.take=()=>{ const p=FILM.parts.splice(0,24); if(!p.length) return ''; let s=''; for(const [,b] of p){ const u=new Uint8Array(b.buffer); for(let i=0;i<u.length;i+=8192) s+=String.fromCharCode.apply(null,u.subarray(i,i+8192)); } return p[0][0]+'|'+btoa(s); }; }
{ const all=navigator.mediaDevices.enumerateDevices.bind(navigator.mediaDevices); navigator.mediaDevices.enumerateDevices=async()=>(await all()).filter(d=>!/2|Default/.test(d.label)).map(d=>({deviceId:d.deviceId,groupId:d.groupId,kind:d.kind,label:d.kind==='audioinput'?'EasyInput AI Microphone':d.label})); }
document.head.insertAdjacentHTML('beforeend','<style>*{cursor:none!important}</style>');"""
KEYS = {**{f"pad{i}": 0x7F + i for i in range(8)}, "fx_down": 0x7C, "fx_up": 0x7D, "fx_next": 0x87}


class Player:
    def __init__(self, out):
        self.out = out; self.events = []; self.shots = []; self.clock = []; self.rolling = False; self.last = None; self.next = 0; self.synced = 0; self.until = 0; self.held = set(); self.mouse = (900, 500); self.sound = []; self.waiting = False; self.writers = []
        self.wait(lambda: self.js("!!S.settings"), 30); self.js(LISTEN); self.pause(.4)

    # --- time, picture, page ---
    def beat(self):
        qt.processEvents(); now = time.monotonic()
        if self.rolling and now >= self.next:
            self.next = now + 1 / 25; im = app.window.grab().toImage(); raw = bytes(im.constBits())
            if raw != self.last: self.last = raw; n = len(self.shots); self.shots.append(now); im.save(str(self.out / f"{n:05d}.jpg"), "JPG", 94)
        if now >= self.synced and not self.waiting: self.synced = now + .7; self.waiting = True; self.sync()
        time.sleep(.003)
    def sync(self):
        asked = time.monotonic()
        def back(v):
            self.waiting = False; got = time.monotonic()
            if v and got - asked < .03: self.clock.append(((asked + got) / 2, v))
        app.view.page().runJavaScript("typeof B==='object'&&B.engine&&B.engine.ctx&&B.engine.ctx.state==='running'?B.engine.ctx.currentTime:0", 0, back)
        app.view.page().runJavaScript("window.FILM&&FILM.on?FILM.take():''", 0, lambda v: v and self.sound.append(v))
    def pause(self, s):
        end = time.monotonic() + s
        while time.monotonic() < end: self.beat()
    listen = pause
    def wait(self, what, s=15):
        end = time.monotonic() + s
        while time.monotonic() < end:
            v = what()
            if v: return v
            self.beat()
        raise SystemExit(f"{which}: waited in vain; {self.js('$(`#toast`).textContent')} {ERRORS}")
    def js(self, code):
        box = []; app.view.page().runJavaScript(code, 0, box.append); end = time.monotonic() + 8
        while not box and time.monotonic() < end: self.beat()
        return box[0] if box else None
    def log(self, *what): self.events.append([time.monotonic(), *what])

    # --- what the voice and the captions do ---
    def title(self, name, about): self.rolling = True; self.log("title", name, about); self.pause(2.6)
    def say(self, text, voice_text=""):
        self.done(); f = WORK / "voice" / (voice.name(voice.spoken(voice_text or text)) + ".wav")
        with wave.open(str(f)) as w: long = w.getnframes() / w.getframerate()
        self.log("say", text, f.name, long); self.until = time.monotonic() + long
    def done(self):
        if self.until: self.pause(max(0, self.until + .28 - time.monotonic())); self.until = 0
    def show(self, text): self.log("show", text)

    # --- the keyboard ---
    def send(self, k, down): self.log("key", k, down); app.on_key(k, down, KEYS[k])
    def press(self, k, s=.09): self.send(k, True); self.pause(s); self.send(k, False)
    def key(self, n, s=.1): self.press(f"pad{n - 1}", s); self.pause(.03)
    def hold(self, n): self.send(f"pad{n - 1}", True)
    def free(self, n): self.send(f"pad{n - 1}", False)
    def knob(self): self.press("fx_next", .08); self.pause(.12)
    def turn(self, n, s=.6):
        k = "fx_up" if n > 0 else "fx_down"
        for _ in range(abs(n)): self.log("turn", 1 if n > 0 else -1); app.on_key(k, True, KEYS[k]); app.on_key(k, False, KEYS[k]); self.pause(s / abs(n))

    # --- the mouse ---
    def rect(self, sel):
        r = self.js(f"(()=>{{const e=document.querySelector({json.dumps(sel)}); if(!e) return ''; e.scrollIntoView({{block:'nearest'}}); const r=e.getBoundingClientRect(); return JSON.stringify([r.x,r.y,r.width,r.height])}})()")
        if not r: raise SystemExit(f"{which}: nothing at {sel}")
        return [v * SCALE for v in json.loads(r)]
    def point(self, sel, stay=0):
        x, y, w, h = self.rect(sel); to = (x + w * .6, y + h * .6); self.log("move", *self.mouse, *to); self.mouse = to; self.pause(.55 + stay)
    def click(self, sel): self.point(sel); self.log("click", *self.mouse); self.js(f"document.querySelector({json.dumps(sel)}).click()"); self.pause(.15)
    def box(self, sel, s): self.log("box", *self.rect(sel), s); self.pause(s)

    # --- the ways ---
    def on(self):
        if self.js("B.on"): return
        self.js("$('[data-mode=play]').click()"); self.opened()
    def opened(self): self.wait(lambda: self.js("B.on&&!B.busy&&!!B.engine&&!!B.engine.n")); self.js("FILM.start()"); self.wait(lambda: self.js("!!FILM.on"))
    def play_mode(self): self.point("[data-mode=play]"); self.log("click", *self.mouse); self.js("$('[data-mode=play]').click()"); self.opened()
    def way(self, name): self.on(); self.js(f"setLayer('{name}')"); self.pause(.3)
    def tempo(self, bpm): self.on(); self.js(f"setTempo({bpm})")
    def lit(self):
        k = self.js("WAYS.teach.state.phase==='wait'?GROOVES.lessonSteps(GROOVES.LESSONS[WAYS.teach.state.n])[WAYS.teach.state.at]:-1")
        if k is not None and k >= 0: self.key(int(k) + 1)
    def lesson(self, text, voice_text=""):
        self.knob(); self.wait(lambda: self.js("WAYS.teach.busy()"), 4); self.show("先听四下"); began = time.monotonic(); said = False; up = []
        while self.js("WAYS.teach.busy()"):
            due = self.js("(()=>{const t=clock()-outDelay()/1000+.012,m=WAYS.teach.state.notes.find(m=>m.hit===null&&!m.t&&m.at<=t); if(m){m.t=1; return m.key} return -1})()")
            if due is not None and due >= 0:
                if not said: said = True; self.show("跟着打"); self.first = time.monotonic()
                self.pause(random.uniform(0, .02)); self.send(f"pad{int(due)}", True); up.append((time.monotonic() + .08, f"pad{int(due)}"))
            while up and up[0][0] < time.monotonic(): self.send(up.pop(0)[1], False)
            if said and self.first and time.monotonic() - self.first > 6: self.first = 0; self.say(text, voice_text)
            self.beat()
        for _, k in up: self.send(k, False)
    def songs(self, *which_ones):
        names = sorted((WORK / "songs").glob("*.wav")); names.sort(key=lambda p: "夜车" not in p.name); app.add_songs([str(names[i]) for i in which_ones])
    def ready(self): self.wait(lambda: self.js("!!WAYS.deck.state.d[0]&&!!WAYS.deck.state.d[0].st&&!WAYS.deck.state.busy"), 40); self.pause(.3)
    def ready2(self): self.wait(lambda: self.js("!!WAYS.deck.state.d[1]&&!!WAYS.deck.state.d[1].st&&!WAYS.deck.state.busy"), 40); self.pause(.8)
    def cue(self, k): app.on_key("pad0", True, KEYS["pad0"]); app.on_key("pad0", False, KEYS["pad0"]); self.pause(.4); self.js(f"WAYS.deck.state.cue={k}"); app.on_key("pad1", True, KEYS["pad1"]); app.on_key("pad1", False, KEYS["pad1"]); self.pause(.4)
    def arrived(self): self.wait(lambda: self.js("WAYS.deck.state.lead===1"), 30)

    # --- drumming; notes are (beat, key) ---
    def hits(self, notes, start, one):
        """start: the audio clock at beat 0."""
        now = self.js("clock()"); base = time.monotonic() - now + start; todo = sorted([(base + b * one, True, k) for b, k in notes] + [(base + b * one + min(.1, one * .22), False, k) for b, k in notes], key=lambda x: x[0])
        for at, down, k in todo: self.pause(max(0, at - time.monotonic() - .004)); self.send(f"pad{k - 1}", down)
    def pattern(self, notes, bpm): self.hits(notes, self.js("clock()") + .3, 60 / bpm); self.pause(.7)
    def record(self, notes, beats, text):
        self.wait(lambda: self.js("!!L.rec"), 4); at = self.js("L.rec.at"); one = 60 / self.js("B.setup.bpm"); self.show("先数四下"); self.done(); self.wait(lambda: self.js("clock()") > at - .5, 12); self.show(text); self.hits(notes, at, one)
        self.wait(lambda: self.js("clock()") > at + (beats - .55) * one, 12); self.show("按旋钮：接上"); self.knob(); self.wait(lambda: self.js("L.rec===null&&L.tracks[0].state==='play'&&L.tracks[0].len>0"), 8)
    def overdub(self, notes, beats):
        self.wait(lambda: self.js("!!L.rec"), 4); r = json.loads(self.js("JSON.stringify([L.master.start/B.engine.ctx.sampleRate,L.master.len/B.engine.ctx.sampleRate,clock()])")); start = r[0] + (int((r[2] + .5 - r[0]) / r[1]) + 1) * r[1]
        self.show("等一圈开头"); self.wait(lambda: self.js("clock()") > start - .4, 14); self.show("叠一层低音"); self.hits(notes, start, r[1] / beats); self.wait(lambda: self.js("clock()") > start + r[1] * (1 - .4 / beats), 14); self.show("按旋钮：接上"); self.knob()
    def key_select(self, i): self.js(f"L.cur={i};renderGrid();paintLoops()")

    # --- the microphone: a made-up mouth in front of a made-up path ---
    def mic(self):
        self.wait(lambda: self.js("L.mic.on&&!L.mic.busy"), 10)
        self.js("""{const e=B.engine,x=e.ctx; e.voice.disconnect(); window.PATH=x.createDelay(1); PATH.delayTime.value=.12; PATH.connect(e.n.gain); const c=AudioNode.prototype.connect; AudioNode.prototype.connect=function(t,...a){ if(t===x.destination&&this.gain&&Math.abs(this.gain.value-.7)<1e-3) c.call(this,PATH); return c.call(this,t,...a); };
        const noise=x.createBuffer(1,x.sampleRate,x.sampleRate),d=noise.getChannelData(0); for(let i=0;i<d.length;i++) d[i]=Math.random()*2-1;
        window.mouth=(what,t)=>{ const out=x.createGain(); out.connect(PATH); out.connect(x.destination); const env=(g,v,at,len)=>{g.gain.setValueAtTime(0,at); g.gain.linearRampToValueAtTime(v,at+.004); g.gain.exponentialRampToValueAtTime(.001,at+len);};
          const hiss=(f,q,v,at,len)=>{const s=x.createBufferSource(),b=x.createBiquadFilter(),g=x.createGain(); s.buffer=noise; b.type='bandpass'; b.frequency.value=f; b.Q.value=q; env(g,v,at,len); s.connect(b).connect(g).connect(out); s.start(at,Math.random()*.5); s.stop(at+len+.02);};
          if(what==='boo'){ const o=x.createOscillator(),g=x.createGain(),b=x.createBiquadFilter(); o.type='triangle'; o.frequency.setValueAtTime(190,t); o.frequency.exponentialRampToValueAtTime(58,t+.11); b.type='lowpass'; b.frequency.value=420; env(g,.95,t,.24); o.connect(b).connect(g).connect(out); o.start(t); o.stop(t+.3); hiss(500,1,.5,t,.03); }
          if(what==='ts') hiss(7200,1.6,.9,t,.07); if(what==='tss') hiss(6400,1.2,.8,t,.26); if(what==='ka'){ hiss(1700,1.3,1.6,t,.11); hiss(3600,1.5,.9,t+.012,.13); } }; }""")
    def measured(self): self.wait(lambda: self.js("!L.mic.busy&&B.setup.mic.delay!==null"), 12); self.pause(1.2)
    def sing(self, text):
        self.wait(lambda: self.js("!!L.rec"), 4); self.done(); self.wait(lambda: self.js("clock()>L.rec.at-.6"), 12); self.show("开口！\n（" + text + "）"); beats = [(0, "boo"), (.5, "ts"), (1, "ka"), (1.5, "ts"), (1.75, "boo"), (2.5, "boo"), (3, "ka"), (3.5, "tss"), (4, "boo"), (4.5, "ts"), (5, "ka"), (5.5, "ts"), (5.75, "boo"), (6.25, "boo"), (6.5, "ts"), (7, "ka"), (7.5, "ka")]
        self.js("{const at=L.rec.at,one=60/B.setup.bpm,end=L.rec.end; for(const [b,w] of %s) if(!end||at+b*one<end-.05) mouth(w,at+b*one);}" % json.dumps(beats)); self.wait(lambda: self.js("L.rec===null"), 16); self.show("自动接上，开始循环")

    # --- done ---
    def cut(self):
        self.done(); self.pause(.5); self.log("end"); self.rolling = False; self.pause(.5)
        while True:
            v = self.js("FILM.take()")
            if not v: break
            self.sound.append(v)
        rate = int(self.js("B.engine.ctx.sampleRate")); parts = []
        for s in self.sound: f, b = s.split("|", 1); parts.append((int(f), np.frombuffer(base64.b64decode(b), "<i2")))
        parts.sort(key=lambda p: p[0]); first = parts[0][0]; pcm = np.concatenate([p[1] for p in parts])
        for (a, x), (b, _) in zip(parts, parts[1:]): assert a + len(x) // 2 == b, "a hole in the sound"
        with wave.open(str(self.out / "sound.wav"), "wb") as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm.tobytes())
        wall, ctx = [c[0] for c in self.clock], [c[1] for c in self.clock]
        def at(t):
            if t <= wall[0]: return ctx[0] - (wall[0] - t)
            if t >= wall[-1]: return ctx[-1] + (t - wall[-1])
            i = bisect.bisect(wall, t); k = (t - wall[i - 1]) / (wall[i] - wall[i - 1]); return ctx[i - 1] + k * (ctx[i] - ctx[i - 1])
        drift = max(abs((c - ctx[0]) - (w - wall[0])) for w, c in self.clock); zero = at(self.events[0][0])
        said = [(at(e[0]), e[4]) for e in self.events if e[1] == "say"]; late = [round(a + n - b, 2) for (a, n), (b, _) in zip(said, said[1:]) if a + n > b]
        if late: raise SystemExit(f"{which}: the audio clock fell behind, lines would overlap by {late} s; film it again when the computer is less busy")
        json.dump(dict(length=at(self.events[-1][0]) - zero, sound=first / rate - zero, shots=[at(t) - zero for t in self.shots], events=[[at(e[0]) - zero, *e[1:]] for e in self.events if e[0] >= self.events[0][0]]), open(self.out / "events.json", "w", encoding="utf-8"), ensure_ascii=False)
        print(which, f"{at(self.events[-1][0]) - zero:.1f} s, {len(self.shots)} pictures, clock drift {drift * 1000:.0f} ms, loudest {np.abs(pcm).max() / 32768:.2f}, page errors", ERRORS, flush=True)


chapter = next(c for c in story.CHAPTERS if c.__name__.startswith(which)); out = WORK / "film" / chapter.__name__; out.mkdir(parents=True, exist_ok=True)
for f in out.glob("*"): f.unlink()
random.seed(1); player = Player(out)
if not which.startswith("c01"): player.on()
chapter(player); player.cut(); app.studio.close(); os._exit(0)
