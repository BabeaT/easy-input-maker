"""Babea HID user actions. No global key hook, no writes until explicitly requested."""
import binascii
import json
import struct
import time
import uuid
import hid
from voice_core import PRESETS

NATIVE = {"未绑定":"disabled","复制":"copy","粘贴":"paste","全选":"select_all","撤销":"undo"}
LOCAL = ("听写","润色","翻译","自定义","结束","复制原文","复制结果","工作流")
ACTIONS = tuple(dict.fromkeys(LOCAL + tuple(PRESETS) + tuple(NATIVE)))


def device_path(devices, usb_only=False):
    matches = [d for d in devices if d["usage_page"] == 0xff00 and d["usage"] == 2]
    usb = [d for d in matches if d["interface_number"] == 0]
    selected = usb if usb or usb_only else matches
    if len(selected) != 1:
        raise ValueError("请连接唯一的 EasyInput AI 键盘")
    return selected[0]["path"]


def payload(keys, ids):
    if len(keys) != 8 or len(ids) != 8 or len(set(ids)) != 8:
        raise ValueError("八键映射不完整")
    bindings = {}
    for i, (action, uid) in enumerate(zip(keys, ids), 1):
        if action not in ACTIONS or str(uuid.UUID(uid)) != uid:
            raise ValueError("动作或键位标识无效")
        bindings[f"KEY{i}"] = {"press":NATIVE.get(action, "host_action:" + uid)}
    profile = dict(id="default",keys=bindings,encoder=dict(left="disabled",right="disabled",press="scroll_axis_toggle"))
    data = json.dumps(dict(schema="ai_keyboard.v1",target_platform="windows",audio_enabled=False,
                           profiles=[profile]),separators=(",",":")).encode()
    if len(data)>2048: raise ValueError("键位配置过大")
    return data


def reports(data):
    crc = binascii.crc_hqx(data,65535)
    for i in range(0,len(data),52):
        chunk=data[i:i+52]
        header=struct.pack("<B3sBBBH BH",16,b"S3C",1,i//52,(len(data)+51)//52,len(data),len(chunk),crc)
        yield (header+chunk).ljust(64,b"\0")


def acknowledged(report,data):
    expected = struct.pack("<BBBBBBBHHB",17,3,0,1,7,1,1,len(data),binascii.crc_hqx(data,65535),1)
    return report.startswith(expected)


def decode(report,ids):
    if len(report)!=64 or report[:5]!=bytes([17,5,0,1,36]):
        return None
    try:
        return ids.index(report[5:41].decode("ascii"))
    except (UnicodeError,ValueError):
        return None


def run(ids,stop,events,sync=None):
    path = device_path(hid.enumerate(0x303a,0x1006), sync is not None)
    dev=hid.device()
    try:
        dev.open_path(path)
        if sync is not None:
            for packet in reports(sync):
                if dev.send_feature_report(packet)!=64:
                    raise OSError("短写")
            end=time.monotonic()+5
            while time.monotonic()<end:
                if acknowledged(bytes(dev.read(64,100)),sync):
                    events.put(("state","键盘已确认保存 · 长度和校验值一致"))
                    return
            raise TimeoutError("未收到匹配的保存确认，设备状态未知")
        events.put(("state","正在监听键盘 · 仅接收已绑定的动作"))
        while not stop.is_set():
            index=decode(bytes(dev.read(64,100)),ids)
            if index is not None and not stop.is_set():
                events.put(("key",index))
    finally:
        dev.close()
