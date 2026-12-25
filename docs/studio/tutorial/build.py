"""Make docs/studio/06-使用教程.html: one file that works anywhere.

python build.py WORK_DIR    (WORK_DIR as in ../video/film.py, already filmed)
Pictures come from the film, sounds from the app's own code, and the two
display fonts are cut down to the characters used.
"""
import base64, json, os, re, subprocess, sys, tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage

HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[2]; UI = ROOT / "desktop" / "ui"; WORK = Path(sys.argv[1]).resolve(); app = QGuiApplication([])

# (name, what a press does, what holding it and turning the knob does)
WAYS = {
    "easy": ("简单玩法", "按一下加进来，再按一下拿掉。点旋钮换风格。", [("鼓", "底子，先开这个", ""), ("低音", "有它才有劲", ""), ("和弦", "定气氛", ""), ("镲", "往前推", ""), ("打击", "添一点热闹", ""), ("旋律", "主角", ""), ("花样", "偶尔来一下", ""), ("起哄", "嘿！", "")]),
    "teach": ("跟我打", "键盘上哪个亮就按哪个。九课的谱子在下面，点「听」先听听。", None),
    "deck": ("打碟", "点一个键，看它管什么。这里放不了你的歌，到 Studio 里试。", [("播放 / 暂停", "没有歌时，打开选歌窗口。", ""), ("跳到高潮", "直接跳过去，拍子不断。", "按住再转：换成开头、起来、结尾"), ("循环", "这一段一直重复。再按一次，继续往下放。", "按住再转：半、1、2、4 小节"), ("切片", "按住不放，声音碎成一小段一小段。", "按住再转：更碎或更疏"), ("回声", "按住就加，松手慢慢散掉。", ""), ("刹车", "像用手按住唱片。停住以后再按，又转起来。", ""), ("搓碟", "点一下，自己搓一拍。", "按住再来回转：自己搓"), ("抽低音", "按住没有低音，松手砸回来。", "")]),
    "pads": ("鼓机", "随便打。这里是「街头」这一套的声音。", [("老唱片和弦", "铺一下气氛。", ""), ("808 长低音", "很低，要用耳机听。", ""), ("搓碟", "唰。", ""), ("拍手", "可以代替军鼓。", ""), ("街头底鼓", "「动」。", ""), ("街头军鼓", "「打」。", ""), ("沙闭镲", "「次」，打得最密的一个。", ""), ("沙开镲", "「呲」，会被闭镲切断。", "")]),
    "tracks": ("五轨", "点一个键，看它管什么。", [("轨道 1", "空的就录，在放就往上叠，停着就放。按住半秒再松手：停下。", "按住再转：音量。按住再按旋钮：清空"), *[(f"轨道 {i}", "和轨道 1 一样。", "") for i in range(2, 6)], ("撤销", "撤掉刚录的一遍。再按一次又回来。", "按住再按旋钮：五轨全清空"), ("节奏", "节拍器或鼓点，开和关。", "按住再转：速度，有轨道时锁住"), ("全停 / 全播", "有声音就全停，安静时全播。", "按住再转：总音量。按住再按旋钮：开关麦克风")]),
}
WAYS["teach"] = (*WAYS["teach"][:2], WAYS["pads"][2])
EFFECTS = [("FILTER 滤波", "左转像隔着墙，右转只剩高音", "高潮前慢慢闷下去，再一下放开"), ("ECHO 回声", "跟着拍子重复", "一段的最后一下"), ("SPACE 空间", "从小房间到大仓库", "旋律和拍手"), ("STUTTER 切片", "抓住刚响的一下连着重复", "进高潮前"), ("TAPE 磁带", "左转慢下来直到停，右转变快", "收尾，或者搞怪"), ("CRUSH 压碎", "老机器的颗粒感", "鼓，想要脏一点"), ("DRIVE 过载", "厚，像推爆音箱", "低音不够劲"), ("PHASE 相位", "声音在里面打转", "和弦、旋律"), ("PUMP 抽吸", "每一拍压下去再弹起来", "舞曲的和弦"), ("SWAY 左右甩", "在两只耳朵之间来回跑", "戴耳机的时候")]
# picture name: chapter, the caption it is taken after, seconds later, part of the window (x, y, w, h)
SHOTS = {"pick": ("c01", "双击旋钮", 1.6, None), "easy": ("c02", "换风格", 5, None), "teach": ("c03", "跟着打", 5, None), "deck": ("c04", "键 2：跳到高潮", 2.5, None), "mix": ("c05", "八小节，自己滑过去", 6, None),
         "sound": ("c06", "SOUND 页：换音色", 5, None), "tracks": ("c07", "按旋钮：接上", 4, 2), "mouth": ("c08", "自动接上，开始循环", 2.2, None), "together": ("c09", "按旋钮：接上", 3.4, None)}


