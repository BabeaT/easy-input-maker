import threading
import uuid
import tkinter as tk
from pathlib import Path
from tkinter import ttk, messagebox, filedialog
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
        self.key_status = tk.StringVar(value="连接 USB 键盘后，读取并备份原配置")
        self.key_selection = tk.StringVar()
        self.selected_key = 0
        self.device_choice = tk.StringVar()
        self.usb_paths = {}
        self.selected_usb_path = None
        self.original_config = None
        self.original_platform = None
        self.original_factory = False
        self.draft_keys = {}
        self.key_status_pending = False
        self.key_flash = None
        self.live_actions = list(self.cfg["keys"]) if self.cfg["ids"] else ["未绑定"]*8
        self.bindings = [tk.StringVar(value=action) for action in self.cfg["keys"]]
        self.original_labels = ["未读取"]*8
        self.key_values = [""]*8
        self.draft_params = {}
        header = ttk.Frame(keys)
        header.pack(fill="x",pady=(0,12))
        ttk.Label(header,text="键盘",font=("Microsoft YaHei UI",16,"bold")).pack(side="left")
        self.usb_selector = ttk.Combobox(header,state="readonly",textvariable=self.device_choice,width=25)
        self.usb_selector.pack(side="left",padx=12)
        self.usb_selector.bind("<<ComboboxSelected>>",lambda _:self.change_usb_keyboard())
        ttk.Button(header,text="刷新 USB",command=self.refresh_keyboards).pack(side="left")
        body = ttk.Frame(keys)
        body.pack(fill="both",expand=True)
        keypad = ttk.Frame(body,padding=(18,12))
        keypad.pack(side="left",fill="both",expand=True)
        ttk.Label(keypad,text="EasyInput V2.0  ·  实体布局").grid(row=0,column=0,columnspan=5,sticky="w",pady=(0,16))
        self.key_cells = []
        for index in range(8):
            button = tk.Button(keypad,width=10,height=3,relief="flat",wraplength=88,
                               command=lambda i=index:self.choose_key(i))
            button.grid(row=1+index//4,column=index%4,padx=4,pady=5,sticky="nsew")
            keypad.columnconfigure(index%4,weight=1)
            self.key_cells.append(button)
        ttk.Label(keypad,text="◉\n旋钮",anchor="center",justify="center").grid(row=1,column=4,rowspan=2,padx=13)
        edit = ttk.Frame(body,padding=(14,10))
        edit.pack(side="right",fill="y")
        ttk.Label(edit,textvariable=self.key_selection,font=("Microsoft YaHei UI",13,"bold")).pack(anchor="w")
        self.key_action = ttk.Combobox(edit,state="readonly",values=board.EDIT_ACTIONS,width=18)
        self.key_action.pack(fill="x",pady=(12,6))
        self.key_param = ttk.Entry(edit,width=20)
        self.key_param.pack(fill="x")
        ttk.Label(edit,text="快捷键或固定文字在此填写").pack(anchor="w",pady=(4,12))
        ttk.Button(edit,text="保存这颗键到草稿",command=self.edit_key).pack(fill="x")
        ttk.Button(edit,text="取消这颗键的修改",command=self.discard_key).pack(fill="x",pady=4)
        ttk.Button(edit,text="试运行客户端动作",command=self.preview_key).pack(fill="x",pady=4)
        strip = ttk.Frame(keys)
        strip.pack(fill="x",pady=(10,6))
        for label,fn in [("读取键盘配置",self.read_keyboard),
                         ("恢复八键备份",self.restore_keyboard),
                         ("监听实体键",self.listen),("停止监听",self.hid_stop.set)]:
            ttk.Button(strip,text=label,command=fn).pack(side="left",padx=(0,5))
        self.sync_button = ttk.Button(strip,text="备份并同步改动",command=self.sync)
        self.sync_button.pack(side="right")
        ttk.Label(keys,textvariable=self.key_status,wraplength=830).pack(anchor="w")
        self.choose_key(0)
        self.root.after_idle(self.refresh_keyboards)

    def refresh_keyboards(self):
        if self.key_status_pending or (self.reader and self.reader.is_alive()):
            return
        previous = self.usb_paths.get(self.device_choice.get())
        devices = board.usb_keyboards()
        self.usb_paths = {f"EasyInput AI · USB {i}":device["path"] for i,device in enumerate(devices,1)}
        self.usb_selector["values"] = tuple(self.usb_paths)
        selected = next((label for label,path in self.usb_paths.items() if path==previous),"")
        if not selected and len(devices)==1:
            selected = next(iter(self.usb_paths))
        self.device_choice.set(selected)
        self.change_usb_keyboard()

    def change_usb_keyboard(self):
        path = self.usb_paths.get(self.device_choice.get())
        if self.key_status_pending or (self.reader and self.reader.is_alive()):
            self.device_choice.set(next((label for label,value in self.usb_paths.items()
                                         if value==self.selected_usb_path),""))
            return
        if path==self.selected_usb_path:
            return
        self.selected_usb_path = path
        self.reset_key_baseline()

    def reset_key_baseline(self):
        self.original_config = None
        self.original_platform = None
        self.original_labels = ["未读取"]*8
        self.key_values = [""]*8
        self.key_flash = None
        self.draft_keys.clear()
        self.draft_params.clear()
        self.key_status.set("已选择 USB 键盘，可以读取状态" if self.device_choice.get()
                            else "请选择 USB 键盘")
        self.choose_key(self.selected_key)

    def render_keys(self):
        for index,button in enumerate(self.key_cells):
            label = self.draft_keys.get(index,(self.original_labels[index],None))[0]
            mark = " •" if index in self.draft_keys else ""
            bg = "#ebf4f3" if index!=self.selected_key else "#bde3dd"
            if self.key_flash==index:
                bg = "#f4d488"
            button.configure(text=f"KEY{index+1}{mark}\n{label}",bg=bg,activebackground="#d3eae6")
        self.sync_button.configure(state="normal" if self.original_config and self.draft_keys
                                  and not self.key_status_pending else "disabled")

    def choose_key(self,index):
        self.selected_key = index
        self.key_selection.set(f"KEY{index+1}  按键设置")
        previous = self.original_labels[index]
        initial = previous if previous in board.EDIT_ACTIONS else ""
        self.key_action.set(self.draft_keys.get(index,(initial,None))[0])
        self.key_param.delete(0,"end")
        self.key_param.insert(0,self.draft_params.get(index,self.key_values[index]))
        self.render_keys()

    def edit_key(self):
        if self.key_status_pending:return
        index = self.selected_key
        action, param = self.key_action.get(),self.key_param.get()
        try:
            value = board.action_value(action,param,self.ids[index])
        except ValueError as exc:
            self.key_status.set(str(exc))
            return
        original = board.configuration(self.original_config)[1][board.KEY_NAMES[index]]["press"] if self.original_config else None
        if original==value and (action in board.NATIVE or action in ("快捷键","固定文字")
                                or action==self.live_actions[index]):
            self.draft_keys.pop(index,None)
            self.draft_params.pop(index,None)
        else:
            self.draft_keys[index] = action,value
            self.draft_params[index] = param if action in ("快捷键","固定文字") else ""
        self.key_status.set(f"草稿有 {len(self.draft_keys)} 颗键待同步")
        self.render_keys()

    def discard_key(self):
        if self.key_status_pending:return
        self.draft_keys.pop(self.selected_key,None)
        self.draft_params.pop(self.selected_key,None)
        self.choose_key(self.selected_key)
        self.key_status.set(f"草稿有 {len(self.draft_keys)} 颗键待同步")

    def preview_key(self):
        action = self.key_action.get()
        if action not in board.EDIT_ACTIONS or action in board.NATIVE or action in ("固定文字","快捷键"):
            self.key_status.set("此动作请在同步后用实体键测试")
            return
        self.simulate(self.selected_key,self.tabs,action)

    def key_task(self,session,work):
        path = self.selected_usb_path
        if not path or not any(d["path"]==path for d in board.usb_keyboards()):
            self.key_status.set("请选择 USB 键盘")
            return
        if self.key_status_pending or (self.reader and self.reader.is_alive()):
            self.key_status.set("请先结束当前键盘操作")
            return
        self.key_status_pending = True
        self.usb_selector.configure(state="disabled")
        self.render_keys()
        self.key_status.set(session)
        def worker():
            try: self.events.put(("key_task",work(path)))
            except Exception as exc:
                message = str(exc) if type(exc) in (ValueError,TimeoutError) else "USB 操作未确认，请重新读取设备状态"
                self.events.put(("key_task",("error",message)))
        threading.Thread(target=worker,daemon=True).start()

    def read_keyboard(self):
        def work(path):
            data,platform,factory = board.export_config(path)
            board.backup(data,core.DATA/"Backups"/"Keymap")
            return "baseline",(data,platform,factory)
        self.key_task("正在读取并备份 USB 配置",work)

    def restore_keyboard(self):
        if self.key_status_pending or not self.original_config:
            self.key_status.set("请先读取当前键盘配置")
            return
        folder = core.DATA/"Backups"/"Keymap"
        file = filedialog.askopenfilename(initialdir=folder,filetypes=[("Maker 配置 JSON","*.json")])
        if not file:return
        if not messagebox.askyesno("恢复八键",
                "从备份恢复八键动作，保留当前旋钮和网络设置？",default="no"):
            return
        platform = self.original_platform
        baseline = self.original_config,platform,self.original_factory
        def work(path):
            with Path(file).open("rb") as source:
                data = source.read(2049)
            restored = board.restore_keys(path,baseline,data,folder)
            return "restored",(restored,platform,False)
        self.key_task("正在备份当前配置并恢复八键",work)

    def handle_key_task(self,kind,value):
        self.key_status_pending = False
        self.usb_selector.configure(state="readonly")
        if kind=="error":
            self.original_config = None
            self.key_status.set(value)
        else:
            data,platform,factory = value
            self.original_config,self.original_platform,self.original_factory = data,platform,factory
            if kind=="saved":
                for index,(action,_) in self.draft_keys.items():
                    self.bindings[index].set(action)
                    self.live_actions[index] = action
                self.draft_keys.clear()
                self.draft_params.clear()
            elif kind=="restored":
                self.draft_keys.clear()
                self.draft_params.clear()
            _,keys = board.configuration(data)
            reverse = {wire:label for label,wire in board.NATIVE.items()}
            reverse.update(voice_ptt_hold="原语音输入",edit_ptt_hold="原语音编辑")
            for index,name in enumerate(board.KEY_NAMES):
                action = keys[name]["press"]
                if isinstance(action,dict):
                    label = "固定文字" if "text" in action else "快捷键"
                elif action=="host_action:"+self.ids[index]:
                    label = self.live_actions[index]
                else:
                    label = reverse.get(action,"原有动作") if isinstance(action,str) else "原有动作"
                self.original_labels[index] = label
                if index not in self.draft_keys:
                    self.key_values[index] = action.get("text",action.get("hotkey","")) if isinstance(action,dict) else ""
            persisted = self.save() if kind=="saved" else True
            note = {"saved":"已同步 · 键盘已确认","restored":"八键已恢复 · 键盘已确认"}.get(
                kind,"原配置已读取并备份")
            if not persisted:
                note += "，客户端动作保存失败"
            self.key_status.set(note)
        self.choose_key(self.selected_key)
        if kind=="saved" and persisted:
            self.listen()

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
        if self.busy or self.key_status_pending or (self.reader and self.reader.is_alive()): return
        path = self.selected_usb_path
        if not path:
            self.key_status.set("请选择 USB 键盘")
            return
        self.hid_stop.clear()
        self.key_status.set("正在启动 USB 实体键监听")
        def watch():
            try: board.run(self.ids,self.hid_stop,self.events,path)
            except Exception:
                self.events.put(("key_status","键盘断开或被占用，请重新监听"))
            else: self.events.put(("key_status","已停止实体键监听"))
        self.reader=threading.Thread(target=watch,daemon=True)
        self.reader.start()

    def sync(self):
        if self.busy or self.key_status_pending or (self.reader and self.reader.is_alive()):
            self.key_status.set("请先停止监听和录音")
            return
        if not self.original_config or not self.draft_keys:
            self.key_status.set("需要已核对的原配置和待同步按键")
            return
        changed = "、".join(board.KEY_NAMES[i] for i in sorted(self.draft_keys))
        if not messagebox.askyesno("同步 USB 键盘",
                f"请关闭其他键盘配置软件的同步。备份原配置后写入 {changed}？",default="no"):
            return
        if not self.save():
            self.key_status.set("客户端设置保存失败，未开始同步")
            return
        original,platform = self.original_config,self.original_platform
        factory = self.original_factory
        edits = {i:value for i,(_,value) in self.draft_keys.items()}
        def work(path):
            data = board.sync_keys(path,original,edits,core.DATA/"Backups"/"Keymap",platform,factory)
            return "saved",(data,platform,False)
        self.key_task("正在备份原配置并等待键盘确认",work)
