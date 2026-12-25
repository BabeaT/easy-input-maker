"""Put the filmed chapters together: picture, keyboard, subtitles, voice, music.

python compose.py WORK_DIR part NAME      one part (open, close or a chapter)
python compose.py WORK_DIR join OUT.mp4   all parts, with chapter marks and .srt
python compose.py WORK_DIR still NAME SECOND OUT.png
"""
import json, os, subprocess, sys, wave
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"; sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent; DESKTOP = HERE.parents[2] / "desktop"; WORK = Path(sys.argv[1]).resolve(); sys.path[:0] = [str(HERE)]
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QRadialGradient
import story, voice

app = QGuiApplication([]); W, H, FPS, RATE = 1920, 1080, 30, 48000
for f in [*(DESKTOP / "ui" / "fonts").glob("*.ttf"), *(WORK / "fonts").glob("*.ttf")]: QFontDatabase.addApplicationFont(str(f))
ACID, PINK, RED, PAPER, INK, DIM = (QColor(c) for c in ("#D8FF3E", "#FF7EB6", "#FF3B2F", "#F3EEE2", "#141414", "#8F897E"))
UI = QRectF(24, 24, 1400, 950); SIDE = QRectF(1456, 24, 440, 950)
NAMES = ["简单玩法", "跟我打", "打碟", "鼓机", "五轨"]


def font(family, px, bold=False):
    f = QFont(family); f.setPixelSize(px); f.setBold(bold); return f


BODY = lambda px, bold=False: font("Noto Sans SC", px, bold)
HEAD = lambda px: font("ZCOOL QingKe HuangYou", px)
clamp = lambda v, a=0., b=1.: max(a, min(b, v)); ease = lambda x: 1 - (1 - clamp(x)) ** 3


def text(p, x, y, w, h, s, f, color, how=Qt.AlignLeft | Qt.AlignVCenter):
    p.setFont(f); p.setPen(color); p.drawText(QRectF(x, y, w, h), int(how), s)


def pieces(line, seconds):
    """A line as subtitles of at most 26 characters, cut where one would breathe."""
    parts, now = [], ""
    for ch in line:
        now += ch
        if ch in "。！？，：；" and (len(now) >= 14 or ch in "。！？"): parts.append(now); now = ""
    if now: parts.append(now)
    joined = []
    for s in parts:
        if joined and len(joined[-1]) + len(s) <= 24: joined[-1] += s
        else: joined.append(s)
    total = sum(map(len, joined)); at = 0; out = []
    for s in joined: d = seconds * len(s) / total; out.append((at, at + d, s.rstrip("。，"))); at += d
    return out


def sound(path):
    with wave.open(str(path)) as w:
        n, c, r = w.getnframes(), w.getnchannels(), w.getframerate(); x = np.frombuffer(w.readframes(n), "<i2").astype("float32").reshape(-1, c) / 32768
    if c == 1: x = np.repeat(x, 2, 1)
    if r != RATE: t = np.arange(int(len(x) * RATE / r)) * r / RATE; x = np.stack([np.interp(t, np.arange(len(x)), x[:, i]) for i in (0, 1)], 1).astype("float32")
    return x


