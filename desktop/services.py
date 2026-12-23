"""BabeaT Studio core: dictation sessions, flows, history, meeting and keyboard.

Qt-free. Every effect on the outside world (microphone, recognizer, clipboard,
network, HID, sounds, registry) goes through ``deps`` so the whole loop can be
tested with fakes. ``emit(kind, payload)`` is called from worker threads; the
UI layer must marshal it to its own thread. User text is never logged.
"""
import queue
import threading
import time
from datetime import date

import numpy as np

import flows
import padmap
import voice_core as core
from history import History

RATE = 16000


class StudioError(Exception):
    """Static, privacy-safe message for the UI."""


class _Error:
    def __init__(self, exc):
        self.exc = exc


class Prefetch:
    """Start pulling a capture generator immediately on its own thread.

    Capture generators only open the microphone when first iterated; this
    makes audio flow from the key press on, even while the model still loads.
    """
    _END = object()

    def __init__(self, gen, limit=6000):
        self.gen = gen
        self.q = queue.Queue(limit)
        self.thread = threading.Thread(target=self._pump, name="studio-capture", daemon=True)
        self.thread.start()

    def _pump(self):
        try:
            for item in self.gen:
                self.q.put(item)
        except BaseException as exc:  # handed to the consumer
            self.q.put(_Error(exc))
        finally:
            self.q.put(self._END)

    def __iter__(self):
        while True:
            item = self.q.get()
            if item is self._END:
                return
            if isinstance(item, _Error):
                raise item.exc
            yield item


class Session:
    def __init__(self, action, flow, target):
        self.action = action
        self.flow = flow
        self.target = target
        self.stop = threading.Event()
        self.cancelled = False
        self.started = time.monotonic()
        self.stopped_at = None
        self.selection = None
        self.selection_done = threading.Event()


class Meeting:
    def __init__(self, studio):
        self.studio = studio
        self.running = False
        self.on_air = False
        self.muted = False
        self.taps = []
        self.stop_event = threading.Event()
        self.thread = None

    def gate(self):
        if self.muted:
            return True
        return bool(self.studio.session) and self.studio.cfg.get("meeting_mute_on_dictation", True)

    def start(self):
        if self.running and self.stop_event.is_set() and self.thread:
            self.thread.join(3)  # previous meeting still shutting down
        if self.running:
            return
        s = self.studio
        source = s.source()
        opts = s.audio_options()
        if not opts.get("cable"):
            raise StudioError("没找到 VB-CABLE，请先安装并在 LIVE 页选择 CABLE Input")
        self.stop_event = threading.Event()
        self.running, self.on_air = True, False

        def ready():
            self.on_air = True
            s.emit("meeting", s.meeting_state())

        def level(peak):
            if s.session:
                s.emit("level", {"v": min(1.0, peak)})
            s.emit("meeting_level", {"v": 0.0 if self.gate() else min(1.0, peak)})

        def run():
            error = None
            try:
                for _ in s.deps.capture(source, self.stop_event, opts, level, meeting=True,
                                        on_air=ready, gate=self.gate, taps=self.taps):
                    pass
            except Exception as exc:
                error = s.deps.message(exc, "会议转发中断，请检查麦克风和 VB-CABLE")
            finally:
                self.running = self.on_air = False
                s.emit("meeting", dict(s.meeting_state(), error=error))

        self.thread = threading.Thread(target=run, name="studio-meeting", daemon=True)
        self.thread.start()
        s.emit("meeting", s.meeting_state())

    def stop(self):
        self.stop_event.set()

    def tap(self, stop):
        """Yield 100 ms chunks from the running meeting stream until ``stop``."""
        q = queue.Queue(6000)
        self.taps.append(q)
        try:
            batch = []
            while self.running:
                try:
                    block = q.get(timeout=0.1)
                except queue.Empty:
                    if stop.is_set():
                        break
                    continue
                batch.append(block)
                if len(batch) == 10:
                    yield np.concatenate(batch)
                    batch = []
                if stop.is_set() and q.empty():
                    break
            if batch:
                yield np.concatenate(batch)
        finally:
            if q in self.taps:
                self.taps.remove(q)


