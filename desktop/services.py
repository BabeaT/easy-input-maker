"""BabeaT Studio core: dictation sessions, flows, history, meeting and keyboard.

Qt-free. Every effect on the outside world (microphone, recognizer, clipboard,
network, HID, sounds, registry) goes through ``deps`` so the whole loop can be
tested with fakes. ``emit(kind, payload)`` is called from worker threads; the
UI layer must marshal it to its own thread. User text is never logged.
"""
import json
import logging
import queue
import re
import shutil
import tempfile
import threading
import time
import wave
from datetime import date
from pathlib import Path

import numpy as np

import apps
import beats
import exporter
import flows
import link_trace
import mic_watch
import moving
import padmap
import prepare
import segmenter
import sound_kit
import terms
import voice_core as core
import workflows
from history import History
from lights import Lights

log = logging.getLogger("studio.core")
RATE = 16000
LANGUAGES = ("auto", "zh", "en", "yue", "ja", "ko")
FLOW_ORDER = tuple(flows.FLOWS)
WAKING_S = 0.6          # wireless and still no sound: say that the keyboard is waking up
MIC_LOOKS = 8           # after plugging in: look this often (every 4 s) for the USB microphone
RELEASES_API = "https://api.github.com/repos/BabeaT/easy-input-maker/releases?per_page=30"
DOWNLOADS = "https://github.com/BabeaT/easy-input-maker/releases"
PICK_S = 20.0           # a held workflow key without any turn is forgotten
LOG_LINES = 400         # how much of our own log goes into an exported one
GAP_S = 1.2             # sound stopped half way: say that it is reconnecting
SWITCH_S = 60           # how long the knob can still swap the text just pasted
SETTLE_S = 0.6          # wait for the knob to stop before calling the AI
BATTERY_S = 300
PAUSE_LIMIT_S = 600
LOW_BATTERY = 15
LOAD_RETRY_S = (2, 5)
NO_MODELS = "这台电脑上还没有语音模型，去「装机」下载"
SLEEP_MINUTES = (5, 15, 30, 60, 120, 0)  # 0: never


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


