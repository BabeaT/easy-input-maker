"""BabeaT Studio 2 — tray app, trigger keys, TAPE capsule and the BLACKBOOK window.

Run:  .venv/Scripts/pythonw.exe studio_app.py           (opens the book)
      .venv/Scripts/pythonw.exe studio_app.py --tray    (autostart: tray only)
"""
import json
import logging
import os
import sys
import threading
import time
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

HERE = Path(__file__).resolve().parent
os.chdir(HERE)
sys.path.insert(0, str(HERE))
if "--data-dir" in sys.argv:
    index = sys.argv.index("--data-dir")
    if index + 1 == len(sys.argv):
        raise SystemExit("--data-dir requires a folder")
    folder = Path(sys.argv[index + 1]).resolve()
    os.environ["BABEAT_DATA_DIR"] = str(folder)
    del sys.argv[index:index + 2]
if "--model-dir" in sys.argv:
    index = sys.argv.index("--model-dir")
    if index + 1 == len(sys.argv):
        raise SystemExit("--model-dir requires a folder")
    os.environ["BABEAT_MODEL_DIR"] = str(Path(sys.argv[index + 1]).resolve())
    del sys.argv[index:index + 2]

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal, Slot  # noqa: E402
from PySide6.QtGui import QAction, QActionGroup, QColor, QFontDatabase, QIcon, QPainter, QPixmap  # noqa: E402
from PySide6.QtNetwork import QLocalServer, QLocalSocket  # noqa: E402
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon  # noqa: E402

import flows  # noqa: E402
import padmap  # noqa: E402
import voice_core as core  # noqa: E402
from capsule import Capsule  # noqa: E402
from machine import VOICE_ACTIONS, DictationMachine  # noqa: E402

VERSION = "2.0.0-p0"
APP_KEY = "BabeaT-Studio-2"
FONTS = HERE / "ui" / "fonts"
BRAND_ICON = HERE / "ui" / "brand" / "studio.ico"
BRAND_MARK = HERE / "ui" / "brand" / "studio.png"
log = logging.getLogger("studio")


def setup_logging():
    folder = core.DATA / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "studio.log", maxBytes=512_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)

    def hook(kind, exc, tb):  # code locations only, never user text
        log.error("unhandled %s\n%s", kind.__name__, "".join(traceback.format_tb(tb)))
    sys.excepthook = hook
    threading.excepthook = lambda a: hook(a.exc_type, a.exc_value, a.exc_traceback)


def load_fonts():
    if FONTS.is_dir():
        for f in FONTS.glob("*.ttf"):
            QFontDatabase.addApplicationFont(str(f))


def tray_icon(state):
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawPixmap(pm.rect(), QPixmap(str(BRAND_MARK)))
    dot = {"ready": "#3BB273", "rec": "#FF3B2F", "busy": "#D8FF3E", "live": "#4DA3FF", "off": "#8F897E"}[state]
    p.setBrush(QColor(dot))
    p.setPen(QColor("#141414"))
    p.drawEllipse(47, 47, 16, 16)
    p.end()
    return QIcon(pm)


class Pump(QObject):
    """Thread-safe hop from worker / hook threads to the Qt main thread."""
    core = Signal(str, str)
    key = Signal(str, bool)
    escape = Signal()


class Bridge(QObject):
    """Object exposed to the web UI as ``studio`` through QWebChannel.

    The signal is called ``push`` (not ``event``) so it cannot shadow
    QObject.event(), which Qt calls for every event delivered to the object."""
    push = Signal(str, str)

    def __init__(self, app):
        super().__init__()
        self.app = app

    @Slot(str, str, str)
    def call(self, req_id, method, args_json):
        def run():
            try:
                args = json.loads(args_json or "[]")
                data = self.app.api(method, args)
                reply = dict(id=req_id, ok=True, data=data)
            except Exception as exc:
                reply = dict(id=req_id, ok=False, error=self.app.deps.message(exc, "操作失败"))
                if not isinstance(exc, (ValueError,)) and type(exc).__name__ != "StudioError":
                    log.error("api %s failed\n%s", method, "".join(traceback.format_tb(exc.__traceback__)))
            self.app.pump.core.emit("reply", json.dumps(reply, ensure_ascii=False, default=str))
        threading.Thread(target=run, daemon=True).start()


