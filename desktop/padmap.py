"""PADS: map Studio actions to keyboard config values and trigger keys.

Pure logic, safe to import anywhere. Voice and Studio actions are sent by the
keyboard as F13-F22 and F24 (firmware with F13-F24 support) and claimed by the
desktop keyboard hook, so they work the same over USB and Bluetooth.
Native actions are sent by the keyboard itself and work without Studio.
"""

# action id -> (label, kind, wire value or None for parameterised actions)
ACTIONS = {
    "voice": ("开麦说话", "voice", {"hotkey": "F13"}),
    "bars": ("BARS 口播稿", "voice", {"hotkey": "F14"}),
    "edit": ("AI 改选中", "voice", {"hotkey": "F15"}),
    "again": ("再贴一次", "studio", {"hotkey": "F16"}),
    "mute": ("会议静音", "studio", {"hotkey": "F17"}),
    "pause": ("暂停 / 继续录音", "studio", {"hotkey": "F18"}),
    "flow_prev": ("上一个笔法", "studio", {"hotkey": "F19"}),
    "flow_next": ("下一个笔法", "studio", {"hotkey": "F20"}),
    # Not F23: the Copilot key of newer laptops sends it.
    "step": ("流程 · 贴下一步", "studio", {"hotkey": "F21"}),
    "step_b": ("固定流程 A", "studio", {"hotkey": "F22"}),
    "step_c": ("固定流程 B", "studio", {"hotkey": "F24"}),
    "copy": ("复制", "native", "copy"),
    "paste": ("粘贴", "native", "paste"),
    "select_all": ("全选", "native", "select_all"),
    "undo": ("撤销", "native", "undo"),
    "enter": ("回车", "native", {"hotkey": "Return"}),
    "backspace": ("退格", "native", {"hotkey": "Backspace"}),
    "hotkey": ("快捷键…", "diy", None),
    "text": ("固定文字…", "diy", None),
    "none": ("空着", "diy", "disabled"),
}
CATEGORIES = (
    ("VOICE 语音", ("voice", "bars", "edit")),
    ("STUDIO", ("step", "step_b", "step_c", "again", "mute", "pause", "flow_prev", "flow_next")),
    ("NATIVE 键盘原生", ("copy", "paste", "select_all", "undo", "enter", "backspace")),
    ("DIY", ("hotkey", "text", "none")),
)
FACTORY = {
    "voice_ptt_hold": ("factory_voice", "开麦（出厂 · 右 Win）", "voice"),
    "edit_ptt_hold": ("factory_edit", "开麦（出厂 · 右 Alt）", "voice"),
}

# Windows virtual-key codes for keys the desktop hook may claim.
TRIGGER_KEYS = {"RWIN": 0x5C, "RALT": 0xA5}
TRIGGER_KEYS.update({f"F{n}": 0x7C + n - 13 for n in range(13, 25)})
TRIGGER_LABELS = {"RWIN": "右 Win（出厂 KEY1）", "RALT": "右 Alt（出厂 KEY3 / 电脑键盘）"}
HOOK_ACTIONS = ("voice", "bars", "edit", "again", "mute", "pause", "flow_prev", "flow_next",
                "step", "step_b", "step_c")
DEFAULT_TRIGGERS = {"F13": "voice", "F14": "bars", "F15": "edit", "F16": "again", "F17": "mute",
                    "F18": "pause", "F19": "flow_prev", "F20": "flow_next",
                    "F21": "step", "F22": "step_b", "F24": "step_c", "RWIN": "voice", "RALT": "voice"}
# Keys only the keyboard itself sends. A normal PC keyboard has no F13-F24.
PAD_KEYS = {vk for name, vk in TRIGGER_KEYS.items() if name != "RALT"}
# The knob has two whole setups instead of three separate bindings. "keys" needs
# firmware that can send a key per detent; older firmware refuses the config.
KNOBS = {
    "studio": dict(left={"hotkey": "F19"}, right={"hotkey": "F20"}, press={"hotkey": "F18"}, mode="keys"),
    "scroll": dict(left="disabled", right="disabled", press="scroll_axis_toggle", mode="scroll"),
}
_HOTKEY_KEYS = ("Return", "Tab", "Space", "Esc", "Backspace", "Up", "Down", "Left", "Right")


def valid_hotkey(value):
    parts = value.split("+")
    *mods, key = parts
    if any(m not in ("Ctrl", "Shift", "Alt", "Meta") for m in mods) or len(set(mods)) != len(mods):
        return False
    if len(key) == 1 and (key.isdigit() or "A" <= key <= "Z"):
        return True
    if key.startswith("F") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return True
    return key in _HOTKEY_KEYS


def encode(action, param=""):
    """Studio action -> keyboard config ``press`` value."""
    if action not in ACTIONS:
        raise ValueError("未知动作")
    if action == "hotkey":
        if not valid_hotkey(param or ""):
            raise ValueError("快捷键格式示例 Ctrl+Shift+A")
        return {"hotkey": param}
    if action == "text":
        if not param or len(param.encode("utf-8")) > 960 or any(ord(c) < 32 for c in param):
            raise ValueError("固定文字限单行，最多 960 个 UTF-8 字节")
        return {"text": param}
    return ACTIONS[action][2]


def decode(press):
    """Keyboard config ``press`` value -> dict(action, label, kind, param)."""
    for action, (label, kind, wire) in ACTIONS.items():
        if wire is not None and press == wire:
            return dict(action=action, label=label, kind=kind, param="")
    if isinstance(press, str) and press in FACTORY:
        action, label, kind = FACTORY[press]
        return dict(action=action, label=label, kind=kind, param="")
    if isinstance(press, dict) and "hotkey" in press:
        return dict(action="hotkey", label=press["hotkey"], kind="diy", param=press["hotkey"])
    if isinstance(press, dict) and "text" in press:
        return dict(action="text", label="固定文字", kind="diy", param=press["text"])
    if isinstance(press, str) and press.startswith("host_action:"):
        return dict(action="legacy", label="旧版客户端动作", kind="diy", param="")
    return dict(action="other", label="原有动作", kind="diy", param="")


def decode_knob(encoder):
    """Keyboard config ``encoder`` value -> "studio", "scroll" or "other"."""
    scroll = encoder.get("scroll")
    mode = scroll.get("mode", "scroll") if isinstance(scroll, dict) else "scroll"
    for name, want in KNOBS.items():
        if mode == want["mode"] and encoder.get("press") == want["press"] and (
                name == "scroll" or all(encoder.get(k) == want[k] for k in ("left", "right"))):
            return name
    return "other"


def bindings(triggers):
    """Settings trigger map {key name: action} -> {virtual key: action}."""
    out = {}
    for name, action in (triggers or {}).items():
        if name in TRIGGER_KEYS and action in HOOK_ACTIONS:
            out[TRIGGER_KEYS[name]] = action
    return out