class Studio:
    def __init__(self, emit, deps, data_dir=None):
        self.emit = emit
        self.deps = deps
        self.cfg = core.settings()
        self.history = History(data_dir or core.DATA, audio_hours=24)
        self.engine = None
        self.engine_state, self.engine_msg = "loading", ""
        self.engine_ready = threading.Event()
        self.session = None
        self.meeting = Meeting(self)
        self.kb = dict(path=None, baseline=None, keys=None, platform=None, usb=0, busy=False)
        self.closed = threading.Event()

    # ---------- lifecycle ----------
    def start(self):
        self._start_engine()
        threading.Thread(target=self._housekeeping, name="studio-house", daemon=True).start()

    def _start_engine(self):
        self.engine_ready.clear()
        self.engine_state, self.engine_msg = "loading", ""
        self.emit("engine", self.engine_status())
        threading.Thread(target=self._load_engine, name="studio-engine", daemon=True).start()

    def close(self):
        self.closed.set()
        self.meeting.stop()
        if self.session:
            self.cancel()

    def _load_engine(self):
        try:
            rec = self.deps.recognizer()
            try:
                rec.warm()
            except Exception:
                pass
            self.engine = rec
            self.engine_state, self.engine_msg = "ready", rec.notice or ""
        except Exception as exc:
            self.engine_state = "error"
            self.engine_msg = self.deps.message(exc, "模型加载失败，请运行 setup-models.ps1")
        finally:
            self.engine_ready.set()
            self.emit("engine", self.engine_status())

    def _housekeeping(self):
        while not self.closed.is_set():
            try:
                self.history.purge_audio()
            except Exception:
                pass
            try:
                n = len(self.deps.usb_keyboards())
                if n != self.kb["usb"]:
                    self.kb["usb"] = n
                    if not n:
                        self.kb.update(path=None, baseline=None, keys=None)
                    self.emit("keyboard", self.keyboard_state())
            except Exception:
                pass
            self.closed.wait(4)

    def engine_status(self):
        return dict(state=self.engine_state, msg=self.engine_msg)

    # ---------- settings ----------
    def triggers(self):
        return padmap.DEFAULT_TRIGGERS | {k: v for k, v in (self.cfg.get("triggers") or {}).items()}

    def source(self):
        name = self.cfg.get("device") or self.deps.default_source()
        if not name:
            raise StudioError("没有找到麦克风，请在 RULES 页选择")
        return name

    def audio_options(self):
        c = self.cfg
        return dict(ns=int(c.get("ns", 2)), agc=bool(c.get("agc", True)), echo=bool(c.get("echo", False)),
                    delay=int(c.get("delay", 100)), cable=c.get("cable") or self.deps.default_cable() or "")

    def set_setting(self, key, value):
        allowed = {"trigger_mode", "default_flow", "triggers", "paste_mode", "auto_enter", "sounds",
                   "autostart", "max_minutes", "meeting_mute_on_dictation", "device", "cable", "ns",
                   "agc", "echo", "delay", "rules", "ai_url", "ai_model", "prompts", "onboarded"}
        if key not in allowed:
            raise StudioError("未知设置")
        if key == "rules":
            core.correct("", value)  # raises ValueError on bad lines
        if key == "default_flow" and value not in flows.FLOWS:
            raise StudioError("未知笔法")
        if key == "prompts":
            for flow, text in (value or {}).items():
                if text and "{{voice}}" not in text:
                    raise StudioError("提示词必须包含 {{voice}}")
        if key == "autostart":
            self.deps.set_autostart(bool(value))
        self.cfg[key] = value
        core.save(self.cfg)
        self.emit("settings", self.public_settings())

    def public_settings(self):
        keys = ("trigger_mode", "default_flow", "paste_mode", "auto_enter", "sounds", "autostart",
                "max_minutes", "meeting_mute_on_dictation", "device", "cable", "ns", "agc", "echo",
                "delay", "rules", "prompts", "onboarded")
        out = {k: self.cfg.get(k) for k in keys}
        out["triggers"] = self.triggers()
        out["ai_url"] = self.cfg.get("ai_url") or flows.DEFAULT_URL
        out["ai_model"] = self.cfg.get("ai_model") or flows.DEFAULT_MODEL
        out["ai_key"] = bool(self.deps.read_key(out["ai_url"]))
        return out

    def set_api_key(self, secret):
        url = self.cfg.get("ai_url") or flows.DEFAULT_URL
        if not secret.strip():
            raise StudioError("Key 不能为空")
        self.deps.write_key(url, secret.strip())
        self.emit("settings", self.public_settings())

    # ---------- dictation ----------
    def start_session(self, action):
        if self.session:
            return
        if self.engine_ready.is_set() and self.engine is None:
            self._start_engine()
        flow = {"bars": "bars", "edit": "edit"}.get(action, self.cfg.get("default_flow") or "clean")
        s = Session(action, flow, self.deps.foreground())
        self.session = s
        if self.cfg.get("sounds", True):
            self.deps.cue("kick")
        if action == "edit":
            def grab():
                try:
                    s.selection = self.deps.copy_selection()
                finally:
                    s.selection_done.set()
            threading.Thread(target=grab, daemon=True).start()
        else:
            s.selection_done.set()
        self.emit("session", dict(state="rec", flow=flow, tag=flows.FLOWS.get(flow, {}).get("tag", "EDIT"),
                                  app=self.deps.label(s.target)))
        threading.Thread(target=self._run, args=(s,), name="studio-session", daemon=True).start()

    def stop_session(self):
        s = self.session
        if s and not s.stop.is_set():
            s.stopped_at = time.monotonic()
            s.stop.set()
            if self.cfg.get("sounds", True):
                self.deps.cue("snare")

    def cancel(self):
        s = self.session
        if s:
            s.cancelled = True
            s.stopped_at = time.monotonic()
            s.stop.set()

    def _chunks(self, s):
        if self.meeting.running:
            return Prefetch(self.meeting.tap(s.stop))
        return Prefetch(self.deps.capture(self.source(), s.stop, self.audio_options(),
                                          lambda v: self.emit("level", {"v": min(1.0, v)})))

    def _run(self, s):
        recorded = []
        limit = max(1, int(self.cfg.get("max_minutes") or 30)) * 60

        def tee(chunks):
            for c in chunks:
                recorded.append(c)
                if time.monotonic() - s.started > limit and not s.stop.is_set():
                    self.emit("limit", {})
                    s.stopped_at = time.monotonic()
                    s.stop.set()
                yield c

        try:
            chunks = self._chunks(s)
            if not self.engine_ready.wait(90) or self.engine is None:
                s.stop.set()
                raise StudioError(self.engine_msg or "识别模型还没准备好")
            text = core.transcribe(self.engine, tee(chunks),
                                   lambda p: self.emit("preview", {"text": p}) if p else None)
            duration = sum(len(c) for c in recorded) / RATE
            pcm = None
            if recorded:
                pcm = (np.clip(np.concatenate(recorded), -1, 1) * 32767).astype("<i2").tobytes()
            if s.cancelled:
                self.history.add(app=self.deps.label(s.target), duration=duration, flow=s.flow,
                                 raw=text, text="", status="cancel", pcm=pcm)
                self.emit("session", dict(state="cancelled"))
                return
            try:
                text = core.correct(text, self.cfg.get("rules", ""))
            except ValueError:
                pass
            if not text.strip():
                self.emit("session", dict(state="empty"))
                return
            out, warn = self._apply_flow(s.flow, text, s)
            try:
                result = self.deps.insert(out, s.target, self.cfg.get("paste_mode", "paste"),
                                          bool(self.cfg.get("auto_enter")))
            except Exception:
                result = "failed"  # keep the text in TAPES even if the clipboard misbehaves
            latency = int((time.monotonic() - (s.stopped_at or time.monotonic())) * 1000)
            status = {"pasted": "done", "copied": "copied"}.get(result, "failed")
            entry = self.history.add(app=self.deps.label(s.target), duration=duration, flow=s.flow,
                                     raw=text, text=out, status=status, latency_ms=latency, pcm=pcm)
            self.emit("session", dict(state="done" if result == "pasted" else "warn", result=result,
                                      chars=len("".join(out.split())), app=self.deps.label(s.target),
                                      warn=warn, id=entry, latency_ms=latency))
        except Exception as exc:
            self.emit("session", dict(state="error", msg=self.deps.message(exc, "听写失败，请检查麦克风")))
        finally:
            s.stop.set()  # never leave the microphone open after an error
            self.session = None
            self.emit("session_end", {})

    def _apply_flow(self, flow, raw, session=None):
        """Returns (text, warning or None). Never raises for AI problems."""
        if flow == "raw":
            return flows.strip_fillers(raw) or raw, None
        selection = None
        if flow == "edit":
            if session:
                session.selection_done.wait(1.5)
                selection = session.selection
            if not selection:
                return flows.strip_fillers(raw) or raw, "没选中文字，已按原话输入"
        url = self.cfg.get("ai_url") or flows.DEFAULT_URL
        key = self.deps.read_key(url)
        if not key:
            return flows.strip_fillers(raw) or raw, "还没填 DeepSeek Key，先贴原话"
        try:
            prompt = flows.render_prompt(flow, raw, self.cfg.get("prompts"), selection)
        except ValueError:
            return flows.strip_fillers(raw) or raw, "提示词缺少 {{voice}}，先贴原话"
        live = session is not None  # only a live dictation drives the capsule
        if live:
            self.emit("session", dict(state="busy", flow=flow))
        try:
            text = self.deps.stream_chat(url, key, self.cfg.get("ai_model") or flows.DEFAULT_MODEL, prompt,
                                         on_delta=(lambda t: self.emit("ai_delta", {"text": t})) if live else None)
            return text, None
        except Exception:
            return flows.strip_fillers(raw) or raw, "AI 没响应，先贴原话"

    # ---------- history actions ----------
    def paste_again(self):
        last = self.history.last()
        if not last or not last["text"]:
            self.emit("toast", {"msg": "还没有可以再贴的内容", "kind": "warn"})
            return
        target = self.deps.foreground()
        try:
            res = self.deps.insert(last["text"], target, self.cfg.get("paste_mode", "paste"), False)
        except Exception:
            res = "failed"
        self.emit("again", {"result": res, "chars": len(last["text"])})

    def copy_entry(self, entry_id):
        e = self.history.get(entry_id)
        if not e:
            raise StudioError("记录不存在")
        self.deps.set_clipboard(e["text"] or e["raw"])

    def rewrite(self, entry_id, flow):
        e = self.history.get(entry_id)
        if not e or flow not in flows.FLOWS:
            raise StudioError("记录或笔法无效")
        out, warn = self._apply_flow(flow, e["raw"] or e["text"])
        self.history.update_text(entry_id, out, flow)
        return dict(id=entry_id, text=out, flow=flow, warn=warn)

    def retranscribe(self, entry_id):
        pcm = self.history.read_pcm(entry_id)
        if not pcm:
            raise StudioError("录音已消磁（只保留 1 天）")
        if not self.engine_ready.wait(30) or self.engine is None:
            raise StudioError("识别模型还没准备好")
        samples = np.frombuffer(pcm, "<i2").astype(np.float32) / 32768
        raw = self.engine.sentence(samples)
        self.history.update_raw(entry_id, raw)
        return dict(id=entry_id, raw=raw)

    def today(self):
        d = date.today()
        return dict(date=d.isoformat(), stats=self.history.stats(d),
                    entries=self.history.list(day=d.isoformat(), limit=50))

    # ---------- meeting ----------
    def meeting_state(self):
        m = self.meeting
        return dict(on=m.running, on_air=m.on_air, muted=m.muted)

    def set_meeting(self, on):
        if on:
            self.meeting.start()
        else:
            self.meeting.stop()

    def toggle_mute(self):
        self.meeting.muted = not self.meeting.muted
        self.emit("meeting", self.meeting_state())

    # ---------- keyboard (USB) ----------
    def keyboard_state(self):
        k = self.kb
        return dict(usb=k["usb"], read=k["keys"] is not None, platform=k["platform"], keys=k["keys"],
                    busy=k["busy"])

    def _kb_path(self):
        devices = self.deps.usb_keyboards()
        if len(devices) != 1:
            raise StudioError("请用 USB 连接唯一的一块 EasyInput 键盘")
        return devices[0]["path"]

    def _kb_job(self, work):
        if self.kb["busy"]:
            raise StudioError("正在和键盘通信，请稍等")
        if self.session:
            raise StudioError("先结束听写再改键位")
        self.kb["busy"] = True
        try:
            path = self._kb_path()
            data, platform, factory = work(path)
            keys = self.deps.decode_keys(data)
            self.kb.update(path=path, baseline=(data, platform, factory), keys=keys, platform=platform)
        finally:
            self.kb["busy"] = False
        return self.keyboard_state()  # after busy is cleared, so the UI unlocks

    def keyboard_read(self):
        def work(path):
            data, platform, factory = self.deps.kb_export(path)
            self.deps.kb_backup(data)
            return data, platform, factory
        return self._kb_job(work)

    def keyboard_sync(self, drafts):
        """drafts: {index(str|int): {action, param}}"""
        base = self.kb["baseline"]
        if not base:
            raise StudioError("先读取键盘")
        edits = {}
        for index, d in (drafts or {}).items():
            i = int(index)
            if not 0 <= i < 8:
                raise StudioError("只允许修改 8 个 PAD")
            try:
                edits[i] = padmap.encode(d.get("action"), d.get("param", ""))
            except ValueError as exc:
                raise StudioError(str(exc)) from None
        if not edits:
            raise StudioError("没有改动")
        return self._kb_job(lambda path: (self.deps.kb_sync(path, base, edits), base[1], False))

    def keyboard_set_windows(self):
        base = self.kb["baseline"]
        if not base:
            raise StudioError("先读取键盘")
        return self._kb_job(lambda path: (self.deps.kb_platform(path, base, "windows"), "windows", False))
