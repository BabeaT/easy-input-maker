import threading
import uuid
import tkinter as tk
from tkinter import ttk, messagebox
import keyboard_link as board
import audio_engine as audio
import voice_core as core


def apply_flow(text, rules, steps):
    copy = False
    for step in steps.splitlines():
        step = step.strip()
        if not step: continue
        if copy: raise ValueError("复制必须放在最后")
        if step == "词库纠错": text = core.correct(text,rules)
        elif step == "去首尾空白": text = text.strip()
        elif step == "合并换行": text = " ".join(text.splitlines())
        elif step == "复制": copy=True
        elif step.startswith("前缀="): text = step[3:]+text
        elif step.startswith("后缀="): text += step[3:]
        else: raise ValueError("无法识别的步骤")
    return text,copy


class Tools:
    def add_tools(self,tabs,voice):
        self.tabs=tabs
        self.ids=self.cfg["ids"] or [str(uuid.uuid4()) for _ in range(8)]
        self.recording=False
        self.reader=None
        self.hid_stop=threading.Event()
        self.level=ttk.Progressbar(voice,maximum=100)
        self.level.pack(fill="x",pady=5)
        audio_page=ttk.Frame(tabs,padding=24)
        tabs.add(audio_page,text="  音频增强与会议  ")
        self.ns=tk.StringVar(value=audio.LEVELS[self.cfg["ns"]])
        self.agc=tk.BooleanVar(value=self.cfg["agc"])
        self.echo=tk.BooleanVar(value=self.cfg["echo"])
        self.delay=tk.DoubleVar(value=self.cfg["delay"])
        self.cable=tk.StringVar(value=self.cfg["cable"])
        ttk.Label(audio_page,text="声音处理    /    仅在下次听写或会议开始时生效",font=("Microsoft YaHei UI",13)).pack(anchor="w",pady=8)
        ttk.Label(audio_page,text="背景降噪").pack(anchor="w")
        ttk.Combobox(audio_page,values=audio.LEVELS,state="readonly",textvariable=self.ns).pack(anchor="w",pady=5)
        ttk.Checkbutton(audio_page,text="自动增益",variable=self.agc).pack(anchor="w",pady=6)
        ttk.Checkbutton(audio_page,text="回声消除 · 开启时在内存中使用默认扬声器回放作为参考，不保存、不转写参考音频",variable=self.echo).pack(anchor="w")
        ttk.Label(audio_page,text="回声参考延迟（毫秒，0–500）").pack(anchor="w",pady=5)
        ttk.Spinbox(audio_page,from_=0,to=500,increment=10,state="readonly",textvariable=self.delay).pack(anchor="w")
        ttk.Separator(audio_page).pack(fill="x",pady=18)
        ttk.Label(audio_page,text="会议模式    /    只向 VB-CABLE 发送处理后的人声，不做转写",font=("Microsoft YaHei UI",13)).pack(anchor="w")
        ttk.Label(audio_page,text="腾讯会议的麦克风选 CABLE Output，扬声器保持原设置。无线收音需要 BabeaT Studio 蓝牙固件。").pack(anchor="w",pady=6)
        self.meeting_source=ttk.Combobox(audio_page,textvariable=self.source,state="readonly",width=54)
        self.meeting_source.pack(anchor="w",pady=4)
        self.cables=ttk.Combobox(audio_page,textvariable=self.cable,state="readonly",width=54)
        self.cables.pack(anchor="w")
        self.meeting_level=ttk.Progressbar(audio_page,maximum=100)
        self.meeting_level.pack(fill="x",pady=6)
        strip=ttk.Frame(audio_page)
        strip.pack(anchor="w",pady=10)
        for label,cmd in [("查找设备",self.refresh),("开启会议转发",self.meeting),("停止",self.stop.set)]:
            ttk.Button(strip,text=label,command=cmd).pack(side="left",padx=3)
        flow=ttk.Frame(tabs,padding=20)
        tabs.add(flow,text="  工作流  ")
        ttk.Label(flow,text="以语音页原文为输入，每行一步。只在本机执行，结果显示在下方结果框。").pack(anchor="w")
        ttk.Label(flow,text="可用步骤   词库纠错 / 去首尾空白 / 合并换行 / 前缀=内容 / 后缀=内容 / 复制").pack(anchor="w",pady=10)
        self.flow=tk.Text(flow,height=12)
        self.flow.insert("1.0", self.cfg["workflow"])
        self.flow.pack(fill="x")
        ttk.Button(flow,text="运行工作流",command=self.workflow).pack(anchor="w",pady=10)

    def key_controls(self,keys):
        strip=ttk.Frame(keys)
        strip.pack(anchor="w",pady=8)
        for label,fn in [("监听实体键",self.listen),("停止监听",self.hid_stop.set),("写入八键方案…",self.sync)]:
            ttk.Button(strip,text=label,command=fn).pack(side="left",padx=4)
        ttk.Label(keys,text="监听只接收 BabeaT Studio 已绑定的动作。写入会替换原键盘配置，含旋钮和网络参数。").pack(anchor="w")

    def options(self):
        return dict(ns=audio.LEVELS.index(self.ns.get()),agc=self.agc.get(),
                    echo=self.echo.get(),delay=int(self.delay.get()),cable=self.cable.get())

    def scan(self):
        devices=audio.wasapi_devices()
        items=[d["name"] for i,d in devices if d["max_input_channels"] and "cable output" not in d["name"].lower()]
        cables=[d["name"] for i,d in devices if d["max_output_channels"] and d["name"].lower().startswith("cable input (vb-audio")]
        self.cables["values"]=cables
        if self.cable.get() not in cables: self.cable.set("")
        if len(cables)==1: self.cable.set(cables[0])
        items.append(audio.wireless.SOURCE)
        self.meeting_source["values"]=items
        preferred=[v for v in items if "EasyInput AI Microphone" in v]
        if not self.source.get() and len(preferred)==1: self.source.set(preferred[0])
        return items

    def meter(self,peak):
        self.events.put(("meter",min(100,peak*100)))

    def meeting(self):
        if self.busy: return
        name,opts=self.source.get(),self.options()
        if not name or not opts["cable"] or "cable output" in name.lower():
            self.state.set("请选择麦克风与 VB-CABLE。USB 直连可在腾讯会议直接选 EasyInput AI Microphone")
            return
        self.stop.clear()
        def pump():
            def ready():
                self.events.put(("state","正在向虚拟声卡转发 · 腾讯会议麦克风选 CABLE Output"))
            for _ in audio.capture(name,self.stop,opts,self.meter,meeting=True,on_air=ready): pass
            self.events.put(("state","已停止会议转发"))
        self.launch(pump,"正在连接麦克风与虚拟声卡…")

    def workflow(self):
        if self.busy: return
        text=self.raw.get("1.0","end-1c")
        if not text.strip():
            self.state.set("请先录入原文")
            return
        try:
            out,copy=apply_flow(text,self.rules.get("1.0","end-1c"),self.flow.get("1.0","end-1c"))
        except ValueError as exc:
            self.state.set(str(exc))
            return
        self.result.delete("1.0","end")
        self.result.insert("1.0",out)
        if copy: self.copy(self.result)
        self.tabs.select(0)
        self.state.set("工作流完成，已复制" if copy else "工作流完成")

    def listen(self):
        if self.busy or (self.reader and self.reader.is_alive()): return
        self.hid_stop.clear()
        def watch():
            try: board.run(self.ids,self.hid_stop,self.events)
            except Exception:
                self.events.put(("state","键盘断开或被占用，请重新监听"))
            else: self.events.put(("state","已停止监听"))
        self.reader=threading.Thread(target=watch,daemon=True)
        self.reader.start()

    def sync(self):
        if self.busy or (self.reader and self.reader.is_alive()):
            self.state.set("请先停止监听和录音")
            return
        if not messagebox.askyesno("替换键盘配置", "将替换整套键位、旋钮和网络设置，未绑定的按键将禁用。请先备份。确认写入 USB 键盘？",default="no"):
            return
        if not self.save(): return
        data=board.payload(self.cfg["keys"],self.ids)
        def write():
            try: board.run(self.ids,self.hid_stop,self.events,sync=data)
            except Exception: self.events.put(("state","写入未确认 · 请检查 USB 连接及键盘状态"))
        self.launch(write,"等待键盘保存回执…")
