"""TAPE 悬浮条: the gaffer-tape strip shown at the bottom of the screen.

Always on top, never takes focus (text must keep going to the user's window).
States: rec -> busy -> done | warn | error | cancelled.
"""
import math
import random
import sys
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QLinearGradient,
                           QPainter, QPainterPath, QPen)
from PySide6.QtWidgets import QWidget

import flows
from meter import Meter

ACID = QColor("#D8FF3E")
REC = QColor("#FF3B2F")
PINK = QColor("#FF7EB6")
YELLOW = QColor("#FFC83D")
PAPER = QColor("#F3EEE2")
RULE = QColor("#CFD8DF")
MARGIN = QColor("#E46A58")
INK = QColor("#1B1A18")
GREY = QColor("#8F897E")

W, H = 680, 176
TAPE_Y, TAPE_H = 82, 48


def _family(preferred, fallback):
    from PySide6.QtGui import QFontDatabase
    families = set(QFontDatabase.families())
    for name in preferred:
        if name in families:
            return name
    return fallback


class Capsule(QWidget):
    clicked = Signal()

    def __init__(self):
        flags = (Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool |
                 Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        super().__init__(None, flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self.resize(W, H)
        self.pick_fonts()
        self.state = "idle"
        self.tag = "CLEAN"
        self.msg = ""
        self.hint = ""
        self.preview = ""
        self.meter = Meter()
        self.levels = [0.0] * self.meter.bars
        self.t0 = time.monotonic()
        self.paused_at = None
        self.source = ""        # which way the sound comes: USB, 蓝牙 or 电脑
        self.names, self.index = [], 0   # workflow cards while choosing one
        self.waiting = ""       # replaces the level meter while there is no sound yet
        self.place = None       # (x, y) in the target window; decides the screen
        self.burst_at = None
        self.splat = []
        self.anim = QTimer(self)
        self.anim.setInterval(33)
        self.anim.timeout.connect(self._tick)
        self.hider = QTimer(self)
        self.hider.setSingleShot(True)
        self.hider.timeout.connect(self._fade)
        self._noactivate_done = False

    # ---------- public API ----------
    def pick_fonts(self):
        """Again when our own fonts have been loaded."""
        self.display = _family(("Anton", "Rubik Spray Paint"), "Impact")
        self.hand = _family(("LXGW WenKai Screen", "LXGW WenKai", "KaiTi", "楷体"), "Microsoft YaHei UI")
        self.mono = _family(("Cascadia Code", "Consolas"), "Courier New")
        self.update()

    def start(self, tag, hint, place=None):
        self.hider.stop()
        self.place, self.paused_at, self.waiting, self.source = place, None, "", ""
        self.state, self.tag, self.hint, self.preview, self.msg = "rec", tag, hint, "", ""
        self.meter.reset()
        self.levels = [0.0] * self.meter.bars
        self.t0 = time.monotonic()
        self.burst_at = None
        self._show()

    def set_hint(self, hint):
        self.hint = hint
        self.update()

    def set_source(self, source):
        self.source = source
        self.update()

    def set_tag(self, tag):
        self.tag = tag
        self.update()

    def set_paused(self, on):
        now = time.monotonic()
        if on and self.paused_at is None:
            self.paused_at = now
        elif not on and self.paused_at is not None:
            self.t0 += now - self.paused_at  # the clock shows recorded time
            self.paused_at = None
        self.update()

    def set_waiting(self, text):
        self.waiting = text
        self.update()

    def set_level(self, v):
        self.meter.feed(v, time.monotonic())

    def set_preview(self, text):
        self.preview = text or ""
        self.update()

    def pick(self, title, names, index):
        """Choosing a workflow card: the steps on the paper, the chosen one below."""
        self.hider.stop()
        self.names, self.index = names, index
        name = f"{index} {names[index]}" if names else "还没有卡片"
        self.state, self.tag, self.msg, self.source = "pick", title[:10], name, ""
        self.hint = "松手贴出 · 转动选步骤 · 按旋钮换流程 · Esc 取消"
        self._show()

    def busy(self, tag, msg):
        self.hider.stop()
        self.state, self.tag, self.msg = "busy", tag, msg
        self._show()

    def done(self, msg):
        self._finish("done", "DROP ✓", msg, 1800)
        self.burst_at = time.monotonic()
        rnd = random.Random()
        self.splat = [(rnd.uniform(-0.25, 1.25), rnd.uniform(-0.9, 1.9), rnd.uniform(2, 9),
                       ACID if rnd.random() < 0.7 else PINK) for _ in range(26)]

    def warn(self, tag, msg, ms=2600):
        self._finish("warn", tag, msg, ms)

    def error(self, msg):
        self._finish("error", "!", msg, 4000)

    def hide_now(self):
        self.hider.stop()
        self.state = "idle"
        self.anim.stop()
        self.hide()

    # ---------- internals ----------
    def _finish(self, state, tag, msg, ms):
        self.state, self.tag, self.msg = state, tag, msg
        self._show()
        self.hider.start(ms)

    def _fade(self):
        self.hide_now()

    def _show(self):
        screen = self._screen() or QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        g = screen.availableGeometry()
        self.move(int(g.center().x() - W / 2), int(g.bottom() - H - 18))
        if not self.isVisible():
            self.show()
        self._noactivate()
        self.anim.start()
        self.update()

    def _screen(self):
        """The screen with the window that receives the text. Windows gives
        physical pixels; Qt places screens in scaled ones."""
        if not self.place:
            return None
        x, y = self.place
        for screen in QGuiApplication.screens():
            g, k = screen.geometry(), screen.devicePixelRatio()
            if g.x() <= x < g.x() + g.width() * k and g.y() <= y < g.y() + g.height() * k:
                return screen
        return None

    def _noactivate(self):
        if self._noactivate_done or not sys.platform.startswith("win"):
            return
        try:
            import ctypes
            hwnd = int(self.winId())
            u = ctypes.windll.user32
            GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TOPMOST = -20, 0x08000000, 0x80, 0x8
            get = getattr(u, "GetWindowLongPtrW", u.GetWindowLongW)
            setter = getattr(u, "SetWindowLongPtrW", u.SetWindowLongW)
            get.restype = ctypes.c_ssize_t
            setter.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            setter(hwnd, GWL_EXSTYLE, get(hwnd, GWL_EXSTYLE) | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST)
            self._noactivate_done = True
        except Exception:
            pass

    def _tick(self):
        if self.state == "rec":
            self.levels = self.meter.step(time.monotonic())
        self.update()

    def mousePressEvent(self, event):
        self.clicked.emit()

    # ---------- painting ----------
    def _font(self, family, px, bold=False):
        f = QFont(family)
        f.setPixelSize(px)
        f.setBold(bold)
        return f

    def _tape_width(self):
        if self.state == "rec":
            return 380
        fm = QFontMetricsF(self._font(self.hand, 17))
        tag = QFontMetricsF(self._font(self.display, 14)).horizontalAdvance(self.tag)
        return max(260, min(W - 40, fm.horizontalAdvance(self.msg) + max(150, tag + 80)))

    def _tape_path(self, r):
        path = QPainterPath()
        teeth = 5
        path.moveTo(r.left() + 3, r.top())
        path.lineTo(r.right() - 3, r.top())
        for i in range(teeth + 1):
            y = r.top() + r.height() * i / teeth
            path.lineTo(r.right() - (6 if i % 2 else 0), y)
        path.lineTo(r.left() + 3, r.bottom())
        for i in range(teeth, -1, -1):
            y = r.top() + r.height() * i / teeth
            path.lineTo(r.left() + (6 if i % 2 else 0), y)
        path.closeSubpath()
        return path

    def paintEvent(self, event):
        if self.state == "idle":
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        tw = self._tape_width()
        tape = QRectF((W - tw) / 2, TAPE_Y, tw, TAPE_H)
        p.save()
        p.translate(tape.center())
        p.rotate(-1)
        p.translate(-tape.center())
        self._paint_burst(p, tape)
        self._paint_drips(p, tape)
        fill = {"done": ACID, "warn": YELLOW, "error": REC}.get(self.state)
        if fill is None:
            grad = QLinearGradient(tape.topLeft(), tape.bottomLeft())
            grad.setColorAt(0, QColor("#2A2826"))
            grad.setColorAt(1, QColor("#161514"))
            fill = grad
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 90))
        p.drawPath(self._tape_path(tape.translated(0, 5)))
        p.setBrush(fill)
        p.drawPath(self._tape_path(tape))
        x = self._paint_sticker(p, tape)
        if self.state == "rec":
            self._paint_rec(p, tape, x)
        else:
            self._paint_message(p, tape, x)
        p.restore()
        if self.state == "rec":
            self._paint_preview(p, tape)
            self._paint_hint(p, tape)
        elif self.state == "pick":
            self._paint_steps(p)
            self._paint_hint(p, tape)
        p.end()

    def _paint_sticker(self, p, tape):
        f = self._font(self.display, 14)
        fm = QFontMetricsF(f)
        w = fm.horizontalAdvance(self.tag) + 16
        r = QRectF(tape.left() + 14, tape.center().y() - 12, w, 24)
        p.save()
        p.translate(r.center())
        p.rotate(-5)
        p.translate(-r.center())
        dark = self.state in ("done", "warn", "error")
        p.setBrush(QColor("#111") if dark else ACID)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(r, 2, 2)
        p.setPen({"done": ACID, "warn": YELLOW, "error": QColor("#fff")}.get(self.state, QColor("#111")))
        p.setFont(f)
        p.drawText(r, Qt.AlignCenter, self.tag)
        p.restore()
        return r.right() + 14

    def _paint_rec(self, p, tape, x):
        cy = tape.center().y()
        if self.paused_at is not None or self.waiting:
            p.setPen(Qt.NoPen)
            p.setBrush(YELLOW)
            if self.paused_at is not None:
                p.drawRect(QRectF(x, cy - 7, 4, 14))
                p.drawRect(QRectF(x + 8, cy - 7, 4, 14))
            else:
                k = 0.5 + 0.5 * math.sin(time.monotonic() * 5)
                p.drawEllipse(QPointF(x + 6, cy), 3 + 3 * k, 3 + 3 * k)
            p.setPen(PAPER)
            p.setFont(self._font(self.hand, 17))
            p.drawText(QRectF(x + 24, tape.top(), tape.right() - x - 90, tape.height()),
                       Qt.AlignVCenter | Qt.AlignLeft, "暂停了" if self.paused_at is not None else self.waiting)
            self._paint_clock(p, tape)
            return
        pulse = 0.75 + 0.25 * math.sin(time.monotonic() * 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 59, 47, int(90 * pulse)))
        p.drawEllipse(QPointF(x + 5, cy), 9, 9)
        p.setBrush(REC)
        p.drawEllipse(QPointF(x + 5, cy), 5, 5)
        p.setFont(self._font(self.display, 15))
        p.setPen(REC)
        p.drawText(QRectF(x + 14, cy - 12, 40, 24), Qt.AlignVCenter | Qt.AlignLeft, "REC")
        bx = x + 56
        for i, v in enumerate(self.levels):
            h = 4 + v * 26
            p.setBrush(PAPER if i % 3 == 2 else ACID)
            p.drawRoundedRect(QRectF(bx + i * 8, cy - h / 2, 4, h), 2, 2)
        self._paint_clock(p, tape)

    def _paint_clock(self, p, tape):
        cy = tape.center().y()
        secs = int((self.paused_at or time.monotonic()) - self.t0)
        p.setPen(QColor("#B9B2A4"))
        p.setFont(self._font(self.mono, 13))
        p.drawText(QRectF(tape.right() - 64, cy - 12, 56, 24), Qt.AlignVCenter | Qt.AlignRight,
                   f"{secs // 60:02d}:{secs % 60:02d}")

    def _paint_message(self, p, tape, x):
        cy = tape.center().y()
        if self.state == "busy":
            ang = (time.monotonic() * 400) % 360
            c = QPointF(x + 11, cy)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#111"))
            p.drawEllipse(c, 11, 11)
            p.setPen(QPen(QColor("#3A3835"), 1))
            p.setBrush(Qt.NoBrush)
            for r in (5, 7.5, 9.5):
                p.drawEllipse(c, r, r)
            p.setPen(QPen(QColor(255, 255, 255, 120), 2))
            p.drawArc(QRectF(c.x() - 9, c.y() - 9, 18, 18), int(ang * 16), 50 * 16)
            p.setPen(Qt.NoPen)
            p.setBrush(ACID)
            p.drawEllipse(c, 3, 3)
            x += 30
        p.setPen(QColor("#111") if self.state in ("done", "warn") else QColor("#fff") if self.state == "error" else PAPER)
        p.setFont(self._font(self.hand, 17))
        p.drawText(QRectF(x, tape.top(), tape.right() - x - 14, tape.height()),
                   Qt.AlignVCenter | Qt.AlignLeft, self.msg)

    def _paint_drips(self, p, tape):
        if self.state != "rec":
            return
        grow = min(1.0, (time.monotonic() - self.t0) / 2.0)
        p.setPen(Qt.NoPen)
        p.setBrush(ACID)
        for fx, w, h in ((0.18, 5, 16), (0.41, 4, 10), (0.66, 6, 19), (0.83, 4, 12)):
            x = tape.left() + tape.width() * fx
            hh = h * grow
            p.drawRoundedRect(QRectF(x, tape.bottom() - 4, w, hh + 4), w / 2, w / 2)
            p.drawEllipse(QPointF(x + w / 2, tape.bottom() + hh), w / 2 + 1.5, w / 2 + 1.5)

    def _paint_burst(self, p, tape):
        if self.state != "done" or self.burst_at is None:
            return
        k = min(1.0, (time.monotonic() - self.burst_at) / 0.4)
        k = 1 - (1 - k) ** 3
        p.setPen(Qt.NoPen)
        for i, (fx, fy, r, color) in enumerate(self.splat):
            cx = tape.left() + tape.width() * (0.5 + (fx - 0.5) * k)
            cy = tape.top() + tape.height() * (0.5 + (fy - 0.5) * k)
            p.setBrush(color)
            p.drawEllipse(QPointF(cx, cy), r * k, r * k)
        p.setBrush(ACID)
        p.drawEllipse(QPointF(tape.left() + 10, tape.center().y()), 26 * k, 22 * k)
        p.setBrush(PINK)
        p.drawEllipse(QPointF(tape.right() - 8, tape.center().y() + 6), 18 * k, 16 * k)

    def _paint_preview(self, p, tape):
        if not self.preview:
            return
        f = self._font(self.hand, 18)
        fm = QFontMetricsF(f)
        maxw = W - 90
        text, width = "", 0.0
        for ch in reversed(self.preview.replace("\n", " ")):
            cw = fm.horizontalAdvance(ch)
            if width + cw > maxw:
                text = "…" + text
                break
            text, width = ch + text, width + cw
        strip = QRectF((W - min(maxw, width) - 70) / 2, 14, min(maxw, width) + 70, 40)
        p.save()
        p.translate(strip.center())
        p.rotate(-1)
        p.translate(-strip.center())
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawRect(strip.translated(0, 4))
        p.setBrush(PAPER)
        p.drawRect(strip)
        p.setPen(QPen(RULE, 1))
        p.drawLine(QPointF(strip.left(), strip.bottom() - 6), QPointF(strip.right(), strip.bottom() - 6))
        p.setPen(QPen(MARGIN, 2))
        p.drawLine(QPointF(strip.left() + 26, strip.top()), QPointF(strip.left() + 26, strip.bottom()))
        p.setFont(f)
        x = strip.left() + 38
        base = strip.top() + 27
        for seg, filler in flows.mark_fillers(text):
            w = fm.horizontalAdvance(seg)
            p.setPen(GREY if filler else INK)
            p.drawText(QPointF(x, base), seg)
            if filler:
                p.setPen(QPen(QColor("#111"), 3))
                p.drawLine(QPointF(x, base - 6), QPointF(x + w, base - 6))
            x += w
        p.restore()

    def _paint_steps(self, p):
        """The steps in a row, with the chosen one kept in the middle."""
        f = self._font(self.hand, 17)
        fm = QFontMetricsF(f)
        labels = [f"{i} {n}" for i, n in enumerate(self.names)]
        widths = [fm.horizontalAdvance(x) + 22 for x in labels]
        if not labels:
            return
        total, room = sum(widths), W - 60
        left = (W - total) / 2 if total <= room else W / 2 - sum(widths[:self.index]) - widths[self.index] / 2
        if total > room:  # do not leave a gap at either end
            left = max(min(left, 30), W - 30 - total)
        strip = QRectF((W - min(total, room)) / 2 - 8, 16, min(total, room) + 16, 38)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 70))
        p.drawRect(strip.translated(0, 4))
        p.setBrush(PAPER)
        p.drawRect(strip)
        p.save()
        p.setClipRect(strip)
        p.setFont(f)
        x = left
        for i, (label, w) in enumerate(zip(labels, widths)):
            r = QRectF(x, strip.top() + 5, w, 28)
            if i == self.index:
                p.setPen(Qt.NoPen)
                p.setBrush(INK)
                p.drawRoundedRect(r.adjusted(2, 0, -2, 0), 4, 4)
            p.setPen(ACID if i == self.index else INK if i > self.index else GREY)
            p.drawText(r, Qt.AlignCenter, label)
            x += w
        p.restore()

    def _paint_hint(self, p, tape):
        hint = " · ".join(x for x in (self.source, self.hint) if x)
        if not hint:
            return
        f = self._font("Microsoft YaHei UI", 12)
        fm = QFontMetricsF(f)
        w = fm.horizontalAdvance(hint) + 20
        r = QRectF((W - w) / 2, tape.bottom() + 24, w, 22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 150))
        p.drawRoundedRect(r, 2, 2)
        p.setPen(QColor("#fff"))
        p.setFont(f)
        p.drawText(r, Qt.AlignCenter, hint)