class StudioApp:
    def __init__(self, qapp, show_window):
        from deps_win import WinDeps
        from hotkeys import KeyHook
        from services import Studio
        self.qapp = qapp
        self.pump = Pump()
        self.deps = WinDeps()
        self.studio = Studio(lambda k, p: self.pump.core.emit(k, json.dumps(p, ensure_ascii=False, default=str)),
                             self.deps)
        cfg = self.studio.cfg
        self.machine = DictationMachine(cfg.get("trigger_mode", "smart"))
        self.capsule = Capsule()
        self.capsule.clicked.connect(self.on_capsule_click)
        self.pump.core.connect(self.on_core)
        self.pump.key.connect(self.on_key)
        self.pump.escape.connect(self.on_escape)
        self.bridge = Bridge(self)
        self.window = None
        self.pending_nav = None
        self.tray_state = "off"
        self._build_tray()
        self.hook = KeyHook(lambda a, d: self.pump.key.emit(a, d), lambda: self.pump.escape.emit(),
                            lambda: self.machine.recording)
        self.hook.set_bindings(padmap.bindings(self.studio.triggers()))
        try:
            self.hook.start()
        except OSError:
            log.error("keyboard hook failed")
            self.tray.showMessage("BabeaT Studio", "键盘钩子安装失败，实体键暂时不能开麦", QSystemTrayIcon.Warning)
        self.studio.start()
        if show_window:
            self.show_window()

    # ---------- tray ----------
    def _build_tray(self):
        self.tray = QSystemTrayIcon(tray_icon("off"))
        self.tray.setToolTip("BabeaT Studio · 模型加载中")
        menu = QMenu()
        head = menu.addAction("BabeaT Studio  ·  按住 KEY1 开麦")
        head.setEnabled(False)
        flow_menu = menu.addMenu("默认笔法（KEY1）")
        self.flow_group = QActionGroup(menu)
        for fid, meta in flows.FLOWS.items():
            act = QAction(f'{meta["tag"]}  {meta["name"]}', flow_menu, checkable=True)
            act.setData(fid)
            act.setChecked(fid == self.studio.cfg.get("default_flow"))
            self.flow_group.addAction(act)
            flow_menu.addAction(act)
        self.flow_group.triggered.connect(lambda a: self.safe(self.studio.set_setting, "default_flow", a.data()))
        self.meet_action = QAction("会议麦克风 ON AIR", menu, checkable=True)
        self.meet_action.triggered.connect(self.on_meet_action)
        menu.addAction(self.meet_action)
        menu.addSeparator()
        menu.addAction("打开本子", self.show_window)
        menu.addAction("TAPES 往日", lambda: self.show_window("tapes"))
        menu.addSeparator()
        menu.addAction("退出", self.quit)
        self.menu = menu
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.show_window()
                                    if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def set_tray(self, state):
        if state != self.tray_state:
            self.tray_state = state
            self.tray.setIcon(tray_icon(state))

    def idle_tray_state(self):
        if self.studio.engine_state != "ready":
            return "off"
        return "live" if self.studio.meeting.running else "ready"

    def on_meet_action(self, on):
        self.safe(self.studio.set_meeting, on)
        self.meet_action.setChecked(self.studio.meeting.running)

    def safe(self, fn, *args):
        try:
            fn(*args)
        except Exception as exc:
            self.tray.showMessage("BabeaT Studio", self.deps.message(exc, "操作失败"), QSystemTrayIcon.Warning)

    # ---------- window ----------
    def show_window(self, page=None):
        if self.window is None:
            from PySide6.QtWebChannel import QWebChannel
            from PySide6.QtWebEngineWidgets import QWebEngineView

            class Book(QMainWindow):
                def closeEvent(inner, event):  # noqa: N805
                    event.ignore()
                    inner.hide()

            self.window = Book()
            self.window.setWindowTitle("BabeaT Studio")
            self.window.setWindowIcon(QIcon(str(BRAND_ICON)))
            self.window.resize(1320, 880)
            self.window.setMinimumSize(1100, 760)
            view = QWebEngineView(self.window)
            channel = QWebChannel(view.page())
            channel.registerObject("studio", self.bridge)
            view.page().setWebChannel(channel)
            view.setContextMenuPolicy(Qt.NoContextMenu)
            view.load(QUrl.fromLocalFile(str(HERE / "ui" / "index.html")))
            self.window.setCentralWidget(view)
            self.view = view
            self.pending_nav = page or None  # the page asks for it in boot()
        elif page:
            self.bridge.push.emit("nav", json.dumps({"page": page}))
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()

    def quit(self):
        self.hook.stop()
        self.studio.close()
        self.capsule.hide_now()
        self.tray.hide()
        self.qapp.quit()

    # ---------- keys ----------
    def hint(self):
        mode = self.machine.mode
        if mode == "hold":
            return "松开就塞进去 · Esc 作废"
        if mode == "toggle" or self.machine.latched:
            return "一直在录 · 再按一下收工 · Esc 作废"
        return "按住说 · 松开就塞进去 · 点一下可以一直录"

    def on_key(self, action, down):
        now = int(time.monotonic() * 1000)
        if action in VOICE_ACTIONS:
            cmds = self.machine.press(action, now) if down else self.machine.release(action, now)
            self.run(cmds)
        elif down and action == "again":
            threading.Thread(target=self.studio.paste_again, daemon=True).start()
        elif down and action == "mute":
            self.studio.toggle_mute()

    def on_escape(self):
        self.run(self.machine.cancel())

    def run(self, cmds):
        for cmd in cmds:
            if cmd[0] == "start":
                log.info("dictation start requested")
                flow = {"bars": "bars", "edit": "edit"}.get(cmd[1], self.studio.cfg.get("default_flow") or "clean")
                tag = flows.FLOWS.get(flow, {}).get("tag", "EDIT")
                self.capsule.start(tag, self.hint())
                self.set_tray("rec")
                try:
                    self.studio.start_session(cmd[1])
                except Exception as exc:
                    log.error("start_session failed\n%s", "".join(traceback.format_tb(exc.__traceback__)))
                    self.studio.session = None
                    self.machine.finished()
                    self.capsule.error(self.deps.message(exc, "开麦失败，请重试"))
                    self.set_tray(self.idle_tray_state())
            elif cmd[0] == "latched":
                self.capsule.set_hint(self.hint())
            elif cmd[0] == "stop":
                log.info("dictation stop requested")
                self.studio.stop_session()
                self.capsule.busy(self.capsule.tag, "识别中…")
                self.set_tray("busy")
            elif cmd[0] == "cancel":
                self.studio.cancel()

    def on_capsule_click(self):
        if self.capsule.state == "error":
            self.capsule.hide_now()
            self.show_window("rules")

    # ---------- core events ----------
    def on_core(self, kind, payload_json):
        p = json.loads(payload_json)
        c = self.capsule
        if kind == "preview":
            c.set_preview(p.get("text", ""))
            return
        if kind == "level":
            c.set_level(p.get("v", 0))
            return
        if kind == "ai_delta":
            c.set_preview(p.get("text", ""))
            return
        if kind == "session":
            st = p.get("state")
            if st == "busy":
                c.busy(c.tag, "DeepSeek 正在改稿…")
            elif st == "done":
                if p.get("warn"):
                    c.warn("HOLD UP", f'{p["warn"]} · {p.get("chars", 0)} 字')
                else:
                    app = p.get("app") or "光标处"
                    c.done(f"塞进《{app}》了 · {p.get('chars', 0)} 字")
            elif st == "warn":
                if p.get("result") == "copied":
                    c.warn("HOLD UP", "窗口换了 · 已复制，Ctrl+V 贴上")
                else:
                    c.error("没能输入，文字已留在 TAPES 里")
            elif st == "cancelled":
                c.warn("CUT", "这段作废了 · TAPES 里还能找回", 1800)
            elif st == "empty":
                c.warn("…", "没听到你说话", 1500)
            elif st == "error":
                c.error(p.get("msg") or "听写失败")
        elif kind == "session_end":
            self.machine.finished()
            self.set_tray(self.idle_tray_state())
        elif kind == "limit":
            self.machine.force_stop()
            c.busy(c.tag, "到时长上限了，收工…")
        elif kind == "again":
            if p.get("result") == "pasted":
                c.done(f"又塞了一次 · {p.get('chars', 0)} 字")
            elif p.get("result") == "copied":
                c.warn("HOLD UP", "已复制，Ctrl+V 贴上")
        elif kind == "engine":
            log.info("model engine state: %s pid=%s", p.get("state", "unknown"), os.getpid())
            if p.get("state") == "error":
                log.warning("model load failed pid=%s: %s", os.getpid(), p.get("msg"))
            ok = p.get("state") == "ready"
            loading = p.get("state") == "loading"
            label = "引擎就绪" if ok else "模型加载中" if loading else p.get("msg") or "模型不可用"
            self.tray.setToolTip("BabeaT Studio · " + label)
            if p.get("state") == "error":
                self.tray.showMessage("BabeaT Studio", p.get("msg") or "模型不可用", QSystemTrayIcon.Warning)
            if self.tray_state in ("off", "ready", "live"):
                self.set_tray(self.idle_tray_state())
        elif kind == "meeting":
            self.meet_action.setChecked(bool(p.get("on")))
            if p.get("error"):
                self.tray.showMessage("BabeaT Studio", p["error"], QSystemTrayIcon.Warning)
            if self.tray_state in ("off", "ready", "live"):
                self.set_tray(self.idle_tray_state())
        elif kind == "settings":
            self.machine.set_mode(p.get("trigger_mode"))
            self.hook.set_bindings(padmap.bindings(p.get("triggers")))
            for act in self.flow_group.actions():
                act.setChecked(act.data() == p.get("default_flow"))
        elif kind == "toast":
            c.warn("…", p.get("msg", ""), 1800)
        if kind not in ("preview", "level", "ai_delta"):
            self.bridge.push.emit(kind, payload_json)

    # ---------- API for the web UI ----------
    def api(self, method, args):
        s = self.studio
        if method == "boot":
            devices = {}
            try:
                devices = self.deps.devices()
            except Exception:
                devices = dict(mics=[], cables=[])
            nav, self.pending_nav = self.pending_nav, None
            return dict(version=VERSION, nav=nav, engine=s.engine_status(), settings=s.public_settings(),
                        flows=flows.FLOWS, edit_prompt=flows.EDIT_PROMPT, meeting=s.meeting_state(),
                        keyboard=s.keyboard_state(), today=s.today(), devices=devices,
                        catalog=dict(actions={k: dict(label=v[0], kind=v[1]) for k, v in padmap.ACTIONS.items()},
                                     categories=padmap.CATEGORIES, trigger_labels=padmap.TRIGGER_LABELS))
        if method == "today":
            return s.today()
        if method == "history":
            day, query = (args + [None, None])[:2]
            return s.history.list(day=day or None, query=query or None)
        if method == "month":
            return s.history.days(int(args[0]), int(args[1]))
        if method == "setSetting":
            s.set_setting(args[0], args[1])
            return s.public_settings()
        if method == "setApiKey":
            s.set_api_key(args[0])
            return s.public_settings()
        if method == "copy":
            s.copy_entry(int(args[0]))
            return True
        if method == "delete":
            s.history.delete(int(args[0]))
            return True
        if method == "rewrite":
            return s.rewrite(int(args[0]), args[1])
        if method == "retranscribe":
            return s.retranscribe(int(args[0]))
        if method == "play":
            path = s.history.audio_path(int(args[0]))
            if not path:
                raise ValueError("录音已消磁（只保留 1 天）")
            self.deps.play(path)
            return True
        if method == "stopPlay":
            self.deps.stop_play()
            return True
        if method == "testFlow":
            last = s.history.last()
            raw = (last or {}).get("raw") or "嗯那个，大家好，今天我们来聊一下，就是，为什么我会自己做一个语音键盘。"
            out, warn = s._apply_flow(args[0], raw)
            return dict(raw=raw, text=out, warn=warn)
        if method == "meeting":
            s.set_meeting(bool(args[0]))
            return s.meeting_state()
        if method == "mute":
            s.toggle_mute()
            return s.meeting_state()
        if method == "devices":
            return self.deps.devices()
        if method == "kbRead":
            return s.keyboard_read()
        if method == "kbSync":
            return s.keyboard_sync(args[0])
        if method == "kbWindows":
            return s.keyboard_set_windows()
        if method == "openData":
            os.startfile(str(core.DATA))
            return True
        raise ValueError("未知操作")


