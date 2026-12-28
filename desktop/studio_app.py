"""BabeaT Studio 2 — tray app, trigger keys, TAPE capsule and the BLACKBOOK window.

Run:  .venv/Scripts/pythonw.exe studio_app.py           (opens the book)
      .venv/Scripts/pythonw.exe studio_app.py --tray    (autostart: tray only)
"""
import time

BEGAN = time.monotonic()
import json  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import sys  # noqa: E402
import threading  # noqa: E402
import traceback  # noqa: E402
from logging.handlers import RotatingFileHandler  # noqa: E402
from pathlib import Path  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from wake import APP_KEY, wake_running  # noqa: E402

if __name__ == "__main__" and "--tray" not in sys.argv and wake_running():
    sys.exit(0)

os.chdir(HERE)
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
from PySide6.QtGui import QAction, QActionGroup, QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap  # noqa: E402
from PySide6.QtNetwork import QLocalServer, QLocalSocket  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QMainWindow, QMenu, QSplashScreen, QSystemTrayIcon  # noqa: E402

import apps  # noqa: E402
import beats  # noqa: E402
import flows  # noqa: E402
import padmap  # noqa: E402
import voice_core as core  # noqa: E402
import workflows  # noqa: E402
from capsule import Capsule  # noqa: E402
from machine import VOICE_ACTIONS, DictationMachine  # noqa: E402

VERSION = "3.3.0"
FREE_WEB_MS = 60_000  # the closed book gives its web engine memory back after this
ENGINE_WAIT_MS = 6_000  # load the speech models by then even if the window is not up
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
    log.setLevel(logging.INFO)  # studio.ble inherits this

    def hook(kind, exc, tb):  # code locations only, never user text
        log.error("unhandled %s\n%s", kind.__name__, "".join(traceback.format_tb(tb)))
    sys.excepthook = hook
    threading.excepthook = lambda a: hook(a.exc_type, a.exc_value, a.exc_traceback)


def lap(what):
    """Where the time goes between the double-click and a usable window."""
    log.info("startup %.1fs %s", time.monotonic() - BEGAN, what)