def to_pcm(samples):
    return (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()


def from_pcm(data):
    return np.frombuffer(data, "<i2").astype(np.float32) / 32768


class Skipped(Exception):
    """The user pressed Esc while the AI was writing."""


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
        self.phase = "rec"                  # rec / text / ai / insert
        self.skip_ai = threading.Event()
        self.paste = "paste"
        self.wireless = False
        self.from_pad = False
        self.paused = False
        self.paused_at = 0.0
        self.pause_marks = 0                # silences still to be inserted
        self.last_sound = None              # when the last chunk arrived
        self.tape = None                    # history.Recording once sound arrives
        self.seconds = 0.0


class Meeting:
    def __init__(self, studio):
        self.studio = studio
        self.running = False
        self.on_air = False
        self.muted = False
        self.auto = False               # on because a program wants the microphone
        self.taps = []
        self.stop_event = threading.Event()
        self.thread = None

    def gate(self):
        if self.muted:
            return True
        return bool(self.studio.session) and self.studio.cfg.get("meeting_mute_on_dictation", True)

    def start(self, auto=False):
        if self.running and self.stop_event.is_set() and self.thread:
            self.thread.join(3)  # previous meeting still shutting down
        if self.running:
            return
        s = self.studio
        source = s.source(from_pad=True)  # a meeting is about the keyboard microphone
        opts = s.audio_options(meeting=True)
        opts["voice"] = s.audio_options()   # for a dictation that listens in
        if not opts.get("cable"):
            raise StudioError("没找到虚拟声卡 VB-CABLE，先去 RULES 的「装机」里安装")
        self.stop_event = threading.Event()
        self.running, self.on_air, self.auto = True, False, auto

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
                s.mic_wish.failed(time.monotonic())
            finally:
                self.running = self.on_air = False
                state = dict(s.meeting_state(), error=error)
                if auto and error and not s.mic_users:
                    state["error"] = None   # it was only kept ready; the next use opens it again
                elif auto and error:  # tried again by itself; tell the user once
                    state["error"] = None if s.mic_told else f"有软件要用麦克风，但没接上：{error}。按一下键盘唤醒它，会自动再试"
                    s.mic_told = True
                s.emit("meeting", state)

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
        self._emit = emit
        self.deps = deps
        self.cfg = core.settings()
        self.history = History(data_dir or core.DATA, audio_hours=24)
        self.engine = None
        self.engine_state, self.engine_msg = "loading", ""
        self.engine_kind = ""           # an error is "missing" files or a "failed" load
        self.engine_ready = threading.Event()
        self.engine_started = False
        self.session = None
        self.meeting = Meeting(self)
        self.mic_wish, self.mic_users, self.mic_told = mic_watch.Decide(), [], False
        self.kb = dict(path=None, baseline=None, keys=None, platform=None, usb=0, busy=False, knob=None,
                       sleep=None, studio_fw=None)
        self.kit = sound_kit.Kit(Path(data_dir or core.DATA) / "Sounds" / "Keyboard")
        self.kit_lock = threading.Lock()
        self.kit_job = None             # {done, total} while sounds are being written
        self.kit_cancel = threading.Event()
        self.beats = beats.Store(Path(data_dir or core.DATA) / "Beats")
        self.songs = beats.Songs(Path(data_dir or core.DATA) / "Beats")
        self.sessions = beats.Sessions(Path(data_dir or core.DATA) / "Beats")
        self.root = Path(data_dir or core.DATA)
        self.steps = workflows.Store(self.root / "Workflows")
        self.job = None                 # preparing this computer: dict(id, done, total, what)
        self.job_stop, self.job_note = threading.Event(), {}
        self.look_again = False         # the housekeeping thread reads the sound devices anew
        self.pick, self.pick_since, self.pasting_step = None, 0.0, False
        try:
            self.steps.seed()
            self.steps.refresh()  # now, so the housekeeping thread only reacts to real changes
        except OSError:
            pass  # the page shows an empty list; everything else still works
        self.beat_out = None            # the WAV being recorded in play mode
        # keys: "off", "pads" (knob needs newer firmware), "all"; note: why the keyboard did not switch
        self.play = dict(on=False, keys="off", note="")
        self.play_lock = threading.Lock()
        self.play_retry = True          # try the keyboard once per plug-in, not every 4 s
        self.mic_looks = 0              # how often to look for the USB microphone again
        self.closed = threading.Event()
        self.lights = Lights(deps.light, lambda: self.cfg.get("lights", True))
        self.battery = dict(percent=None, usb=False, low=False)
        self.battery_due = 0.0
        self.typed_at = lambda: 0.0     # last key press for other programs; set by the UI layer
        self.last_insert = None         # what the knob may still swap
        self.switch_turn = 0
        self.typing = threading.Lock()  # one writer to the clipboard and keyboard
        self.warned_admin = set()

    LOOK = {"rec": "rec", "busy": "busy", "done": "done", "warn": "warn", "error": "error",
            "cancelled": "off", "empty": "off"}

    def emit(self, kind, payload):
        if kind == "session":
            look = self.LOOK.get(payload.get("state"))
            if look:
                self.lights.show("pause" if look == "rec" and payload.get("paused") else look)
        self._emit(kind, payload)

    # ---------- lifecycle ----------
    def start(self, engine=True):
        """``engine=False``: the window opens first; call start_engine() then."""
        if engine:
            self.start_engine()
        threading.Thread(target=self._housekeeping, name="studio-house", daemon=True).start()
        threading.Thread(target=self._watch_mic, name="studio-mic-watch", daemon=True).start()

    def start_engine(self):
        if not self.engine_started:
            self.engine_started = True
            self._start_engine()

    def _start_engine(self):
        self.engine_ready.clear()
        self.engine_state, self.engine_msg, self.engine_kind = "loading", "", ""
        self.emit("engine", self.engine_status())
        threading.Thread(target=self._load_engine, name="studio-engine", daemon=True).start()

    def close(self):
        self.closed.set()
        self.kit_cancel.set()
        self.job_stop.set()
        if self.play["on"]:
            self.set_play(False)
        if self.beat_out:
            self.beat_out.close()
        self.meeting.stop()
        if self.session:
            self.cancel()
        self.lights.close()
        self.deps.close()

    def reload_engine(self):
        """The button in the UI. Harmless while a load is already running."""
        if self.engine_ready.is_set() and self.engine is None:
            self._start_engine()
        return self.engine_status()

    def _load_engine(self):
        msg = kind = ""
        for wait in LOAD_RETRY_S + (None,):
            try:
                rec = self.deps.recognizer(self.cfg.get("asr_language") or "auto")
                try:
                    rec.warm()
                except Exception:
                    pass
                self.engine = rec
                self.engine_state, self.engine_msg = "ready", rec.notice or ""
                break
            except Exception as exc:
                kind = "missing" if self._no_models() else "failed"
                msg = NO_MODELS if kind == "missing" else self.deps.message(exc, f"模型加载失败（{type(exc).__name__}）")
                log.info("model load did not work (%s): %s", kind, msg)
            # A virus scanner or a full memory often clears up in seconds, so
            # this is still "loading" until the last try has failed.
            if wait is None or self.closed.wait(wait):
                self.engine_msg, self.engine_kind, self.engine_state = msg, kind, "error"
                break
        self.engine_ready.set()
        self.emit("engine", self.engine_status())
        if self.engine is not None:
            self._recover()
            self._adopt_models()

    def _no_models(self):
        try:
            gone = prepare.missing(self.deps.model_root(), self.deps.other_models())
        except Exception:
            return False
        return len(gone) == len(prepare.MODELS)

    def _adopt_models(self):
        """Loaded from another app's folder: bring the files home."""
        try:
            got = prepare.adopt(self.deps.model_root(), self.deps.other_models())
        except OSError as exc:
            log.info("models stay where they were found (%s)", type(exc).__name__)
            return
        if got:
            log.info("models copied from another folder: %d", len(got))
            self.job_note["models"] = "在别的软件的文件夹里找到了模型，已经搬到正常位置"
            self.emit("setup", self.job)

    def _recover(self):
        """Finish recordings that a crash or power loss interrupted."""
        saved, self.history.recovered = self.history.recovered, []
        for entry_id in saved:
            while self.session and not self.closed.is_set():
                self.closed.wait(0.5)
            if self.closed.is_set():
                return
            try:
                pcm = self.history.read_pcm(entry_id)
                text = segmenter.transcribe_samples(self.engine, from_pcm(pcm)) if pcm else ""
                if text:
                    self.history.recovered_text(entry_id, self._spell(text))
            except Exception:
                pass  # the audio and the checkpointed text are still there
        if saved:
            self.emit("toast", {"msg": f"上次意外退出，找回了 {len(saved)} 段录音，在 TAPES 里", "kind": "warn"})
            self.emit("history", {})

    def _housekeeping(self):
        try:
            if self.deps.mend_autostart():
                log.info("autostart pointed to another copy of Studio, corrected")
        except Exception:
            pass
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
                        self.kb.update(path=None, baseline=None, keys=None, knob=None)
                    self.battery_due = 0.0
                    self.play_retry = True
                    self.mic_looks = MIC_LOOKS
                    self.emit("keyboard", self.keyboard_state())
                self.deps.keep_link(n == 0 and bool(self.cfg.get("ble_keepalive", True)))
            except Exception:
                pass
            for job in (self._find_mic, self._play_keys, self._poll_battery, self._warn_admin, self._look_at_steps):
                try:
                    job()
                except Exception:
                    pass
            self.closed.wait(4)

    def _find_mic(self):
        """Keep the list of microphones in step with the USB cable, so that a
        recording never has to look. Windows needs a moment after plugging in,
        hence a few looks; none while a microphone is in use."""
        if self.look_again:
            self._let_go()
        if self.look_again and self.deps.rescan():
            self.look_again = False
            self.emit("devices", self.deps.devices())
        if not self.mic_looks or bool(self.kb["usb"]) == bool(self.deps.usb_microphone()):
            self.mic_looks = 0
            return
        self._let_go()
        if self.deps.rescan():
            self.mic_looks -= 1
            if bool(self.kb["usb"]) == bool(self.deps.usb_microphone()):
                self.mic_looks = 0
            self.emit("devices", self.deps.devices())

    def _poll_battery(self):
        if time.monotonic() < self.battery_due or self.session or self.kb["busy"]:
            return
        usb = self.deps.usb_keyboards()
        if len(usb) > 1 or (self.meeting.running and not usb):  # Bluetooth is busy with the sound
            return
        percent = self.deps.battery(usb[0]["path"] if usb else None)
        # Nothing to ask yet (still connecting): look again soon.
        self.battery_due = time.monotonic() + (BATTERY_S if percent is not None else 20)
        old = self.battery
        low = not usb and percent is not None and (percent <= LOW_BATTERY or old["low"] and percent <= LOW_BATTERY + 5)
        self.battery = dict(percent=percent, usb=bool(usb), low=low)
        if self.battery != old:
            self.emit("battery", self.battery)
        if low and not old["low"]:
            self.emit("toast", {"msg": f"键盘电量只剩 {percent}%，记得充电", "kind": "battery"})

    def _warn_admin(self):
        """Our key hook hears nothing while an administrator window is in
        front, so a silent PAD needs an explanation. Once per program."""
        target = self.deps.foreground()
        if target and self.deps.blocked(target):
            exe = target.get("exe") or "这个窗口"
            if exe not in self.warned_admin:
                self.warned_admin.add(exe)
                self.emit("toast", {"msg": f"{exe} 是管理员身份，在它前面按 PAD 没有反应。"
                                           "要在里面用，请右键用管理员身份打开 BabeaT Studio", "kind": "admin"})

    def engine_status(self):
        return dict(state=self.engine_state, msg=self.engine_msg, kind=self.engine_kind)

    # ---------- settings ----------
    def triggers(self):
        return padmap.DEFAULT_TRIGGERS | {k: v for k, v in (self.cfg.get("triggers") or {}).items()}

    def source(self, from_pad=False):
        name = self.cfg.get("device") or self.deps.default_source(from_pad)
        if not name:
            raise StudioError("没有找到麦克风，请在 RULES 页选择")
        return name

    def audio_options(self, meeting=False):
        c = self.cfg
        # Meeting software cleans the sound again, so it gets its own, lighter settings.
        ns, agc = (c.get("meeting_ns", 1), c.get("meeting_agc", False)) if meeting else (c.get("ns", 2), c.get("agc", True))
        return dict(ns=int(ns), agc=bool(agc), echo=bool(c.get("echo", False)),
                    delay=int(c.get("delay", 100)), cable=c.get("cable") or self.deps.default_cable() or "")

    def set_setting(self, key, value):
        allowed = {"trigger_mode", "default_flow", "triggers", "paste_mode", "auto_enter", "sounds",
                   "autostart", "max_minutes", "meeting_mute_on_dictation", "device", "cable", "ns",
                   "agc", "echo", "delay", "rules", "ai_url", "ai_model", "prompts", "onboarded",
                   "terms", "local_max_chars", "asr_language", "apps", "lights", "ble_keepalive",
                   "meeting_ns", "meeting_agc", "knob_enter", "auto_mic"}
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
        if key == "terms":
            words = terms.parse(value)
            if len(words) > 500 or any(len(w) > 40 for w in words):
                raise StudioError("词库最多 500 个词，每个不超过 40 个字")
            value = "\n".join(words)
        if key == "local_max_chars":
            value = max(0, min(500, int(value)))
        if key == "asr_language" and value not in LANGUAGES:
            raise StudioError("未知识别语言")
        if key == "apps":
            value = self._clean_apps(value)
        if key == "autostart":
            self.deps.set_autostart(bool(value))
        self.cfg[key] = value
        core.save(self.cfg)
        if key == "asr_language" and self.engine is not None:
            threading.Thread(target=self._change_language, args=(value,), daemon=True).start()
        if key == "lights" and not value:
            self.lights.q.put("off")
        if key in ("device", "cable", "ns", "agc", "echo", "delay", "meeting_ns", "meeting_agc"):
            self._let_go()  # the next use starts with the new settings
        self.emit("settings", self.public_settings())

    @staticmethod
    def _clean_apps(value):
        out = {}
        for exe, own in (value or {}).items():
            flow, paste = own.get("flow") or None, own.get("paste") or None
            if (flow and flow not in flows.FLOWS) or (paste and paste not in apps.PASTE_MODES):
                raise StudioError("应用规则无效")
            if flow or paste:
                out[exe.lower()] = dict(flow=flow, paste=paste)
        return out

    def _change_language(self, language):
        try:
            self.engine.set_language(language)
        except Exception as exc:
            self.emit("toast", {"msg": self.deps.message(exc, "识别语言没换成，重启 Studio 再试"), "kind": "warn"})

    def compare_language(self, entry_id):
        """The same recording in several languages, so the user can choose."""
        pcm = self.history.read_pcm(entry_id)
        if not pcm:
            raise StudioError("录音已消磁（只保留 1 天）")
        if self.engine is None or self.engine.final is None:
            raise StudioError("整句识别模型还没准备好")
        sample = from_pcm(pcm)[:60 * RATE]
        return [dict(language=k, text=v) for k, v in self.engine.compare(sample, ("auto", "zh", "yue", "en"))]

    def add_term(self, word):
        word = " ".join((word or "").split())
        if not word:
            raise StudioError("先选中要加的词")
        words = terms.parse(self.cfg.get("terms", ""))
        if word not in words:
            self.set_setting("terms", "\n".join(words + [word]))
        return self.public_settings()

    def public_settings(self):
        keys = ("trigger_mode", "default_flow", "paste_mode", "auto_enter", "sounds", "autostart",
                "max_minutes", "meeting_mute_on_dictation", "device", "cable", "ns", "agc", "echo",
                "delay", "rules", "prompts", "onboarded", "terms", "local_max_chars", "asr_language",
                "apps", "recent_apps", "lights", "ble_keepalive", "meeting_ns", "meeting_agc", "knob_enter", "auto_mic")
        out = {k: self.cfg.get(k) for k in keys}
        out["triggers"] = self.triggers()
        out["ai_url"] = self.cfg.get("ai_url") or flows.DEFAULT_URL
        out["ai_model"] = flows.current_model(out["ai_url"], self.cfg.get("ai_model"))
        out["ai_key"] = bool(self.deps.read_key(out["ai_url"]))
        return out

    def set_api_key(self, secret):
        url = self.cfg.get("ai_url") or flows.DEFAULT_URL
        if not secret.strip():
            raise StudioError("Key 不能为空")
        self.deps.write_key(url, secret.strip())
        self.emit("settings", self.public_settings())

    # ---------- dictation ----------
    def start_session(self, action, from_pad=False):
        if self.session:
            return
        self.start_engine()  # the key may come before the window is up
        if self.engine_ready.is_set() and self.engine is None:
            self._start_engine()
        target = self.deps.foreground()
        exe = (target or {}).get("exe", "")
        rule = apps.rule(self.cfg, exe)
        flow = {"bars": "bars", "edit": "edit"}.get(action) or rule["flow"] or self.cfg.get("default_flow") or "clean"
        s = Session(action, flow, target)
        s.paste, s.from_pad = rule["paste"], from_pad
        self.session = s
        self.switch_turn += 1  # a waiting version swap must not paste into this
        self.last_insert = None
        # The sound would be heard by the others in a meeting.
        if self.cfg.get("sounds", True) and (not self.meeting.running or self._mic_spare()):
            self.deps.cue("kick")
        if action == "edit":
            def grab():
                try:
                    with self.typing:
                        s.selection = self.deps.copy_selection(target)
                except Exception:
                    pass
                finally:
                    s.selection_done.set()
            threading.Thread(target=grab, daemon=True).start()
        else:
            s.selection_done.set()
        self._show_recording(s)
        threading.Thread(target=self._run, args=(s,), name="studio-session", daemon=True).start()

    def _show_recording(self, s):
        self.emit("session", dict(state="rec", flow=s.flow, tag=flows.FLOWS.get(s.flow, {}).get("tag", "EDIT"),
                                  app=self.deps.label(s.target), paused=s.paused))

    def stop_session(self):
        s = self.session
        if s and not s.stop.is_set():
            s.stopped_at = time.monotonic()
            s.stop.set()
            if self.cfg.get("sounds", True) and (not self.meeting.running or self._mic_spare()):
                self.deps.cue("snare")

    def cancel(self):
        """Esc. While the AI is writing it means "just give me my words"."""
        s = self.session
        if not s or s.phase == "insert":
            return
        if s.phase == "ai":
            s.skip_ai.set()
            return
        s.cancelled = True
        s.stopped_at = time.monotonic()
        s.stop.set()

    def pause(self, on):
        s = self.session
        if s and s.phase == "rec" and s.paused != on:
            s.paused, s.paused_at = on, time.monotonic()
            if not on:
                s.pause_marks += 1
            self._show_recording(s)

    # ---------- knob ----------
    def turn(self, step):
        """While recording: choose the flow. Just after a paste: swap the text
        for another flow's version. Otherwise the knob scrolls as usual."""
        if self.step_turn(step):
            return
        s = self.session
        if s:
            if s.phase == "rec" and s.action != "edit":
                i = FLOW_ORDER.index(s.flow) if s.flow in FLOW_ORDER else 0
                s.flow = FLOW_ORDER[(i + step) % len(FLOW_ORDER)]
                self._show_recording(s)
            return
        last = self.last_insert
        if last and self._can_switch(last):
            i = FLOW_ORDER.index(last["want"])
            last["want"] = FLOW_ORDER[(i + step) % len(FLOW_ORDER)]
            self.switch_turn += 1
            self.emit("switch", dict(state="choose", flow=last["want"]))
            threading.Thread(target=self._switch, args=(last, self.switch_turn), daemon=True).start()
            return
        try:
            self.deps.scroll(step, False)
        except Exception:
            pass

    def _can_switch(self, last):
        now = self.deps.foreground()
        return (time.monotonic() - last["at"] < SWITCH_S and self.typed_at() < last["at"]
                and bool(now) and now["hwnd"] == last["target"]["hwnd"])

    def _switch(self, last, turn):
        time.sleep(SETTLE_S)
        if turn != self.switch_turn:
            return
        flow = last["want"]
        if flow == last["shown"]:
            self.emit("switch", dict(state="done", flow=flow))
            return
        if flow not in last["versions"]:
            self.emit("switch", dict(state="busy", flow=flow))
            text, warn = self._apply_flow(flow, last["raw"])
            if warn or text is None:
                last["want"] = last["shown"]
                if turn == self.switch_turn:
                    self.emit("switch", dict(state="failed", flow=last["shown"], msg="AI 没响应，还是原来那一版"))
                return
            last["versions"][flow] = text
        with self.typing:
            # The user may have started typing or talking while the AI wrote.
            if turn != self.switch_turn or self.session:
                return
            if not self._can_switch(last):
                self.emit("switch", dict(state="failed", flow=last["shown"], msg="你已经接着写了，没有替换"))
                self.last_insert = None
                return
            try:
                result = self.deps.replace_last(last["versions"][flow], last["target"], last["paste"])
            except Exception:
                result = "failed"
        if result != "pasted":
            self.last_insert = None
            self.emit("switch", dict(state="failed", flow=flow, msg="没有替换成功，文字在 TAPES 里"))
            return
        last["shown"], last["at"] = flow, time.monotonic()
        self.history.update_text(last["id"], last["versions"][flow], flow)
        self.emit("switch", dict(state="done", flow=flow))

    # ---------- one session ----------
    def _sound(self, s):
        """Raw 100 ms chunks from the microphone or the running meeting."""
        return self._shared_sound(s) if self.meeting.running else self._own_sound(s, s.from_pad)

    def _shared_sound(self, s):
        yield from self.meeting.tap(s.stop)
        if not s.stop.is_set():  # the meeting ended first; the user is still talking
            yield from self._own_sound(s, False)

    def _own_sound(self, s, preroll):
        source = self.source(s.from_pad)
        s.wireless = self.deps.is_wireless(source)
        self._show_source(s, source)
        options = dict(self.audio_options(), preroll=preroll and s.wireless,
                       on_source=lambda name: self._switched(s, name))
        return self.deps.capture(source, s.stop, options,
                                 lambda v: self.emit("level", {"v": 0.0 if s.paused else min(1.0, v)}))

    def _show_source(self, s, source):
        via = "蓝牙" if s.wireless else "USB" if source == self.deps.usb_microphone() else "电脑"
        self.emit("source", dict(via=via))

    def _switched(self, s, name):
        """Bluetooth broke off and the recording went on over the cable."""
        s.wireless = False
        self._show_source(s, name)

    def _record(self, s, chunks):
        """Runs on the capture thread: every chunk is on disk before anything
        else happens to it, so neither a crash nor a slow model can lose it."""
        limit = max(1, int(self.cfg.get("max_minutes") or 30)) * 60
        broken = False
        for c in chunks:
            s.last_sound = time.monotonic()
            if s.paused:
                if s.last_sound - s.paused_at > PAUSE_LIMIT_S and not s.stop.is_set():
                    s.stopped_at = time.monotonic()  # forgotten: do not keep the microphone open
                    s.stop.set()
                continue
            if s.pause_marks:
                s.pause_marks = 0
                c = np.concatenate((np.zeros(int(RATE * 0.4), dtype=np.float32), c))
            s.seconds += len(c) / RATE
            if not broken:
                try:
                    if s.tape is None:
                        s.tape = self.history.begin(app=self.deps.label(s.target), flow=s.flow)
                    s.tape.write(to_pcm(c))
                except Exception:
                    broken = True  # a full disk must not stop the dictation
            if s.seconds > limit and not s.stop.is_set():
                self.emit("limit", {})
                s.stopped_at = time.monotonic()
                s.stop.set()
            yield c

    def _watch_sound(self, s):
        """Tell the user when a wireless keyboard is still waking up."""
        shown = False
        while not s.stop.wait(0.1):
            since = time.monotonic() - (s.last_sound or s.started)
            waiting = s.wireless and since > (GAP_S if s.last_sound else WAKING_S)
            if waiting != shown:
                shown = waiting
                self.emit("waking", dict(on=waiting, again=s.last_sound is not None))
        if shown:
            self.emit("waking", dict(on=False, again=False))

    def _checkpoint(self, s, text):
        try:
            if s.tape:
                s.tape.checkpoint(text)
        except Exception:
            pass

    def _save(self, s, **fields):
        """Close the entry. Returns its id, or None if it could not be saved."""
        try:
            if s.tape:
                return s.tape.finish(flow=s.flow, **fields)
            return self.history.add(app=self.deps.label(s.target), duration=s.seconds, flow=s.flow, **fields)
        except Exception:
            return None

    def _spell(self, text):
        try:
            text = core.correct(text, self.cfg.get("rules", ""))
        except ValueError:
            pass
        return terms.apply(text, terms.parse(self.cfg.get("terms", "")))

    def _run(self, s):
        chunks = None
        heard = [""]
        try:
            threading.Thread(target=self._watch_sound, args=(s,), daemon=True).start()
            chunks = Prefetch(self._record(s, self._sound(s)))
            if not self.engine_ready.wait(90) or self.engine is None:
                raise StudioError(self.engine_msg or "识别模型还没准备好")

            def piece(text):
                heard[0] = text
                self._checkpoint(s, text)
            text = core.transcribe(self.engine, chunks,
                                   lambda p: self.emit("preview", {"text": p}) if p else None, piece)
            s.phase = "text"
            if s.cancelled:
                self._save(s, raw=text, text="", status="cancel")
                self.emit("session", dict(state="cancelled"))
                return
            text = self._spell(text)
            if not text.strip():
                if s.tape:
                    s.tape.discard()
                self.emit("session", dict(state="empty"))
                return
            self._checkpoint(s, text)
            out, warn = self._apply_flow(s.flow, text, s)
            if s.cancelled:
                self._save(s, raw=text, text="", status="cancel")
                self.emit("session", dict(state="cancelled"))
                return
            if out is None:  # an edit that failed must not overwrite the selection
                entry = self._save(s, raw=text, text="", status="failed")
                self.emit("session", dict(state="warn", result="kept", chars=0, app=self.deps.label(s.target),
                                          warn=warn, id=entry, latency_ms=None))
                return
            s.phase = "insert"
            enter = bool(self.cfg.get("auto_enter"))
            try:
                with self.typing:
                    result = self.deps.insert(out, s.target, s.paste, enter)
            except Exception:
                result = "failed"  # keep the text in TAPES even if the clipboard misbehaves
            latency = int((time.monotonic() - (s.stopped_at or time.monotonic())) * 1000)
            status = {"pasted": "done", "copied": "copied", "admin": "copied"}.get(result, "failed")
            entry = self._save(s, raw=text, text=out, status=status, latency_ms=latency)
            exe = (s.target or {}).get("exe", "")
            if (result == "pasted" and entry and s.flow in FLOW_ORDER and s.paste == "paste" and not enter
                    and exe not in apps.TERMINALS):
                self.last_insert = dict(target=s.target, id=entry, raw=text, versions={s.flow: out}, shown=s.flow,
                                        want=s.flow, paste=s.paste, at=time.monotonic())
            self.emit("session", dict(state="done" if result == "pasted" else "warn", result=result,
                                      chars=len("".join(out.split())), app=self.deps.label(s.target),
                                      warn=warn, id=entry, latency_ms=latency, switch=self.last_insert is not None))
            self._remember_app(exe)
        except Exception as exc:
            s.stop.set()
            if chunks:
                chunks.thread.join(3)
            msg = self.deps.message(exc, "听写失败，请检查麦克风")
            if s.tape and s.seconds >= 0.5:
                self._save(s, raw=heard[0], text=heard[0], status="failed")
                msg += "。录音已存进 TAPES，可以重新识别"
            elif s.tape:
                s.tape.discard()
            self.emit("session", dict(state="error", msg=msg))
        finally:
            s.stop.set()  # never leave the microphone open after an error
            self.session = None
            self.emit("session_end", {})

    def _remember_app(self, exe):
        recent = apps.remember(self.cfg.get("recent_apps") or [], exe)
        if recent != self.cfg.get("recent_apps"):
            self.cfg["recent_apps"] = recent
            try:
                core.save(self.cfg)
            except OSError:
                pass
            self.emit("settings", self.public_settings())

    def _apply_flow(self, flow, raw, session=None):
        """Returns (text, warning or None). Never raises for AI problems.
        text is None when an edit failed and the selection must stay as it is."""
        plain = flows.strip_fillers(raw) or raw
        if flow == "raw":
            return plain, None
        live = session is not None  # only a live dictation drives the capsule
        prompts = self.cfg.get("prompts") or {}
        if (live and flow == flows.LOCAL_FLOW and not prompts.get(flow)
                and len("".join(plain.split())) <= int(self.cfg.get("local_max_chars", 30))):
            return plain, None
        selection = None
        if flow == "edit":
            if live:
                session.selection_done.wait(1.5)
                selection = session.selection
            if not selection:
                return plain, "没选中文字，已按原话输入"
        fallback = None if flow == "edit" else plain
        keep = "，选中的文字没动" if flow == "edit" else "，先贴原话"
        url = self.cfg.get("ai_url") or flows.DEFAULT_URL
        key = self.deps.read_key(url)
        if not key:
            return fallback, "还没填 DeepSeek Key" + keep
        words = terms.parse(self.cfg.get("terms", ""))
        if live:
            session.phase = "ai"
            self.emit("session", dict(state="busy", flow=flow))
        parts = [raw] if flow == "edit" else flows.split_text(raw)
        done = []
        warn = None
        for part in parts:
            try:
                prompt = flows.render_prompt(flow, part, prompts, selection) + terms.prompt_note(words)
            except ValueError:
                return fallback, "提示词缺少 {{voice}}" + keep
            before = "\n".join(done) + "\n" if done else ""
            show = (lambda t, b=before: self.emit("ai_delta", {"text": b + t})) if live else None
            try:
                done.append(self._ask(url, key, prompt, show, session))
            except Skipped:
                if flow == "edit":
                    session.cancelled = True
                    return None, None
                return plain, None
            except Exception:
                if not done:
                    return fallback, "AI 没响应" + keep
                done.append("".join(parts[len(done):]))
                warn = "后半段 AI 没响应，用的是原话"
                break
        if live:
            session.phase = "text"
        text = "\n".join(done)
        return (text if flow == "edit" else terms.apply(text, words)), warn

    def _ask(self, url, key, prompt, show, session):
        """One AI answer. Esc must work at once, even while the network waits,
        so the request runs on its own thread and is abandoned on Esc."""
        box, ready = {}, threading.Event()
        skip = session.skip_ai if session else threading.Event()

        def delta(text):
            if skip.is_set():
                raise Skipped()  # closes the connection
            if show:
                show(text)

        def work():
            try:
                box["text"] = self.deps.stream_chat(url, key, flows.current_model(url, self.cfg.get("ai_model")),
                                                    prompt, on_delta=delta)
            except BaseException as exc:
                box["error"] = exc
            ready.set()
        threading.Thread(target=work, name="studio-ai", daemon=True).start()
        while not ready.wait(0.05):
            if skip.is_set():
                raise Skipped()
        if "error" in box:
            raise box["error"]
        return box["text"]

    # ---------- history actions ----------
    def paste_again(self):
        last = self.history.last()
        if not last or not last["text"]:
            self.emit("toast", {"msg": "还没有可以再贴的内容", "kind": "warn"})
            return
        target = self.deps.foreground()
        try:
            with self.typing:
                res = self.deps.insert(last["text"], target, apps.rule(self.cfg, (target or {}).get("exe"))["paste"], False)
        except Exception:
            res = "failed"
        self.emit("again", {"result": res, "chars": len(last["text"])})

    # ---------- prompt workflows ----------
    def _look_at_steps(self):
        self._picking()
        if self.steps.refresh():  # an editor or an AI agent saved a file
            self.emit("workflows", {})

    def step_down(self, slot):
        """The key is held: show which card a release would paste."""
        if self.session:
            self.emit("steps", dict(state="note", msg="先收工，再贴流程"))
            return
        if self.pasting_step:
            return  # a double tap must not paste the same card twice
        try:
            self.pick = workflows.Picker(self.steps, slot)
            self.pick_since = time.monotonic()
            self._show_pick()
        except workflows.WorkflowError as exc:
            self.pick = None
            self.emit("steps", dict(state="note", msg=str(exc)))

    def _show_pick(self):
        self.emit("steps", dict(state="pick", **self.pick.state()))

    def _picking(self):
        """The picker, unless the key's release got lost with the link."""
        if self.pick and time.monotonic() - self.pick_since > PICK_S:
            self.step_cancel()
        return self.pick

    def step_turn(self, step):
        if not self._picking():
            return False
        self.pick_since = time.monotonic()
        try:
            self.pick.turn(step)
            self._show_pick()
        except workflows.WorkflowError:
            self.step_cancel()
        return True

    def step_flow(self):
        """Knob pressed while the key is held: the next workflow."""
        if not self._picking():
            return False
        self.pick_since = time.monotonic()
        try:
            self.pick.next_flow()
            self._show_pick()
        except (workflows.WorkflowError, IndexError):
            self.step_cancel()
        return True

    def step_cancel(self):
        if self.pick:
            self.pick = None
            self.emit("steps", dict(state="cancel"))

    def step_up(self):
        """The key was released. Returns what paste_step() should paste."""
        pick, self.pick = self._picking(), None
        self.pasting_step = pick is not None
        return pick

    def paste_step(self, pick):
        """The place moves on only if pasting worked. Not for the UI thread."""
        try:
            self._paste_step(pick)
        finally:
            self.pasting_step = False

    def _paste_step(self, pick):
        try:
            cards = pick.flow()["cards"]
            card = cards[pick.index]
        except (workflows.WorkflowError, IndexError):
            self.emit("steps", dict(state="note", msg="这个流程里没有卡片"))
            return
        label = f"{pick.index} {card['name']}"
        if not card["text"].strip():
            self.emit("steps", dict(state="note", msg=f"「{label}」还是空的，先在 FLOW 页写内容"))
            return
        target = self.deps.foreground()
        try:
            with self.typing:
                res = self.deps.insert(card["text"], target, apps.rule(self.cfg, (target or {}).get("exe"))["paste"], False)
        except Exception:
            res = "failed"
        self.last_insert = None  # turning the knob now scrolls; it must not swap this text
        after = (pick.index + 1) % len(cards)
        if res == "pasted":
            self.steps.go(pick.wid, after, pick.slot == workflows.SLOTS[0])
            self.emit("workflows", {})
        self.emit("steps", dict(state=res, label=label, wrapped=after == 0,
                                next=f"{after} {cards[after]['name']}"))

    def knob_enter(self):
        """Knob pressed with nothing to pause: send what is in the text box."""
        if self.session or not self.cfg.get("knob_enter", True):
            return
        with self.typing:
            if self.deps.enter(self.deps.foreground()):
                self.last_insert = None

    def workflow(self, op, *args):
        """Everything the page may do with workflows. Returns the fresh view."""
        w, made = self.steps, None
        if op == "create":
            made = w.create(*args)
        elif op == "brief":
            self.deps.set_clipboard(w.brief(*args))
        elif op == "open":
            self.deps.reveal(w.path(*args))
        elif op == "versions":
            return w.versions(*args)
        elif op in ("save_card", "add_card", "delete_card", "move_card", "rename", "delete", "restore", "reset", "assign", "go"):
            getattr(w, op)(*args)
        elif op != "view":
            raise StudioError("未知操作")
        return w.view() | {"made": made}

    def paste_entry(self, entry_id):
        """Paste an old entry where the cursor was before Studio was opened.
        The caller has just hidden the Studio window."""
        e = self.history.get(entry_id)
        if not e:
            raise StudioError("记录不存在")
        if self.session:
            raise StudioError("先结束听写再贴")
        own = self.deps.foreground()
        self.emit("hide_window", {})
        target, end = None, time.monotonic() + 1.5
        while time.monotonic() < end:
            time.sleep(0.05)
            target = self.deps.foreground()
            if target and (not own or target["hwnd"] != own["hwnd"]):
                break
            target = None
        if target:
            time.sleep(0.15)  # let the program put its caret back
        text = e["text"] or e["raw"]
        with self.typing:
            res = self.deps.insert(text, target, apps.rule(self.cfg, (target or {}).get("exe"))["paste"], False)
        self.emit("again", {"result": res, "chars": len(text)})
        return {"result": res}

    def export_day(self, day, kind):
        date.fromisoformat(day)  # the value becomes a file name
        path = exporter.export(self.deps.documents() / "BabeaT", day, self.history.list(day=day, limit=100000), kind)
        self.deps.reveal(path)
        return {"name": path.name}

    def export_log(self):
        """One text file for "it stopped working": what the keyboard recorded
        about its link, then the end of our own log. Neither holds any text."""
        note = ""
        if self.session:
            raise StudioError("先结束听写再导出日志")
        try:
            path = self._kb_path()
        except StudioError:
            path, note = None, "没有读到键盘那一半：先用 USB 线接上键盘，再导出一次。"
        if path:
            self._kb_claim()
            try:
                note = link_trace.render(self.deps.link_trace(path))
            except TimeoutError:
                note = "键盘没有回答：固件要 0.4.55 或更新才有这份记录。"
            except Exception as exc:
                note = f"键盘记录没有读出来（{type(exc).__name__}）。"
            finally:
                self.kb["busy"] = False
        try:
            lines = (core.DATA / "logs" / "studio.log").read_text("utf-8", "replace").splitlines()[-LOG_LINES:]
        except OSError:
            lines = ["没有找到 Studio 的日志。"]
        folder = self.deps.documents() / "BabeaT"
        folder.mkdir(parents=True, exist_ok=True)
        out = folder / time.strftime("排查日志-%Y%m%d-%H%M%S.txt")
        body = "\n".join((time.strftime("导出时间 %Y-%m-%d %H:%M:%S"), "", "== 键盘 ==", note, "",
                          "== Studio ==", *lines, ""))
        # Error reports name program files, and those can sit in a user folder.
        out.write_text(body.replace(str(Path.home()), "~"), encoding="utf-8")
        self.deps.reveal(out)
        return {"name": out.name, "keyboard": note.startswith("键盘记录 ")}

    # ---------- a new computer ----------
    def setup_state(self):
        """What this computer has and lacks, for the page."""
        def look(ask, fallback):
            try:
                return ask()
            except Exception:
                return fallback
        lacks = look(lambda: prepare.missing(self.deps.model_root(), self.deps.other_models()), [])
        cables = look(lambda: self.deps.devices()["cables"], [])
        auto = look(self.deps.autostarts, bool(self.cfg.get("autostart")))
        if auto != bool(self.cfg.get("autostart")):  # set by the installer, or removed in Windows
            self.cfg["autostart"] = auto
            core.save(self.cfg)
        return dict(models=not lacks, cable=bool(cables), autostart=auto,
                    where=str(look(self.deps.model_root, "")), inside=look(self.deps.inside, ""),
                    other=look(lambda: {k: self._other_data()[k] for k in ("who", "when")}, None),
                    speaker_is_cable=look(self.deps.speaker_is_cable, False),
                    usb=self.kb["usb"], link=self.deps.link_state(),
                    key=bool(look(lambda: self.deps.read_key(self.cfg.get("ai_url") or flows.DEFAULT_URL), None)),
                    job=self.job, notes=dict(self.job_note), seen=bool(self.cfg.get("onboarded")))

    def _other_data(self):
        """Settings or workflows saved while Studio (or an AI assistant that
        edits them) ran inside a Store app: dict(folder, who, when) or None."""
        best = None
        for folder, who in self.deps.other_homes():
            times = [f.stat().st_mtime for f in (folder / "settings.json", *folder.glob("Workflows/*.md")) if f.is_file()]
            if times and (best is None or max(times) > best["at"]):
                best = dict(folder=folder, who=who, at=max(times))
        if best:
            best["when"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(best["at"]))
        return best

    def take_over(self, version):
        """Bring that other data here, the way a file from another computer
        comes in: checked, and with a backup of what is here now."""
        if not (other := self._other_data()):
            raise StudioError("没有找到另一份数据")
        folder = other["folder"]
        try:
            cfg = core.DEFAULTS | json.loads((folder / "settings.json").read_text("utf-8"))
        except (OSError, ValueError, TypeError):
            cfg = dict(self.cfg)  # only the workflows are there
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "other.zip"
            moving.export(path, folder, cfg, workflows.Store(folder / "Workflows"), version)
            return self.import_all(path, version)

    def _setup_job(self, name, work):
        if self.job:
            raise StudioError("上一项还没做完")
        self.job_stop.clear()
        self.job_note.pop(name, None)
        self.job = dict(id=name, done=0, total=0, what="准备")
        shown = [0.0]

        def progress(done, total, what):
            now = time.monotonic()
            changed = what != self.job["what"]
            self.job = dict(id=name, done=done, total=total, what=what)
            if changed or now - shown[0] > 0.3:
                shown[0] = now
                self.emit("setup", self.job)

        def run():
            note = ""
            try:
                note = work(progress) or ""
            except prepare.Stopped:
                note = "停下了，下载好的部分还在"
            except (prepare.PrepareError, StudioError) as exc:
                note = str(exc)
            except Exception as exc:
                note = f"没做成（{type(exc).__name__}），再试一次"
            self.job_note[name], self.job = note, None
            self.emit("setup", None)
        threading.Thread(target=run, name="studio-setup", daemon=True).start()

    def _get_models(self, progress):
        self._adopt_models()  # nothing is downloaded twice
        prepare.get_models(self.deps.model_root(), progress, self.job_stop.is_set)
        if self.session or not self.engine_ready.is_set():
            return "装好了，重启 Studio 后生效"
        self.engine = None  # it may be running with only one of the two
        self._start_engine()
        return "装好了，正在加载"

    def _get_cable(self, progress):
        setup = prepare.get_cable(self.root / "Setup", progress, self.job_stop.is_set)
        try:
            progress(0, 0, "核对签名")
            if prepare.CABLE_SIGNER not in self.deps.signer(setup).upper():
                raise prepare.PrepareError("安装包的签名不对，没有运行。点「去官网」自己下载")
            progress(0, 0, "等你在安装窗口里点 Install Driver")
            if not self.deps.run_as_admin(setup):
                return "你没有允许安装，想装的时候再点一次"
        finally:
            shutil.rmtree(setup.parent, ignore_errors=True)
        self.look_again = True
        for _ in range(20):  # PortAudio must be asked from that one thread
            if not self.look_again or self.closed.wait(0.5):
                break
        return "装好了，重启一次电脑更稳" if self.deps.devices()["cables"] else "如果刚才装完了，重启电脑后这里会打勾"

    def setup(self, op):
        links = {"cable_page": prepare.CABLE_PAGE, "sound": "ms-settings:sound", "bluetooth": "ms-settings:bluetooth"}
        if op == "models":
            self._setup_job(op, self._get_models)
        elif op == "cable":
            self._let_go()
            if self.meeting.running or self.session:
                raise StudioError("先停下会议和听写，再装虚拟声卡")
            self._setup_job(op, self._get_cable)
        elif op == "stop":
            self.job_stop.set()
        elif op == "by_hand":
            folder = Path(self.deps.model_root())
            folder.mkdir(parents=True, exist_ok=True)
            for name in prepare.missing(folder):
                self.deps.open_link(prepare.RELEASES + name + ".tar.bz2")
            self.deps.reveal(folder)
        elif op == "seen":
            self.set_setting("onboarded", True)
        elif op in links:
            self.deps.open_link(links[op])
        elif op != "look":
            raise StudioError("未知操作")
        return self.setup_state()

    def export_all(self, version, path=None):
        path = path or self.deps.documents() / "BabeaT" / time.strftime("BabeaT搬家-%Y%m%d-%H%M%S.zip")
        out = moving.export(path, self.root, self.cfg, self.steps, version)
        return out | {"path": str(path)}

    def import_all(self, path, version):
        """The file is checked first and the present state saved; then this
        computer takes over what is in it."""
        if self.session or self.kit_job or self.play["on"]:
            raise StudioError("先停下听写、写声音和娱乐模式，再导入")
        new = moving.read(path)
        good, left = moving.good_settings(new["settings"])
        for wid in new["flows"]:
            self.steps.path(wid)
        backup = self.root / "Backups" / time.strftime("导入前-%Y%m%d-%H%M%S.zip")
        moving.export(backup, self.root, self.cfg, self.steps, version)
        for key, value in good.items():
            try:
                self.set_setting(key, value)
            except Exception:
                left += 1
        self.steps.bring(new["flows"], new["places"])
        moving.write_files(self.root, new["files"])
        self.beats = beats.Store(self.root / "Beats")
        self.sessions = beats.Sessions(self.root / "Beats")
        with self.kit_lock:
            self.kit = sound_kit.Kit(self.root / "Sounds" / "Keyboard")
        self.emit("workflows", {})
        return dict(settings=len(good), flows=len(new["flows"]), left=left, backup=backup.name)

    def check_update(self, version):
        """Only when the user asks. Newest published Studio, or None."""
        def number(text):
            return tuple(int(n) for n in re.findall(r"\d+", text)[:3])
        try:
            found = self.deps.fetch_json(RELEASES_API)
            tags = [r["tag_name"] for r in found if str(r.get("tag_name", "")).startswith("studio-v") and not r.get("draft")]
        except Exception:
            raise StudioError("没连上 GitHub，过一会儿再试") from None
        newest = max(tags, key=number, default=None)
        fresh = bool(newest) and number(newest) > number(version)
        return dict(new=fresh, version=newest.removeprefix("studio-v") if newest else version)

    def open_downloads(self):
        self.deps.open_link(DOWNLOADS)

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
        if warn:  # keep the version the user already has
            return dict(id=entry_id, text=e["text"], flow=e["flow"], warn=warn.replace("，先贴原话", "，没有改动"))
        self.history.update_text(entry_id, out, flow)
        return dict(id=entry_id, text=out, flow=flow, warn=warn)

    def retranscribe(self, entry_id):
        pcm = self.history.read_pcm(entry_id)
        if not pcm:
            raise StudioError("录音已消磁（只保留 1 天）")
        if not self.engine_ready.wait(30) or self.engine is None:
            raise StudioError("识别模型还没准备好")
        raw = self._spell(segmenter.transcribe_samples(self.engine, from_pcm(pcm)))
        self.history.update_raw(entry_id, raw)
        e = self.history.get(entry_id)
        if raw and not e["text"]:  # a failed dictation gets its text at last
            self.history.update_text(entry_id, raw, e["flow"])
        return dict(id=entry_id, raw=raw)

    def today(self):
        d = date.today()
        return dict(date=d.isoformat(), stats=self.history.stats(d),
                    entries=self.history.list(day=d.isoformat(), limit=50))

    # ---------- meeting ----------
    def meeting_state(self):
        m = self.meeting
        return dict(on=m.running, on_air=m.on_air, muted=m.muted, auto=m.running and m.auto, users=self.mic_users)

    def set_meeting(self, on):
        if on:
            if self.kit_job:
                raise StudioError("正在给键盘写声音，写完再开会议")
            self.meeting.auto = False  # from now on only the user ends it
            self.meeting.start()
        else:
            self.meeting.stop()
        self.mic_wish.switched(on, bool(self.mic_users))

    def _mic_spare(self):
        """On air only to be ready for the next program; nobody listens."""
        return self.meeting.running and self.meeting.auto and not self.mic_users

    def _let_go(self):
        """Something else needs the microphone or the sound devices now."""
        if self._mic_spare() and not self.session:
            self.meeting.stop()
            self.meeting.thread.join(3)

    def _watch_mic(self):
        while not self.closed.wait(1):
            try:
                self._mic_step()
            except Exception:
                self.closed.wait(9)  # no audio service right now

    def _mic_step(self):
        """Go on air when a program starts to listen, off a while after the last one."""
        wanted = self.cfg.get("auto_mic", True)
        cable = wanted and (self.cfg.get("cable") or self.deps.default_cable())
        users = self.deps.cable_users(cable) if cable else []
        m = self.meeting
        if users != self.mic_users:
            self.mic_users = users
            self.emit("meeting", self.meeting_state())
        what = self.mic_wish.step(time.monotonic(), bool(users), m.running, m.auto, mic_watch.KEEP_S if wanted else 0)
        if what == "over":
            self.mic_told = False  # the next call starts fresh
            if m.muted:
                self.toggle_mute()
            return
        # A dictation has the microphone, or is reading from the meeting.
        if not what or self.session or self.kit_job:
            return
        if what == "start":
            m.start(auto=True)
        else:
            m.stop()

    def toggle_mute(self):
        self.meeting.muted = not self.meeting.muted
        self.emit("meeting", self.meeting_state())

    # ---------- keyboard (USB) ----------
    def keyboard_state(self):
        k = self.kb
        return dict(usb=k["usb"], read=k["keys"] is not None, platform=k["platform"], keys=k["keys"],
                    busy=k["busy"], knob=k["knob"], sleep=k["sleep"], studio_fw=k["studio_fw"],
                    link=self.deps.link_state(), battery=self.battery)

    def _kb_path(self):
        devices = self.deps.usb_keyboards()
        if len(devices) != 1:
            raise StudioError("请用 USB 连接唯一的一块 EasyInput 键盘")
        return devices[0]["path"]

    def _kb_claim(self):
        if self.kb["busy"]:
            raise StudioError("正在和键盘通信，请稍等")
        if self.session:
            raise StudioError("先结束听写再改键盘")
        self.kb["busy"] = True

    def _kb_job(self, work):
        self._kb_claim()
        try:
            path = self._kb_path()
            data, platform, factory = work(path)
            keys = self.deps.decode_keys(data)
            self.kb.update(path=path, baseline=(data, platform, factory), keys=keys, platform=platform,
                           knob=self.deps.decode_knob(data), sleep=self.deps.decode_sleep(data),
                           studio_fw=self._studio_firmware(path))
        finally:
            self.kb["busy"] = False
        return self.keyboard_state()  # after busy is cleared, so the UI unlocks

    def _studio_firmware(self, path):
        try:
            return self.deps.kb_studio_firmware(path)
        except Exception:
            return None  # only decides what is offered; the job itself succeeded

    def keyboard_read(self):
        if self.beats.borrowed():  # put the user's keys back before showing them
            self.play_retry = True
            self._play_keys()
            if self.play["on"] or self.play["note"]:
                raise StudioError(self.play["note"] or "现在是娱乐模式的键位，先切回工作模式")

        def work(path):
            data, platform, factory = self.deps.kb_export(path)
            self.deps.kb_backup(data)
            return data, platform, factory
        return self._kb_job(work)

    def keyboard_sync(self, drafts):
        """drafts: {index(str|int): {action, param}, "knob": {action}, "sleep": {action: minutes}}"""
        base = self.kb["baseline"]
        if not base:
            raise StudioError("先读取键盘")
        edits = {}
        for index, d in (drafts or {}).items():
            if index == "knob":
                if d.get("action") not in padmap.KNOBS:
                    raise StudioError("未知旋钮模式")
                edits["knob"] = padmap.KNOBS[d["action"]]
                continue
            if index == "sleep":
                if d.get("action") not in SLEEP_MINUTES:
                    raise StudioError("未知的休眠时间")
                if not self.kb["studio_fw"]:
                    raise StudioError("改休眠时间需要新固件，先烧录再改" if self.kb["studio_fw"] is False
                                      else "没读到固件版本，请重新读取键盘")
                edits["sleep"] = d["action"]
                continue
            i = int(index)
            if not 0 <= i < 8:
                raise StudioError("只允许修改 8 个 PAD")
            try:
                edits[i] = padmap.encode(d.get("action"), d.get("param", ""))
            except ValueError as exc:
                raise StudioError(str(exc)) from None
        if not edits:
            raise StudioError("没有改动")

        def work(path):
            try:
                return self.deps.kb_sync(path, base, edits), base[1], False
            except TimeoutError:
                if edits.get("knob", {}).get("mode") == "keys":
                    raise StudioError("键盘没有接受旋钮设置，需要先烧录支持旋钮按键的新固件") from None
                raise
        return self._kb_job(work)

    def keyboard_set_windows(self):
        base = self.kb["baseline"]
        if not base:
            raise StudioError("先读取键盘")
        return self._kb_job(lambda path: (self.deps.kb_platform(path, base, "windows"), "windows", False))

    # ---------- play mode ----------
    def play_state(self):
        return dict(self.play, waiting=not self.play["on"] and self.beats.borrowed() is not None)

    def set_play(self, on):
        """Switch between work and play. Play always starts; without the
        keyboard the pads on the screen and the computer's keys still work."""
        on = bool(on)
        if on and self.session:
            raise StudioError("先结束听写再切到娱乐模式")
        if on and self.kit_job:
            raise StudioError("正在给键盘写声音，写完再切")
        self.play["on"] = on
        self.play_retry = True
        self._play_keys()
        self.emit("play", self.play_state())
        return self.play_state()

    def beat_out_start(self, rate):
        if self.beat_out:  # the page that was recording is gone
            self.beat_out.close()
        try:
            self.beat_out = beats.WavOut(self.deps.documents() / "BabeaT", rate)
        except OSError:
            self.beat_out = None
            raise StudioError("文档文件夹写不进去，没法存 WAV") from None
        return self.beat_out.id

    def beat_out_add(self, key, pcm, last):
        out = self.beat_out
        if not out or out.id != key:
            raise StudioError("这次录音已经结束了")
        try:
            out.add(pcm)
        except (OSError, ValueError) as exc:
            self.beat_out = None
            out.close()
            raise StudioError(str(exc) if isinstance(exc, beats.BeatsError) else "硬盘写不进去，前面的已经存好") from None
        if not last:
            return True
        self.beat_out = None
        path = out.close()
        if not path:
            raise StudioError("没录到声音")
        self.deps.reveal(path)
        return {"name": path.name}

    def _play_keys(self):
        """Bring the keyboard's key map in line with the mode."""
        with self.play_lock:
            on, held = self.play["on"], self.beats.borrowed()
            if on == (held is not None) and (not on or self.play["keys"] != "off"):
                self.play_retry = False
                return
            if not self.play_retry or self.kb["busy"] or self.session:
                return
            if not self.deps.usb_keyboards():
                self.play.update(keys="off", note="插上 USB，键盘的八个键和旋钮就能用" if on else "")
                return
            self.play_retry = False
            try:
                if on:
                    self._borrow_keys(held)
                else:
                    self._return_keys(held)
                self.play["note"] = ""
            except Exception as exc:
                self.play.update(keys="off", note=self.deps.message(exc, "没能给键盘换键位，重新插一下 USB 再试"))
        self.emit("play", self.play_state())

    def _borrow_keys(self, held):
        self._kb_claim()
        try:
            path = self._kb_path()
            now = self.deps.kb_export(path)
            knob = bool(self._studio_firmware(path))
            if not (held and now[0] == held[1]):  # else a crash left ours in place
                ours = self.deps.kb_patch(now[0], dict(beats.PADS, **({"knob": beats.KNOB} if knob else {})))
                self.beats.borrow(now[0], ours)
                try:
                    self.deps.kb_write(path, now, ours)
                except Exception:
                    if self.deps.kb_export(path)[0] == now[0]:
                        self.beats.returned()
                    raise
            self.play["keys"] = "all" if knob else "pads"
            self.kb.update(baseline=None, keys=None, knob=None)
        finally:
            self.kb["busy"] = False

    def _return_keys(self, held):
        original, ours = held

        def work(path):
            now = self.deps.kb_export(path)
            if now[0] == ours:
                self.deps.kb_write(path, now, original)
                now = (original, now[1], False)
            # Anything else was written by somebody after us: leave it alone.
            self.beats.returned()
            return now
        self._kb_job(work)
        self.play["keys"] = "off"
        self.emit("keyboard", self.keyboard_state())

    # ---------- the keyboard's own sounds ----------
    def sound_state(self):
        return dict(self.kit.state(), job=self.kit_job)

    def _kit_change(self, change, *args):
        with self.kit_lock:
            if self.kit_job:
                raise StudioError("正在写进键盘，写完再改")
            change(*args)
            return self.sound_state()

    def sound_put(self, slot, name, pcm):
        return self._kit_change(self.kit.put, slot, name, pcm)

    def sound_clear(self, slot):
        return self._kit_change(self.kit.clear, slot)

    def sound_boot(self, mode):
        return self._kit_change(self.kit.set_boot, mode)

    def sound_play(self, slot):
        """Exactly what the keyboard will play, on the computer's speaker."""
        data = self.kit.sound(slot) if slot in sound_kit.SLOTS else None
        if not data:
            raise StudioError("这里还没有声音")
        self.deps.stop_play()
        self.kit.folder.mkdir(parents=True, exist_ok=True)
        path = self.kit.folder / "preview.wav"
        with wave.open(str(path), "wb") as out:
            out.setnchannels(1)
            out.setsampwidth(2)
            out.setframerate(sound_kit.RATE)
            out.writeframes(sound_kit.decode(data).tobytes())
        self.deps.play(path)

    def sound_write(self):
        """Replace every sound in the keyboard with the set on this computer."""
        self._let_go()
        if self.meeting.running:
            raise StudioError("先结束会议再写声音，键盘收音时不能写")
        self._kb_claim()
        try:
            with self.kit_lock:
                manifest, payload = sound_kit.bundle(self.kit.sounds())
                self.kit_job = dict(done=0, total=len(manifest) + len(payload))
            self.kit_cancel.clear()
            path = self._kb_path()
            self.emit("sound", self.sound_state())
            shown = 0.0

            def progress(done, total):
                nonlocal shown
                self.kit_job = dict(done=done, total=total)
                if time.monotonic() - shown > 0.1 or done == total:
                    shown = time.monotonic()
                    self.emit("sound_progress", self.kit_job)
            digest = self.deps.kb_sounds(path, manifest, payload, progress, self.kit.journal, self.kit_cancel.is_set)
            self.kit.written = digest.hex()
            self.kit.save()
            self.kb["studio_fw"] = self._studio_firmware(path)
        except TimeoutError:
            raise StudioError("键盘没有回应，重新插一下 USB 再写") from None
        except OSError:
            raise StudioError("和键盘的 USB 通信断了，重新插好再写一次") from None
        finally:
            self.kit_job = None
            self.kb["busy"] = False
            self.emit("keyboard", self.keyboard_state())
        return self.sound_state()

    def sound_cancel(self):
        self.kit_cancel.set()
        return True