def main():
    setup_logging()
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("BabeaT.Studio.2")
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    qapp = QApplication(sys.argv)
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setApplicationName("BabeaT Studio")
    qapp.setWindowIcon(QIcon(str(BRAND_ICON)))
    tray_only = "--tray" in sys.argv

    probe = QLocalSocket()
    probe.connectToServer(APP_KEY)
    if probe.waitForConnected(300):
        probe.write(b"show")
        probe.flush()
        probe.waitForBytesWritten(300)
        return 0
    QLocalServer.removeServer(APP_KEY)
    server = QLocalServer()
    server.listen(APP_KEY)

    load_fonts()
    from recognizer import LIVE, FINAL
    log.info("model files at launch: live_tokens=%s final_tokens=%s pid=%s",
             (LIVE / "tokens.txt").is_file(), (FINAL / "tokens.txt").is_file(), os.getpid())
    if "--startup-diagnostic" in sys.argv:
        # Workspace-local evidence remains visible if Windows redirects per-user app data.
        evidence = HERE / ".venv" / "studio-startup.log"
        evidence.parent.mkdir(exist_ok=True)
        handler = RotatingFileHandler(evidence, maxBytes=64_000, backupCount=1, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        log.addHandler(handler)
        log.info("model files at launch: live_tokens=%s final_tokens=%s pid=%s",
                 (LIVE / "tokens.txt").is_file(), (FINAL / "tokens.txt").is_file(), os.getpid())
    app = StudioApp(qapp, show_window=not tray_only)

    def on_connection():
        conn = server.nextPendingConnection()
        if conn:
            conn.close()
        app.show_window()
    server.newConnection.connect(on_connection)
    log.info("started %s", VERSION)
    return qapp.exec()


if __name__ == "__main__":
    sys.exit(main())
