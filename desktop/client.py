import queue
import os
import dictation
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import audio_engine as audio
import keyboard_link as board
from controls import Tools
import win32cred
import voice_core as core
from recognizer import ModelError, Recognizer, RATE, read_pcm


class Client(Tools):
    def __init__(self, root):
        self.root = root
        root.title("BabeaT Studio   ·   本地听写与会议   ·   1.1")
        root.geometry("940x700")
        root.configure(bg="white")
        self.cfg = core.settings()
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.engine = None
        self.busy = False
        self.state = tk.StringVar(value="本地模式  ·  未开启麦克风")
        self.mode = tk.StringVar(value="听写")
        source = self.cfg["device"]
        if source == audio.wireless.LEGACY_SOURCE:
            source = audio.wireless.SOURCE
        self.source = tk.StringVar(value=source)
        tk.Label(root, text="BabeaT Studio", font=("Segoe UI", 21, "bold"),
                 fg="#BD4E30", bg="white").pack(anchor="w", padx=26, pady=14)
        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True, padx=24)
        voice, keys, dictionary, api = [ttk.Frame(tabs, padding=18) for _ in range(4)]
        for page, name in zip((voice, keys, dictionary, api), ("  语音  ", "  八键预设  ", "  词库  ", "  Prompt 与模型  ")):
            tabs.add(page, text=name)
        self.devices = ttk.Combobox(voice, textvariable=self.source, state="readonly", width=52)
        self.devices.pack(anchor="w")
        self.add_tools(tabs,voice)
        self.shortcut_stop=threading.Event()
        self.hotkey=tk.BooleanVar(value=False)
        self.insert=tk.BooleanVar(value=False)
        line=ttk.Frame(voice)
        line.pack(fill="x")
        ttk.Checkbutton(line,text="启用 Ctrl + Shift + F9 开始 / 停止听写",variable=self.hotkey,
                        command=self.switch_hotkey).pack(side="left")
        ttk.Checkbutton(line,text="快捷键听写后输入到原窗口（不发送）",variable=self.insert).pack(side="left",padx=12)
        ttk.Button(voice, text="查找麦克风", command=self.refresh).pack(anchor="w", pady=5)
        self.raw = tk.Text(voice, height=6, wrap="word", font=("Microsoft YaHei UI", 11))
        self.raw.pack(fill="both", expand=True)
        row = ttk.Frame(voice)
        row.pack(fill="x", pady=9)
        for text, command in [("开始听写", self.start), ("停止", self.stop.set),
                              ("导入 WAV", self.file), ("复制原文", lambda:self.copy(self.raw))]:
            ttk.Button(row, text=text, command=command).pack(side="left", padx=3)
        ttk.Combobox(row, textvariable=self.mode, values=(*core.PRESETS,"自定义"),
                     state="readonly", width=16).pack(side="left")
        self.mode.set("润色")
        ttk.Button(row, text="发送原文给 AI", command=self.send).pack(side="left", padx=5)
        self.result = tk.Text(voice, height=5, wrap="word", font=("Microsoft YaHei UI", 11))
        self.result.pack(fill="both", expand=True)
        ttk.Button(voice, text="复制 AI 结果", command=lambda:self.copy(self.result)).pack(anchor="e", pady=5)
        ttk.Label(keys, text="点击键号试用本地动作 · 原生编辑键需写入后生效").pack(anchor="w")
        self.bindings = []
        for i, action in enumerate(self.cfg["keys"]):
            row = ttk.Frame(keys)
            row.pack(anchor="w", pady=5)
            ttk.Button(row, text=f"KEY {i+1}", command=lambda i=i:self.simulate(i,tabs)).pack(side="left")
            var = tk.StringVar(value=action)
            self.bindings.append(var)
            ttk.Combobox(row, textvariable=var, state="readonly",
                         values=board.ACTIONS).pack(side="left", padx=14)
        self.key_controls(keys)
        ttk.Label(dictionary, text="每行一条，例如  扣得克斯 => Codex").pack(anchor="w")
        self.rules = tk.Text(dictionary, height=14)
        self.rules.insert("1.0", self.cfg["rules"])
        self.rules.pack(fill="both", expand=True, pady=10)
        self.fields = {}
        for k, title in [("url","HTTPS 地址，含 /chat/completions"),("model","模型名"),("secret","新密钥，留空沿用该主机已保存的密钥")]:
            ttk.Label(api,text=title).pack(anchor="w")
            entry = ttk.Entry(api, show="●" if k=="secret" else "")
            entry.insert(0, self.cfg.get(k,""))
            entry.pack(fill="x", pady=5)
            self.fields[k] = entry
        templates=ttk.Frame(api)
        templates.pack(fill="x",pady=6)
        ttk.Label(templates,text="自定义 Prompt · {{voice}} 代表原文").pack(side="left")
        template=ttk.Combobox(templates,values=tuple(core.PRESETS),state="readonly")
        template.current(0)
        template.pack(side="left",padx=10)
        def fill_prompt():
            if messagebox.askyesno("套用模板","替换编辑框中的提示词？保存到本机后生效。",default="no"):
                self.prompt.delete("1.0","end")
                self.prompt.insert("1.0",core.PRESETS[template.get()])
                self.mode.set("自定义")
        ttk.Button(templates,text="套用模板",command=fill_prompt).pack(side="left")
        self.prompt = tk.Text(api,height=6)
        self.prompt.insert("1.0",self.cfg["prompt"])
        self.prompt.pack(fill="x")
        ttk.Button(root,text="保存本地设置",command=self.save).pack(side="right",padx=24,pady=15)
        ttk.Label(root,textvariable=self.state).pack(side="left",padx=26)
        self.indicator=tk.StringVar(value="麦克风关闭")
        tk.Label(root,textvariable=self.indicator,bg="white",fg="#b44025").pack(side="right")
        root.after(70,self.poll)
        root.protocol("WM_DELETE_WINDOW",self.close)
        root.after_idle(self.refresh)

    def switch_hotkey(self):
        self.shortcut_stop.set()
        if self.hotkey.get():
            self.shortcut_stop=threading.Event()
            threading.Thread(target=dictation.listen,args=(self.shortcut_stop,self.events),daemon=True).start()

    def close(self):
        self.shortcut_stop.set()
        self.hid_stop.set()
        self.stop.set()
        self.root.destroy()

    def refresh(self):
        items = self.scan()
        self.devices["values"] = items
        self.state.set("请选择输入来源 · 蓝牙键盘在启动收音时连接")

    def save(self):
        cfg = dict(keys=[v.get() for v in self.bindings], device=self.source.get(),
                   rules=self.rules.get("1.0","end-1c"), prompt=self.prompt.get("1.0","end-1c"),
                   url=self.fields["url"].get().strip(), model=self.fields["model"].get().strip())
        secret = self.fields["secret"].get().strip()
        try:
            cfg.update(self.options(),ids=self.ids,workflow=self.flow.get("1.0","end-1c"))
            board.payload(cfg["keys"],self.ids)
            core.correct("",cfg["rules"])
            if cfg["url"] or secret:
                target = core.endpoint(cfg["url"])
            if secret:
                win32cred.CredWrite(dict(Type=1,TargetName=target,UserName="BabeaVoice",
                    CredentialBlob=secret.encode("utf-16-le"),Persist=2),0)
                self.fields["secret"].delete(0,"end")
            core.save(cfg)
            self.cfg = cfg
            self.state.set("设置已保存到本机")
            return True
        except Exception:
            self.state.set("保存失败，请检查词库、接口地址和凭据")

    def simulate(self,i,tabs):
        action = self.bindings[i].get()
        if action in board.NATIVE: return
        if action == "复制原文": return self.copy(self.raw)
        if action == "复制结果": return self.copy(self.result)
        if action == "工作流": return self.workflow()
        tabs.select(0)
        if action == "结束": return self.stop.set()
        if action == "听写": return self.stop.set() if self.recording else self.start()
        self.mode.set(action)
        self.state.set("已选择处理方式，确认原文后再发送")

    def copy(self, box):
        text = box.get("1.0","end-1c")
        if text:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)

    def file(self):
        if self.busy: return
        path = filedialog.askopenfilename(filetypes=[("16 kHz 单声道 PCM16","*.wav")])
        if path: self.start(path)

    def start(self,path=None,original=None):
        if self.busy: return
        if not path and not self.source.get():
            self.refresh()
        name = self.source.get()
        if not path and not name:
            self.state.set("请先查找并选择麦克风")
            return
        options=self.options()
        self.recording=not path
        self.stop.clear()
        rules = self.cfg["rules"]
        def work():
            if self.engine is None:
                try:
                    self.engine = Recognizer()
                except ModelError as exc:
                    raise audio.wireless.AudioError(str(exc)) from None
            notice = self.engine.notice
            if path:
                try:
                    data = read_pcm(path)
                except Exception as exc:
                    raise audio.wireless.AudioError("无法读取文件，请选择 16 kHz 单声道 PCM16 WAV") from exc
                chunks = (data[i:i+1600] for i in range(0,len(data),1600) if not self.stop.is_set())
            else:
                if self.stop.is_set(): return
                first = True
                def level(value):
                    nonlocal first
                    if first:
                        self.events.put(("state","正在听写 · " + (notice or "点击停止后生成最终文字")))
                        first = False
                    self.meter(value)
                chunks = audio.buffered_capture(name,self.stop,options,level)
            self.events.put(("state","正在转写文件" if path else "正在连接麦克风…"))
            try:
                text = core.transcribe(self.engine,chunks,lambda s:self.events.put(("raw",s)) if s else None)
            except audio.wireless.AudioError:
                raise
            except Exception as exc:
                self.engine = None
                raise audio.wireless.AudioError("本地转写异常，已保留预览，下次听写将重新加载模型") from exc
            finally:
                chunks.close()
            if text:
                try:
                    result=core.correct(text,rules)
                except ValueError:
                    self.events.put(("raw",text))
                    raise audio.wireless.AudioError("已识别原文，词库格式错误，请使用 原词 => 新词") from None
                self.events.put(("raw",result))
            status = "本地转写完成" if text else "没有检测到文字"
            self.events.put(("state",status + (" · " + notice if notice else "")))
            if text and original: self.events.put(("insert",(result,original)))
        self.launch(work,"正在准备本地模型…")

    def send(self):
        text, cfg, mode = self.raw.get("1.0","end-1c"), self.cfg.copy(), self.mode.get()
        if self.busy or not text.strip(): return
        try: target = core.endpoint(cfg["url"])
        except ValueError:
            self.state.set("请先配置并保存模型接口")
            return
        if messagebox.askyesno("发送文字",f"将上方原文与提示词发送到 {target.split('/',1)[1]}？",default="no"):
            def work():
                self.events.put(("result",core.polish(text,cfg,mode)))
                self.events.put(("state","AI 处理完成"))
            self.launch(work,"正在处理文字…")

    def launch(self,work,status):
        self.busy = True
        self.state.set(status)
        def run():
            try: work()
            except audio.wireless.AudioError as exc: self.events.put(("state",str(exc)))
            except Exception: self.events.put(("state","处理失败，已保留可用文字，请检查设备、文件或模型设置"))
            finally: self.events.put(("done",None))
        threading.Thread(target=run,daemon=True).start()

    def poll(self):
        while not self.events.empty():
            kind,value = self.events.get()
            if kind=="done":
                self.busy=False
                self.recording=False
                self.level["value"]=0
                self.meeting_level["value"]=0
                self.indicator.set("麦克风关闭")
            elif kind=="meter":
                self.level["value"]=value
                self.meeting_level["value"]=value
                self.indicator.set("● 麦克风工作中")
            elif kind=="key":
                if not self.hid_stop.is_set(): self.simulate(value,self.tabs)
            elif kind=="hotkey_error":
                self.hotkey.set(False)
                self.state.set("快捷键被占用，未启用")
            elif kind=="toggle":
                if self.hotkey.get():
                    if self.recording: self.stop.set()
                    elif not self.busy:
                        self.start(original=value if self.insert.get() and value and value[1]!=os.getpid() else None)
            elif kind=="insert":
                if self.insert.get() and self.hotkey.get():
                    self.state.set("已尝试输入原窗口" if dictation.deliver(*value) else "焦点变化或输入受限，请复制原文")
            elif kind=="state": self.state.set(value)
            else:
                box = self.raw if kind=="raw" else self.result
                box.delete("1.0","end")
                box.insert("1.0",value)
        self.root.after(70,self.poll)


if __name__ == "__main__":
    root = tk.Tk()
    Client(root)
    root.mainloop()