def opening_picture():
    """Something to look at while the rest loads."""
    pm = QPixmap(420, 180)
    pm.fill(QColor("#141414"))
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.fillRect(0, 0, 6, 180, QColor("#D8FF3E"))
    p.drawPixmap(34, 50, 80, 80, QPixmap(str(BRAND_MARK)))
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(26)
    font.setBold(True)
    p.setFont(font)
    p.setPen(QColor("#F3EEE2"))
    p.drawText(140, 84, "BabeaT Studio")
    font.setPixelSize(15)
    font.setBold(False)
    p.setFont(font)
    p.setPen(QColor("#B9B2A4"))
    p.drawText(140, 114, "正在打开…")
    p.end()
    return pm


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
    key = Signal(str, bool, int)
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
    def __init__(self, qapp, show_window, splash=None):
        from deps_win import WinDeps
        from hotkeys import KeyHook
        from services import Studio
        lap("code loaded")
        self.qapp = qapp
        self.splash, self.timed = splash, False
        self.pump = Pump()
        self.deps = WinDeps(lambda state: self.pump.core.emit("link", json.dumps({"state": state})))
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
        self.window = self.view = None
        self.pending_nav = None
        self.freer = QTimer()
        self.freer.setSingleShot(True)
        self.freer.timeout.connect(self.free_window)
        self.takeover = True
        self.tray_state = "off"
        self.mic_shown = False
        self._build_tray()
        self.hook = KeyHook(lambda a, d, vk: self.pump.key.emit(a, d, vk), lambda: self.pump.escape.emit(),
                            lambda: self.studio.session is not None or self.studio.pick is not None)
        self.studio.typed_at = lambda: self.hook.last_typed
        self.apply_bindings()
        try:
            self.hook.start()
        except OSError:
            log.error("keyboard hook failed")
            self.tray.showMessage("BabeaT Studio", "键盘钩子安装失败，实体键暂时不能开麦", QSystemTrayIcon.Warning)
        # The models take disk and processor time the window needs first.
        self.studio.start(engine=not show_window)
        if show_window:
            QTimer.singleShot(ENGINE_WAIT_MS, self.opened)
            self.show_window()
            lap("window created")

    def opened(self, *_):
        """The page is up, or is taking too long. Safe to call again."""
        if self.splash is not None:
            self.splash.close()
            self.splash = None
            lap("page ready")
        self.studio.start_engine()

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
        self.play_action = QAction("娱乐模式", menu, checkable=True)
        self.play_action.triggered.connect(self.on_play_action)
        menu.addAction(self.play_action)
        self.pause_keys = QAction("暂停接管按键", menu, checkable=True)
        self.pause_keys.triggered.connect(self.set_key_pause)
        menu.addAction(self.pause_keys)
        self.reload_action = menu.addAction("重新加载模型", lambda: self.safe(self.studio.reload_engine))
        self.reload_action.setVisible(False)
        menu.addSeparator()
        menu.addAction("打开本子", self.show_window)
        menu.addAction("TAPES 往日", lambda: self.show_window("tapes"))
        menu.addAction("导出排查日志", lambda: self.safe(self.studio.export_log))
        menu.addSeparator()
        menu.addAction("退出", self.quit)
        self.menu = menu
        self.engine_label, self.battery_label = "模型加载中", ""
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda reason: self.show_window()
                                    if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()

    def set_tray(self, state):
        if state != self.tray_state:
            self.tray_state = state
            self.tray.setIcon(tray_icon(state))

    def tooltip(self):
        parts = ["BabeaT Studio", "按键接管已暂停" if not self.takeover else self.engine_label, self.battery_label]
        self.tray.setToolTip(" · ".join(x for x in parts if x))

    def set_key_pause(self, paused):
        """For games and remote desktops that need these keys themselves."""
        if paused:
            self.run(self.machine.force_stop())  # its key would no longer be heard
        self.takeover = not paused
        self.apply_bindings()
        self.tooltip()
        self.set_tray(self.idle_tray_state())

    def apply_bindings(self):
        play = self.studio.play_state()
        if play["on"]:
            keys = beats.KEYS if play["keys"] != "off" else {}
        else:
            keys = padmap.bindings(self.studio.triggers()) if self.takeover else {}
            if play["waiting"]:  # the keyboard still sends the play keys
                keys = {**keys, **dict.fromkeys(beats.KEYS, "stale")}
        self.hook.set_bindings(keys)

    def idle_tray_state(self):
        if not self.takeover:
            return "off"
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
    def free_window(self):
        """The web engine keeps a few hundred MB even while hidden."""
        if self.window is None or self.window.isVisible():
            return
        window, self.window, self.view = self.window, None, None
        window.takeCentralWidget().deleteLater()
        window.deleteLater()

    def show_window(self, page=None):
        self.freer.stop()
        if self.window is None:
            from PySide6.QtWebChannel import QWebChannel
            from PySide6.QtWebEngineCore import QWebEngineSettings
            from PySide6.QtWebEngineWidgets import QWebEngineView

            class Book(QMainWindow):
                def closeEvent(inner, event):  # noqa: N805
                    event.ignore()
                    inner.hide()
                    if self.studio.play["on"]:  # the sound lives in this window
                        self.set_play(False)
                    self.freer.start(FREE_WEB_MS)

            self.window = Book()
            self.window.setWindowTitle("BabeaT Studio")
            self.window.setWindowIcon(QIcon(str(BRAND_ICON)))
            self.window.resize(1320, 880)
            self.window.setMinimumSize(1100, 760)
            class Page(QWebEngineView):
                """Songs dropped on the window: the page itself would not learn where they are."""
                def songs(inner, event):  # noqa: N805
                    if not self.studio.play["on"]:
                        return []
                    return [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]

                def dragEnterEvent(inner, event):  # noqa: N805
                    if inner.songs(event):
                        event.acceptProposedAction()

                def dragMoveEvent(inner, event):  # noqa: N805
                    if inner.songs(event):
                        event.acceptProposedAction()

                def dropEvent(inner, event):  # noqa: N805
                    paths = inner.songs(event)
                    if paths:
                        event.acceptProposedAction()
                        self.add_songs(paths)

            view = Page(self.window)
            view.settings().setAttribute(QWebEngineSettings.PlaybackRequiresUserGesture, False)
            view.page().permissionRequested.connect(self.on_permission)
            channel = QWebChannel(view.page())  # dies with the page; the bridge stays
            channel.registerObject("studio", self.bridge)
            view.page().setWebChannel(channel)
            view.setContextMenuPolicy(Qt.NoContextMenu)
            view.page().setBackgroundColor(QColor("#141414"))  # not a white flash
            view.loadFinished.connect(self.opened)
            view.load(QUrl.fromLocalFile(str(HERE / "ui" / "index.html")))
            self.window.setCentralWidget(view)
            self.view = view
            self.pending_nav = page if isinstance(page, str) else None  # the page asks for it in boot()
        elif isinstance(page, str):
            self.bridge.push.emit("nav", json.dumps({"page": page}))
        if self.window.isMinimized():
            self.window.showNormal()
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

    def on_permission(self, request):
        """Our own page may record sound, in play mode, when the user opens the microphone."""
        wanted = request.permissionType().name == "MediaAudioCapture" and request.origin().scheme() == "file"
        if wanted and self.studio.play["on"]:
            request.grant()
        else:
            request.deny()

    def add_songs(self, paths):
        """Looking at many files may take a moment."""
        def run():
            fine, bad = self.studio.songs.add(paths)
            self.pump.core.emit("songs", json.dumps(dict(songs=self.studio.songs.list(), added=fine, bad=bad), ensure_ascii=False))
        threading.Thread(target=run, daemon=True).start()

    def pick_songs(self):
        kinds = " ".join("*" + k for k in beats.Songs.KINDS)
        paths, _ = QFileDialog.getOpenFileNames(self.window, "选歌，可以一次选很多首", "", f"歌曲 ({kinds})")
        if paths:
            self.add_songs(paths)

    def pick_import(self):
        path, _ = QFileDialog.getOpenFileName(self.window, "选从另一台电脑导出的文件", str(self.deps.documents()),
                                              "Studio 导出的文件 (*.zip)")

        def run():
            try:
                done = dict(ok=True, **self.studio.import_all(path, VERSION))
            except Exception as exc:
                done = dict(ok=False, error=self.deps.message(exc, "没有导入，再试一次"))
            self.pump.core.emit("moved", json.dumps(done, ensure_ascii=False))
        if path:
            threading.Thread(target=run, daemon=True).start()

    def set_play(self, on):
        """Writing the keyboard takes a moment, so never on the UI thread."""
        def run():
            try:
                self.studio.set_play(on)
            except Exception as exc:
                self.pump.core.emit("play", json.dumps(self.studio.play_state()))
                self.pump.core.emit("toast", json.dumps({"msg": self.deps.message(exc, "没切成"), "kind": "admin"}))
        threading.Thread(target=run, daemon=True).start()

    def on_play_action(self, on):
        if on:
            self.show_window()
        self.set_play(on)

    def on_key(self, action, down, vk):
        if vk in beats.KEYS and action == beats.KEYS[vk]:
            self.bridge.push.emit("pad", json.dumps({"k": action, "down": down, "t": time.time() * 1000}))
            return
        if action == "stale":
            if down:
                self.capsule.warn("HOLD UP", "键盘还是娱乐模式的键位 · 插一下 USB 就换回来", 3000)
            return
        now = int(time.monotonic() * 1000)
        if action in workflows.SLOTS:
            if down:
                self.studio.step_down(action)
                return
            pick = self.studio.step_up()
            if pick:
                threading.Thread(target=self.studio.paste_step, args=(pick,), daemon=True).start()
        elif action in VOICE_ACTIONS:
            if down:
                self.studio.step_cancel()
            cmds = self.machine.press(action, now) if down else self.machine.release(action, now)
            self.run(cmds, vk in padmap.PAD_KEYS)
        elif down and action == "again":
            threading.Thread(target=self.studio.paste_again, daemon=True).start()
        elif down and action == "mute":
            self.studio.toggle_mute()
        elif down and action == "pause":
            if self.studio.step_flow():
                return
            if self.studio.session:
                self.run(self.machine.toggle_pause())
            else:
                threading.Thread(target=self.studio.knob_enter, daemon=True).start()
        elif down and action in ("flow_prev", "flow_next"):
            self.studio.turn(1 if action == "flow_next" else -1)

    def on_escape(self):
        if self.studio.pick:
            self.studio.step_cancel()
        elif self.machine.recording:
            self.run(self.machine.cancel())
        else:
            self.studio.cancel()  # recognising or rewriting

    def run(self, cmds, from_pad=False):
        for cmd in cmds:
            if cmd[0] == "start":
                log.info("dictation start requested")
                self.set_tray("rec")
                try:
                    self.studio.start_session(cmd[1], from_pad)
                    s = self.studio.session
                    self.capsule.start(self.tag(s.flow if s else "clean"), self.hint(),
                                       self.deps.place(s.target) if s and s.target else None)
                except Exception as exc:
                    log.error("start_session failed\n%s", "".join(traceback.format_tb(exc.__traceback__)))
                    self.studio.session = None
                    self.machine.finished()
                    self.capsule.error(self.deps.message(exc, "开麦失败，请重试"))
                    self.set_tray(self.idle_tray_state())
            elif cmd[0] == "latched":
                self.capsule.set_hint(self.hint())
            elif cmd[0] in ("pause", "resume"):
                self.studio.pause(cmd[0] == "pause")
                self.capsule.set_paused(cmd[0] == "pause")
                self.capsule.set_hint("按一下旋钮继续 · 按开麦键收工 · Esc 作废" if cmd[0] == "pause" else self.hint())
            elif cmd[0] == "stop":
                log.info("dictation stop requested")
                self.studio.stop_session()
                self.capsule.busy(self.capsule.tag, "识别中…")
                self.set_tray("busy")
            elif cmd[0] == "cancel":
                self.studio.cancel()

    @staticmethod
    def tag(flow):
        return flows.FLOWS.get(flow, {}).get("tag", "EDIT")

    def on_capsule_click(self):
        if self.capsule.state == "error":
            self.capsule.hide_now()
            self.show_window("rules")

    # ---------- core events ----------
    def on_core(self, kind, payload_json):
        if kind == "pick_import":
            self.pick_import()
            return
        if kind == "pick_songs":
            self.pick_songs()
            return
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
            if st == "rec":
                c.set_tag(self.tag(p.get("flow")))
            elif st == "busy":
                c.busy(c.tag, "AI 正在改稿… · Esc 直接贴原话")
            elif st == "done":
                if p.get("warn"):
                    c.warn("HOLD UP", f'{p["warn"]} · {p.get("chars", 0)} 字')
                else:
                    app = p.get("app") or "光标处"
                    c.done(f"塞进《{app}》了 · {p.get('chars', 0)} 字")
            elif st == "warn":
                if p.get("result") == "copied":
                    c.warn("HOLD UP", "窗口换了 · 已复制，Ctrl+V 贴上")
                elif p.get("result") == "admin":
                    c.warn("HOLD UP", "这个窗口是管理员身份，贴不进去 · 已复制，Ctrl+V 贴上", 5000)
                elif p.get("result") == "kept":
                    c.warn("HOLD UP", p.get("warn") or "没改成，选中的文字没动", 3500)
                else:
                    c.error("没能输入，文字已留在 TAPES 里")
            elif st == "cancelled":
                c.warn("CUT", "这段作废了 · TAPES 里还能找回", 1800)
            elif st == "empty":
                c.warn("…", "没听到你说话", 1500)
            elif st == "error":
                c.error(p.get("msg") or "听写失败")
        elif kind == "source":
            c.set_source(p.get("via", ""))
            log.info("microphone: %s", p.get("via"))
        elif kind == "waking":
            if c.state == "rec":
                c.set_waiting(("键盘重连中，刚才说的都留着" if p.get("again") else "键盘唤醒中，稍等再说") if p.get("on") else "")
        elif kind == "switch":
            st, tag = p.get("state"), self.tag(p.get("flow"))
            if st in ("choose", "busy"):
                c.busy(tag, "换成这个版本…" if st == "choose" else "AI 正在写这个版本…")
            elif st == "done":
                c.done(f"换成 {tag} 版了")
            else:
                c.warn("HOLD UP", p.get("msg") or "没换成")
        elif kind == "steps":
            self.show_step(p)
            return
        elif kind == "battery":
            percent = p.get("percent")
            self.battery_label = "" if percent is None else f"键盘电量 {percent}%"
            self.tooltip()
        elif kind == "hide_window":
            if self.window is not None:
                self.window.showMinimized()
            return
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
            elif p.get("result") == "admin":
                c.warn("HOLD UP", "管理员窗口贴不进去 · 已复制，Ctrl+V 贴上")
            else:
                c.error("没贴上，文字还在 TAPES 里")
        elif kind == "engine":
            log.info("model engine state: %s pid=%s", p.get("state", "unknown"), os.getpid())
            if p.get("state") == "error":
                log.warning("model load failed pid=%s: %s", os.getpid(), p.get("msg"))
            ok = p.get("state") == "ready"
            if ok and not self.timed:
                self.timed = True
                lap("models ready")
            loading = p.get("state") == "loading"
            label = "引擎就绪" if ok else "模型加载中" if loading else p.get("msg") or "模型不可用"
            self.engine_label = label
            self.tooltip()
            self.reload_action.setVisible(p.get("state") == "error")
            if p.get("state") == "error":
                self.tray.showMessage("BabeaT Studio", p.get("msg") or "模型不可用", QSystemTrayIcon.Warning)
            if self.tray_state in ("off", "ready", "live"):
                self.set_tray(self.idle_tray_state())
        elif kind == "meeting":
            self.meet_action.setChecked(bool(p.get("on")))
            on_air = bool(p.get("auto") and p.get("on_air"))
            if on_air and not self.mic_shown and not self.studio.session:
                c.done("会议麦克风已接通" + (" · 静音中" if p.get("muted") else ""))
            self.mic_shown = on_air
            if p.get("error"):
                self.tray.showMessage("BabeaT Studio", p["error"], QSystemTrayIcon.Warning)
            if self.tray_state in ("off", "ready", "live"):
                self.set_tray(self.idle_tray_state())
        elif kind == "play":
            self.apply_bindings()
            self.play_action.setChecked(bool(p.get("on")))
        elif kind == "settings":
            self.machine.set_mode(p.get("trigger_mode"))
            self.apply_bindings()
            for act in self.flow_group.actions():
                act.setChecked(act.data() == p.get("default_flow"))
        elif kind == "toast":
            if p.get("kind") in ("battery", "admin") or self.studio.session:
                self.tray.showMessage("BabeaT Studio", p.get("msg", ""), QSystemTrayIcon.Warning)
            else:
                c.warn("…", p.get("msg", ""), 3000)
        if self.window is not None and kind not in ("preview", "level", "ai_delta"):
            self.bridge.push.emit(kind, payload_json)

    def show_step(self, p):
        c, state = self.capsule, p.get("state")
        if state == "pick":
            c.pick(p["title"], p["names"], p["index"])
        elif state == "cancel":
            c.hide_now()
        elif state == "note":
            if self.studio.session:  # the bar belongs to the recording
                self.tray.showMessage("BabeaT Studio", p.get("msg", ""), QSystemTrayIcon.Information)
            else:
                c.warn("HOLD UP", p.get("msg", ""))
        elif state == "pasted":
            c.done(f"{p['label']}　→　下次 {p['next']}" if not p.get("wrapped") else f"{p['label']} · 走完了，下次从头来")
        elif state in ("copied", "admin"):
            c.warn("HOLD UP", f"{p['label']} 已复制，Ctrl+V 贴上")
        else:
            c.error(f"{p['label']} 没贴上，再按一次")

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
                        flows=flows.FLOWS, edit_prompt=flows.EDIT_PROMPT, terminals=sorted(apps.TERMINALS), meeting=s.meeting_state(),
                        keyboard=s.keyboard_state(), today=s.today(), devices=devices, play=s.play_state(),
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
        if method == "reloadEngine":
            return s.reload_engine()
        if method == "pasteEntry":
            return s.paste_entry(int(args[0]))
        if method == "exportDay":
            return s.export_day(args[0], args[1])
        if method == "addTerm":
            return s.add_term(args[0])
        if method == "compareLanguage":
            return s.compare_language(int(args[0]))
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
        if method == "sounds":
            return s.sound_state()
        if method == "soundPut":
            return s.sound_put(args[0], args[1], args[2])
        if method == "soundClear":
            return s.sound_clear(args[0])
        if method == "soundBoot":
            return s.sound_boot(args[0])
        if method == "soundPlay":
            s.sound_play(args[0])
            return True
        if method == "soundWrite":
            return s.sound_write()
        if method == "soundCancel":
            return s.sound_cancel()
        if method == "playMode":
            return s.set_play(args[0])
        if method == "beats":
            return dict(s.beats.state(), play=s.play_state())
        if method == "beatsSave":
            s.beats.save(args[0])
            return True
        if method == "beatAdd":
            return dict(id=s.beats.add(args[0], args[1]), samples=s.beats.samples)
        if method == "beatRead":
            return s.beats.read(args[0])
        if method == "beatOut":
            return s.beat_out_start(int(args[0]))
        if method == "beatOutAdd":
            return s.beat_out_add(args[0], args[1], bool(args[2]))
        if method == "beatRemove":
            s.beats.remove(args[0])
            return s.beats.samples
        if method == "sessions":
            return s.sessions.list()
        if method == "sessionStart":
            return s.sessions.start()
        if method == "sessionPut":
            s.sessions.put(args[0], int(args[1]), args[2])
            return True
        if method == "sessionFinish":
            s.sessions.finish(args[0], args[1])
            return s.sessions.list()
        if method == "sessionMeta":
            return s.sessions.meta(args[0])
        if method == "sessionRead":
            return s.sessions.read(args[0], args[1], args[2])
        if method == "sessionRemove":
            s.sessions.remove(args[0])
            return s.sessions.list()
        if method == "songs":
            return s.songs.list()
        if method == "songsPick":  # the dialog belongs to the window's thread
            self.pump.core.emit("pick_songs", "{}")
            return True
        if method == "songRead":
            return s.songs.read(args[0], args[1])
        if method == "songLearn":
            s.songs.learn(args[0], args[1])
            return True
        if method == "songRemove":
            s.songs.remove(args[0])
            return s.songs.list()
        if method == "workflow":
            return s.workflow(*args)
        if method == "setup":
            return s.setup(args[0])
        if method == "exportAll":
            out = s.export_all(VERSION)
            self.deps.reveal(out["path"])
            return dict(name=out["name"], flows=out["flows"])
        if method == "importAll":
            self.pump.core.emit("pick_import", "{}")
            return True
        if method == "checkUpdate":
            return s.check_update(VERSION)
        if method == "openDownloads":
            return s.open_downloads()
        if method == "exportLog":
            return s.export_log()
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

    splash = None
    if not tray_only:
        splash = QSplashScreen(opening_picture(), Qt.WindowStaysOnTopHint)
        splash.show()
        qapp.processEvents()
        lap("splash")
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
    app = StudioApp(qapp, show_window=not tray_only, splash=splash)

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