class Part:
    """length, says [(at, text, wav, seconds)], a picture for every moment, and the music under it."""
    def __init__(self, name):
        self.name = name; self.shots = []; self.events = []
        if name in ("open", "close"):
            at = 1.2 if name == "open" else .8; self.says = []
            for t, v in getattr(story, name.upper()):
                f = voice.name(voice.spoken(v or t)) + ".wav"; long = len(sound(WORK / "voice" / f)) / RATE; self.says.append((at, t, f, long)); at += long + .4
            self.length = at + (1.2 if name == "open" else 2.6); self.music = None
        else:
            self.dir = next((WORK / "film").glob(name + "*")); d = json.loads((self.dir / "events.json").read_text(encoding="utf-8")); self.length, self.shots, self.events = d["length"], d["shots"], d["events"]; self.music = d["sound"]
            self.says = [(e[0], *e[2:5]) for e in self.events if e[1] == "say"]; self.number = [c.__name__ for c in story.CHAPTERS].index(self.dir.name) + 1
        self.i = -1; self.image = None

    def subtitles(self): return [(at + a, at + b, s) for at, t, _, long in self.says for a, b, s in pieces(t, long)]
    def last(self, kind, t): return next((e for e in reversed(self.events) if e[1] == kind and e[0] <= t), None)

    def mix(self):
        n = int(self.length * RATE); music = np.zeros((n, 2), "float32"); talk = np.zeros((n, 2), "float32"); want = np.full(n // 480 + 2, .8, "float32")
        if self.music is not None:
            x = sound(self.dir / "sound.wav"); a = int(self.music * RATE); x = x[max(0, -a):]; a = max(0, a); x = x[:n - a]; music[a:a + len(x)] = x
        else:
            x = sound(WORK / "songs" / "示例歌 夜车.wav"); a = int((23.2 if self.name == "open" else 31) * RATE); music[:] = x[a:a + n] * .8
        for at, _, f, long in self.says:
            x = sound(WORK / "voice" / f); a = int(at * RATE); x = x[:n - a]; talk[a:a + len(x)] += x; want[max(0, int((at - .18) * 100)):int((at + long + .1) * 100)] = .2
        level = np.empty_like(want); now = want[0]
        for i, w in enumerate(want): now += (w - now) * (.16 if w < now else .05); level[i] = now # quickly out of the way, slowly back
        music *= np.interp(np.arange(n), np.arange(len(level)) * 480, level)[:, None]; f = int(.5 * RATE); music[-f:] *= np.linspace(1, 0, f)[:, None]; music[:f // 2] *= np.linspace(0, 1, f // 2)[:, None]
        out = music + talk * 1.5; return np.where(np.abs(out) < .8, out, np.sign(out) * (.8 + .18 * np.tanh((np.abs(out) - .8) / .18)))

    # --- one picture ---
    def draw(self, p, t):
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing); p.fillRect(0, 0, W, H, QColor("#0F0E0D"))
        if self.name in ("open", "close"): self.card(p, t)
        else: self.film(p, t)
        for a, b, s in self.subtitles():
            if a <= t < b + .12: f = BODY(38, True); text(p, 40, 984, W - 80, 76, s, f, PAPER, Qt.AlignCenter); break

    def film(self, p, t):
        while self.i + 1 < len(self.shots) and self.shots[self.i + 1] <= t + .001: self.i += 1; self.image = None
        if self.image is None: self.image = QImage(str(self.dir / f"{max(0, self.i):05d}.jpg"))
        path = QPainterPath(); path.addRoundedRect(UI, 14, 14); p.save(); p.setClipPath(path); p.drawImage(UI, self.image)
        for e in self.events: # a frame around what the voice talks about
            if e[1] == "box" and e[0] <= t <= e[0] + e[6]:
                k = ease((t - e[0]) / .3) * clamp((e[0] + e[6] - t) / .25); r = QRectF(e[2], e[3], e[4], e[5]).translated(UI.topLeft()).adjusted(-10, -10, 10, 10); c = QColor(RED); c.setAlphaF(k); p.setPen(QPen(c, 5)); p.setBrush(Qt.NoBrush); p.drawRoundedRect(r.adjusted(-12 * (1 - k), -12 * (1 - k), 12 * (1 - k), 12 * (1 - k)), 10, 10)
        self.pointer(p, t); p.restore(); p.setPen(QPen(QColor("#34312D"), 2)); p.setBrush(Qt.NoBrush); p.drawPath(path)
        name = self.last("title", t); text(p, SIDE.x(), 34, 440, 30, f"{self.number} / {len(story.CHAPTERS)}", BODY(22), DIM); text(p, SIDE.x(), 66, 440, 74, name[2], HEAD(66), ACID); text(p, SIDE.x(), 144, 440, 40, name[3], BODY(27), PAPER)
        self.keyboard(p, t); self.caption(p, t); self.ways(p, t)
        past = t - name[0]
        if past < 2.6: self.wipe(p, past, name)

    def pointer(self, p, t):
        m = self.last("move", t); c = self.last("click", t)
        if not m or t - max(m[0], c[0] if c else 0) > 2.6: return
        k = ease((t - m[0]) / .5); x = UI.x() + m[2] + (m[4] - m[2]) * k; y = UI.y() + m[3] + (m[5] - m[3]) * k
        if c and t - c[0] < .5: q = (t - c[0]) / .5; col = QColor(RED); col.setAlphaF(1 - q); p.setPen(QPen(col, 6)); p.setBrush(Qt.NoBrush); p.drawEllipse(QPointF(x, y), 12 + 40 * q, 12 + 40 * q)
        a = QPainterPath(QPointF(x, y))
        for dx, dy in ((0, 40), (10, 31), (17, 46), (24, 43), (17, 28), (30, 28)): a.lineTo(x + dx, y + dy)
        a.closeSubpath(); p.setPen(QPen(INK, 3)); p.setBrush(QColor("white")); p.drawPath(a)

    def state(self, t):
        """Which keys are down, how far the knob has been turned and whether it is pressed."""
        down, turned, moved, lately = {}, 0, -9, {}
        for e in self.events:
            if e[0] > t: break
            if e[1] == "key":
                if e[3]: down[e[2]] = e[0]; lately[e[2]] = e[0]
                else: down.pop(e[2], None); lately[e[2]] = e[0]
            elif e[1] == "turn": turned += e[2]; moved = e[0]; way = e[2]
        return down, turned, (way if t - moved < .35 else 0), lately

    def keyboard(self, p, t):
        down, turned, way, lately = self.state(t); x0, y0 = SIDE.x(), 236; body = QRectF(x0, y0, 440, 214); p.setPen(QPen(QColor("#4A4640"), 2)); p.setBrush(QColor("#E9E6DF")); p.drawRoundedRect(body, 22, 22)
        for i in range(8):
            k = f"pad{i}"; on = k in down; glow = 1 if on else clamp(1 - (t - lately.get(k, -9)) / .3); r = QRectF(x0 + 18 + (i % 4) * 69, y0 + 24 + (i // 4) * 86, 60, 78).translated(0, 4 if on else 0); r.setHeight(74)
            p.setPen(Qt.NoPen); p.setBrush(QColor("#B7B2A8")); p.drawRoundedRect(r.translated(0, 1 if on else 6), 10, 10); base = np.array([44, 42, 39]) * (1 - glow) + np.array([216, 255, 62]) * glow; p.setBrush(QColor(*map(int, base))); p.drawRoundedRect(r, 10, 10)
            text(p, r.x(), r.y(), r.width(), r.height(), str(i + 1), font("Anton", 32), INK if glow > .5 else PAPER, Qt.AlignCenter)
        c = QPointF(x0 + 366, y0 + 107); push = "fx_next" in down or t - lately.get("fx_next", -9) < .12; R = 50 if push else 55
        if push: p.setPen(Qt.NoPen); p.setBrush(ACID); p.drawEllipse(c, 66, 66)
        g = QRadialGradient(c - QPointF(16, 18), 90); g.setColorAt(0, QColor("#FFFFFF")); g.setColorAt(1, QColor("#8C8983")); p.setPen(QPen(QColor("#55514A"), 2)); p.setBrush(g); p.drawEllipse(c, R, R)
        p.save(); p.translate(c); p.rotate(turned * 15); p.setPen(Qt.NoPen); p.setBrush(RED); p.drawRoundedRect(QRectF(-4, -R + 7, 8, 24), 4, 4); p.restore()
        if way:
            p.setPen(QPen(RED, 7, Qt.SolidLine, Qt.RoundCap)); p.setBrush(Qt.NoBrush); ring = QRectF(c.x() - 66, c.y() - 66, 132, 132); p.drawArc(ring, 40 * 16, 100 * 16); end = np.deg2rad(40 if way > 0 else 140); q = QPointF(c.x() + 66 * np.cos(end), c.y() - 66 * np.sin(end)); a = QPainterPath(q); s = 1 if way > 0 else -1
            a.moveTo(q + QPointF(s * 11, 15)); a.lineTo(q + QPointF(s * 13, -9)); a.lineTo(q + QPointF(s * -12, 8)); a.closeSubpath(); p.setPen(Qt.NoPen); p.setBrush(RED); p.drawPath(a)

    def caption(self, p, t):
        e = self.last("show", t)
        if not e or t - e[0] > 9: return
        k = ease((t - e[0]) / .18) * clamp((9 - (t - e[0])) / .4); lines = e[2].split("\n"); small = len(lines) > 1; f = BODY(30 if small else 34, True); h = 48 * len(lines) + 34; wide = min(440, max(QFontMetricsF(f).horizontalAdvance(s) for s in lines) + 52); f = BODY(26, True) if wide >= 440 else f; r = QRectF(SIDE.x() + 220 - wide / 2, 492 + 14 * (1 - k), wide, h)
        p.save(); p.setOpacity(k); p.setPen(Qt.NoPen); p.setBrush(PINK); p.drawRoundedRect(r, 12, 12)
        for i, s in enumerate(lines): text(p, r.x(), r.y() + 17 + i * 48, r.width(), 48, s, f, INK, Qt.AlignCenter)
        p.restore()

    def ways(self, p, t):
        name = self.last("title", t)[2]
        for i, n in enumerate(NAMES):
            y = 690 + i * 54; on = n == name or (name == "接歌" and n == "打碟") or (name == "录嘴" and n == "五轨") or name == "合在一起玩"
            p.setPen(Qt.NoPen); p.setBrush(ACID if on else QColor("#211F1D")); p.drawRoundedRect(QRectF(SIDE.x(), y, 440, 46), 8, 8); text(p, SIDE.x() + 18, y, 40, 46, str(i + 1), font("Anton", 24), INK if on else DIM); text(p, SIDE.x() + 62, y, 300, 46, n, BODY(26, on), INK if on else DIM)
        text(p, SIDE.x(), 646, 440, 36, "双击旋钮，再按数字键换玩法", BODY(22), DIM)

    def wipe(self, p, past, name):
        k = ease(past / .35) if past < 1.9 else 1 - ease((past - 1.9) / .6); x = 0 if past < 1.9 else W * (1 - k); p.save(); p.setClipRect(QRectF(x if past >= 1.9 else 0, 0, W * k, H)); p.fillRect(0, 0, W, H, ACID); splat(p, 1560, 300, 210, PINK, 3); splat(p, 1700, 760, 120, INK, 5)
        text(p, 150, 300, 300, 90, f"第 {self.number} 段", BODY(44, True), INK); text(p, 140, 390, 1500, 230, name[2], HEAD(210), INK); text(p, 150, 640, 1300, 90, name[3], BODY(56, True), INK); p.restore()

    def card(self, p, t):
        g = QRadialGradient(QPointF(420, 200), 1300); g.setColorAt(0, QColor("#2C2A27")); g.setColorAt(1, QColor("#100F0E")); p.fillRect(0, 0, W, H, g); splat(p, 1650, 210, 190, PINK, 3); splat(p, *((210, 860, 130) if self.name == "open" else (1270, 600, 100)), RED, 8); splat(p, 1500, 850, 90, ACID, 5)
        if self.name == "open":
            k = ease(t / .5); p.save(); p.setOpacity(k); text(p, 160, 150 - 30 * (1 - k), 1400, 190, "BABEAT", font("Rubik Wet Paint", 170), ACID); text(p, 164, 350, 1500, 150, "娱乐模式怎么玩", HEAD(132), PAPER); p.restore(); start = self.says[1][0]
            for i, n in enumerate(NAMES):
                k = ease((t - start - i * .28) / .4)
                if k <= 0: continue
                r = QRectF(164 + i * 322, 620 + 60 * (1 - k), 300, 230); p.setOpacity(k); p.setPen(Qt.NoPen); p.setBrush(ACID if i == 0 and t > self.says[2][0] else QColor("#2B2926")); p.drawRoundedRect(r, 16, 16); lit = i == 0 and t > self.says[2][0]; text(p, r.x() + 24, r.y() + 16, 100, 80, str(i + 1), font("Anton", 58), INK if lit else ACID); text(p, r.x() + 24, r.y() + 120, 270, 80, n, HEAD(56), INK if lit else PAPER); p.setOpacity(1)
        else:
            rows = ["有线耳机，或者电脑喇叭", "键盘插着 USB，旋钮要新固件", "停不下来？点「全部停止」"]; text(p, 160, 70, 1400, 150, "记住三件事", HEAD(110), PAPER)
            for i, s in enumerate(rows):
                k = ease((t - self.says[i + 1][0]) / .4)
                if k > 0: p.setOpacity(k); text(p, 164 - 40 * (1 - k), 236 + i * 104, 100, 90, str(i + 1), font("Anton", 70), ACID); text(p, 260 - 40 * (1 - k), 236 + i * 104, 1400, 90, s, BODY(52, True), PAPER); p.setOpacity(1)
            k = ease((t - self.says[4][0]) / .4)
            if k > 0:
                p.setOpacity(k); text(p, 164, 590, 900, 80, "今天先试：简单玩法", HEAD(64), ACID); lit = int((t - self.says[4][0] - 2.6) / .45)
                for i, n in enumerate((1, 2, 3, 6)):
                    r = QRectF(164 + i * 200, 700, 170, 170); on = i <= lit; p.setPen(Qt.NoPen); p.setBrush(ACID if on else QColor("#2B2926")); p.drawRoundedRect(r, 18, 18); text(p, r.x(), r.y() + 8, 170, 100, str(n), font("Anton", 70), INK if on else PAPER, Qt.AlignCenter); text(p, r.x(), r.y() + 108, 170, 48, {1: "鼓", 2: "低音", 3: "和弦", 6: "旋律"}[n], BODY(30, True), INK if on else DIM, Qt.AlignCenter)
                p.setOpacity(1)
        if self.name == "close" and self.length - t < .8: c = QColor("#000"); c.setAlphaF(1 - (self.length - t) / .8); p.fillRect(0, 0, W, H, c)


def splat(p, x, y, r, color, seed):
    a = np.random.RandomState(seed); p.setPen(Qt.NoPen); p.setBrush(color); path = QPainterPath(); n = 26; spikes = [r * (.62 + .38 * a.rand() ** 2) for _ in range(n)]
    pts = [QPointF(x + s * np.cos(i / n * 2 * np.pi), y + s * np.sin(i / n * 2 * np.pi)) for i, s in enumerate(spikes)]; mid = lambda u, v: (u + v) / 2; path.moveTo(mid(pts[-1], pts[0]))
    for i in range(n): path.quadTo(pts[i], mid(pts[i], pts[(i + 1) % n]))
    p.drawPath(path)
    for _ in range(14): q, d = a.rand() * 6.28, r * (1.02 + a.rand() * .75); s = r * .09 * (a.rand() + .2); p.drawEllipse(QPointF(x + d * np.cos(q), y + d * np.sin(q)), s, s)


def order(): return ["open", *[c.__name__ for c in story.CHAPTERS], "close"]


def render(name):
    part = Part(name); out = WORK / "parts"; out.mkdir(exist_ok=True); n = int(part.length * FPS); x = part.mix()
    with wave.open(str(out / f"{name}.wav"), "wb") as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE); w.writeframes((np.clip(x[:n * RATE // FPS], -1, 1) * 32767).astype("<i2").tobytes())
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-threads", "2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-g", "60", str(out / f"{name}.mp4")], stdin=subprocess.PIPE)
    im = QImage(W, H, QImage.Format_RGB32)
    for i in range(n): p = QPainter(im); part.draw(p, i / FPS); p.end(); ff.stdin.write(im.constBits())
    ff.stdin.close(); assert ff.wait() == 0; print(name, f"{n / FPS:.1f} s, loudest {np.abs(x).max():.2f}", flush=True)


def clock(s, comma=","): ms = round(s * 1000); return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}{comma}{ms % 1000:03}"


def join(target):
    target = Path(target); parts = WORK / "parts"; at = 0; meta = [";FFMETADATA1", "title=BabeaT 娱乐模式视频教程"]; srt = []
    pcm = b""
    for name in order():
        part = Part(name); n = int(part.length * FPS); long = n / FPS; title = {"open": "开场", "close": "三个提醒"}.get(name) or next(e[2] for e in part.events if e[1] == "title"); meta += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={round(at * 1000)}", f"END={round((at + long) * 1000)}", f"title={title}"]; print(clock(at)[3:8], title)
        for a, b, s in part.subtitles(): srt.append(f"{len(srt) + 1}\n{clock(at + a)} --> {clock(at + b)}\n{s}\n")
        with wave.open(str(parts / f"{name}.wav")) as w: pcm += w.readframes(w.getnframes())
        at += long
    with wave.open(str(parts / "all.wav"), "wb") as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(pcm)
    (parts / "meta.txt").write_text("\n".join(meta), encoding="utf-8"); (parts / "list.txt").write_text("".join(f"file '{name}.mp4'\n" for name in order()), encoding="utf-8"); target.with_suffix(".srt").write_text("\n".join(srt), encoding="utf-8")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", parts / "list.txt", "-i", parts / "all.wav", "-i", parts / "meta.txt", "-map", "0:v", "-map", "1:a", "-map_metadata", "2", "-map_chapters", "2", "-c:v", "copy", "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", target], check=True); print(f"{at:.1f} s", target)


if __name__ == "__main__":
    if sys.argv[2] == "part": render(sys.argv[3])
    elif sys.argv[2] == "join": join(sys.argv[3])
    else:
        part = Part(sys.argv[3]); im = QImage(W, H, QImage.Format_RGB32)
        for i, s in enumerate(sys.argv[4].split(",")): p = QPainter(im); part.draw(p, float(s)); p.end(); im.save(sys.argv[5].replace(".png", f"{i}.png"))