def node(code): return json.loads(subprocess.run(["node", "-e", code], cwd=UI, capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL).stdout)


def shot(name, words):
    chapter, caption, later, nth = SHOTS[name]; folder = next((WORK / "film").glob(chapter + "*")); d = json.loads((folder / "events.json").read_text(encoding="utf-8")); at = [e[0] for e in d["events"] if e[1:] == ["show", caption]][(nth or 1) - 1] + later
    i = max(k for k, t in enumerate(d["shots"]) if t <= at); im = QImage(str(folder / f"{i:05d}.jpg")).scaledToWidth(1120, Qt.SmoothTransformation); raw = QByteArray(); b = QBuffer(raw); b.open(QIODevice.WriteOnly); im.save(b, "WEBP", 84)
    return f'<figure><img src="data:image/webp;base64,{base64.b64encode(raw.data()).decode()}" width="{im.width()}" height="{im.height()}" loading="lazy" alt="{words}"><figcaption>{words}</figcaption></figure>'


def keys(way): return '<div class="map">' + "".join(f"<div><b>{i + 1}</b><strong>{a}</strong><p>{b}</p>{f'<p>{c}</p>' if c else ''}</div>" for i, (a, b, c) in enumerate(WAYS[way][2])) + "</div>"


def lessons():
    out = []
    for n, l in enumerate(node("const G=require('./grooves.js');console.log(JSON.stringify(G.LESSONS.map(l=>({...l,steps:G.lessonSteps(l)}))))")):
        cells = "".join(f'<i class="{"rest" if k < 0 else ""}">{"·" if k < 0 else k + 1}</i>' for k in l["steps"]); out.append(f'<div class="lesson"><b>{n + 1}</b><div>{l["name"]}<small>{l["about"]}</small></div><div class="score">{cells}</div><button class="hear" data-n="{n}" aria-label="听第 {n + 1} 课">听</button></div>')
    return "".join(out)


def fonts(page):
    """The page's headings and figures in the app's own lettering (both SIL OFL)."""
    out, used = [], "".join(sorted(set(re.sub(r"<script>.*?</script>|<style>.*?</style>", "", page, flags=re.S)))) + "0123456789"
    for family, name, chars in (("Tutorial Head", "ZCOOLQingKeHuangYou-Regular.ttf", used), ("Tutorial Num", "Anton-Regular.ttf", "0123456789")):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "t").write_text(chars, encoding="utf-8"); subprocess.run(["python3", "-m", "fontTools.subset", UI / "fonts" / name, f"--text-file={d}/t", "--flavor=woff2" if has_brotli() else "--flavor=woff", f"--output-file={d}/f", "--name-IDs=*"], check=True); data = base64.b64encode((Path(d) / "f").read_bytes()).decode()
        out.append(f'@font-face{{font-family:"{family}";src:url(data:font/{"woff2" if has_brotli() else "woff"};base64,{data});font-display:swap}}')
    return "\n".join(out)


def has_brotli(): return subprocess.run(["python3", "-c", "import brotli"], capture_output=True).returncode == 0


page = (HERE / "page.html").read_text(encoding="utf-8")
kits = node("console.log(JSON.stringify(require('./sounds.js').KITS.map(k=>[k.name,k.cn,k.bpm,k.about])))")
page = page.replace("{{styles}}", "".join(f"<tr><td><b>{a}</b> {b}</td><td>{c}</td><td>{d}</td></tr>" for a, b, c, d in kits)).replace("{{effects}}", "".join(f"<tr><td><b>{a}</b></td><td>{b}</td><td>{c}</td></tr>" for a, b, c in EFFECTS)).replace("{{lessons}}", lessons())
page = re.sub(r"\{\{keys:(\w+)\}\}", lambda m: keys(m[1]), page); lettering = fonts(re.sub(r"\{\{[^}]*\}\}", "", page))
page = re.sub(r"\{\{shot:(\w+)\|([^}]*)\}\}", lambda m: shot(m[1], m[2]), page)
code = "\n".join((UI / n).read_text(encoding="utf-8") for n in ("sounds.js", "grooves.js")); assert "</script" not in code
page = page.replace("{{waydata}}", json.dumps({k: dict(name=v[0], say=v[1], keys=v[2]) for k, v in WAYS.items()}, ensure_ascii=False)).replace("{{fonts}}", lettering).replace("{{code}}", code); assert "{{" not in re.sub(r"<script>.*?</script>", "", page, flags=re.S)
out = HERE.parent / "06-使用教程.html"; out.write_text(page, encoding="utf-8"); print(out.name, f"{out.stat().st_size / 1e6:.2f} MB")
