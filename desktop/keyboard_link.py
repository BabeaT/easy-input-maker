"""Babea HID user actions. No global key hook, no writes until explicitly requested."""
import binascii
import json
import os
import re
import secrets
import struct
import time
import uuid
import hid
import sound_kit
from voice_core import PRESETS

NATIVE = {"未绑定":"disabled","复制":"copy","粘贴":"paste","全选":"select_all","撤销":"undo"}
LOCAL = ("听写","润色","翻译","自定义","结束","复制原文","复制结果","工作流")
ACTIONS = tuple(dict.fromkeys(LOCAL + tuple(PRESETS) + tuple(NATIVE)))
EDIT_ACTIONS = ACTIONS + ("快捷键", "固定文字")
KEY_NAMES = tuple(f"KEY{i}" for i in range(1,9))
USB_ID = (0x303a, 0x1006)


def set_light(path,payload):
    """Status lights, HID feature report 0x12. Expires on the keyboard."""
    if len(payload)!=16:
        raise ValueError("灯光命令长度无效")
    dev = hid.device()
    dev.open_path(path)
    try:
        dev.send_feature_report(b"\x12"+payload)
    finally:
        dev.close()


def read_battery(path):
    dev = hid.device()
    dev.open_path(path)
    try:
        return battery(json.loads(read_response(dev,1,4,512)))
    finally:
        dev.close()


def read_trace(path):
    """The keyboard's record of its wireless link. Firmware 0.4.55 and later."""
    dev = hid.device()
    dev.open_path(path)
    try:
        return read_response(dev,4,7,2049)
    finally:
        dev.close()


def write_sounds(path,manifest,payload,progress,journal,cancelled):
    """Replace the keyboard's own sounds. Returns the digest it now holds."""
    dev = hid.device()
    dev.open_path(path)
    try:
        return sound_kit.Transfer(dev,cancelled).write(manifest,payload,progress,journal)
    finally:
        dev.close()


def studio_firmware(version):
    """True if this firmware can change the sleep time and play key sounds.
    Some status replies cut the version to 16 characters."""
    found = re.match(r"(\d+)\.(\d+)\.(\d+)-idf-v2-st",str(version or ""))
    return bool(found) and tuple(map(int,found.groups()))>=(0,4,54)


def battery(status):
    """Percent 0-100 or None. The firmware reports 0 mV before its first sample."""
    percent,mv = (status or {}).get("battery_percent"),(status or {}).get("battery_mv",1)
    if type(percent) is not int or not 0<=percent<=100 or not mv:
        return None
    return percent


def usb_keyboards():
    return [d for d in hid.enumerate(*USB_ID)
            if d["usage_page"] == 0xff00 and d["usage"] == 2
            and d["interface_number"] == 0]


def fingerprint(data):
    return len(data), binascii.crc_hqx(data,65535)


def read_response(dev,flags,kind,max_len):
    request = secrets.randbits(32) or 1
    if dev.send_feature_report(struct.pack("<B3sBIB7x",19,b"S3R",1,request,flags)) != 17:
        raise OSError("无法发出 USB 读取请求")
    chunks = {}
    metadata = None
    deadline = time.monotonic()+3
    while time.monotonic()<deadline:
        report = bytes(dev.read(64,100))
        if len(report)!=64 or report[:2]!=bytes((17,kind)) or report[5]!=1:
            continue
        seen, size, crc = struct.unpack_from("<IHH",report,6)
        if seen!=request:
            continue
        index, count, length = report[2:5]
        if not 0<size<=max_len or count!=(size+49)//50 or index>=count:
            raise ValueError("键盘状态长度无效")
        expected = min(50,size-index*50)
        if length != expected+9 or (metadata and metadata!=(size,crc)) or index in chunks:
            raise ValueError("键盘状态分包不完整")
        metadata = size, crc
        chunks[index] = report[14:14+expected]
        if len(chunks)==count:
            data = b"".join(chunks[i] for i in range(count))
            if fingerprint(data)!=metadata:
                raise ValueError("键盘状态校验失败")
            return data
    raise TimeoutError("USB 读取超时，请检查固件版本与连接")


def read_status(dev):
    status = json.loads(read_response(dev,1,4,512))
    if status.get("schema")!="ai_keyboard.config_status.v1" or status.get("saved") is not True:
        raise ValueError("键盘未确认当前保存状态")
    if type(status.get("bytes")) is not int or type(status.get("crc16")) is not int:
        raise ValueError("键盘未返回有效配置指纹")
    return status


def read_config(dev):
    reply = read_response(dev,2,6,2049)
    if reply[:1] not in (b"S",b"F"):
        raise ValueError("固件无法确认原配置，已停止同步")
    data = reply[1:]
    doc,_ = configuration(data)
    return data,reply[:1]==b"F"


def read_baseline(dev):
    data,factory = read_config(dev)
    status = read_status(dev)
    if factory:
        doc,_ = configuration(data)
        if status["bytes"]!=0 or doc.get("target_platform")!=status.get("target_platform"):
            raise ValueError("设备配置在读取期间已变化")
    else:
        require_baseline(data,status)
    return data,status["target_platform"],factory


def export_config(path):
    dev = hid.device()
    dev.open_path(path)
    try:
        return read_baseline(dev)
    finally:
        dev.close()


def snapshot(path):
    dev = hid.device()
    dev.open_path(path)
    try:
        return read_status(dev)
    finally:
        dev.close()


def _unique_fields(pairs):
    result = dict(pairs)
    if len(result)!=len(pairs):
        raise ValueError("配置包含重复字段")
    return result


def _invalid_number(_):
    raise ValueError("原配置含无效数字")


def configuration(data):
    if not 0<len(data)<=2048 or b"\0" in data:
        raise ValueError("原配置长度无效")
    doc = json.loads(data.decode("utf-8"),object_pairs_hook=_unique_fields,
                     parse_constant=_invalid_number)
    try:
        profile = doc["profiles"][0]
        keys = profile["keys"]
        if (doc["schema"]!="ai_keyboard.v1" or not isinstance(profile["encoder"],dict)
                or any(not isinstance(keys[key],dict) or "press" not in keys[key] for key in KEY_NAMES)):
            raise ValueError("原配置缺少完整的八键或旋钮设置")
    except (KeyError,IndexError,TypeError):
        raise ValueError("需要完整且未经重排的 Maker 配置 JSON") from None
    return doc,keys


def require_baseline(data,status,expected=None):
    if not status["bytes"]:
        raise ValueError("键盘没有保存的配置。当前固件无法导出可恢复的原配置，同步已锁定")
    if (status["bytes"],status["crc16"])!=fingerprint(data):
        raise ValueError("原配置与设备的当前长度或 CRC 不一致，不能同步")
    if expected is not None and status.get("target_platform")!=expected:
        raise ValueError("键盘系统模式已变化，请重新读取")
    doc,keys = configuration(data)
    platform = status.get("target_platform")
    if platform not in ("windows","macos") or doc.get("target_platform",platform)!=platform:
        raise ValueError("原配置与当前系统模式不同，同步可能改变其他键位")
    return doc,keys


def action_value(action,value,uid):
    if action=="快捷键":
        if not re.fullmatch(r"(?:(?:Ctrl|Shift|Alt|Meta)\+)*(?:[A-Z0-9]|F(?:[1-9]|1[0-9]|2[0-4])|Return|Tab|Space|Esc|Backspace|Up|Down|Left|Right)",value):
            raise ValueError("快捷键格式示例 Ctrl+Shift+A")
        return {"hotkey":value}
    if action=="固定文字":
        if not value or len(value.encode("utf-8"))>960 or any(ord(c)<32 for c in value):
            raise ValueError("固定文字限单行，最多 960 个 UTF-8 字节")
        return {"text":value}
    if action in NATIVE:
        return NATIVE[action]
    if action not in ACTIONS or str(uuid.UUID(uid))!=uid:
        raise ValueError("动作或键位标识无效")
    return "host_action:"+uid


def _guard_legacy_preset(keys):
    # Editing this older preset breaks the firmware's automatic upgrade of
    # its last four bindings, even when their original JSON is unchanged.
    if (tuple(keys[k]["press"] for k in KEY_NAMES[:4]) ==
            ("voice_ptt_hold",{"hotkey":"Return"},"edit_ptt_hold",{"hotkey":"Backspace"})
            and any(keys[k]["press"] in ({"hotkey":"Meta+"+c},{"hotkey":"Ctrl+"+c})
                    for k,c in zip(KEY_NAMES[4:],"ACVZ"))):
        raise ValueError("旧配置会触发固件的自动键位迁移，无法保证其他键保持原行为")


def patch_keys(original,edits):
    doc,keys = configuration(original)
    _guard_legacy_preset(keys)
    edits = dict(edits)
    knob = edits.pop("knob",None)
    if knob:
        encoder = doc["profiles"][0]["encoder"]
        for field in ("left","right","press"):
            if field in knob:
                encoder[field] = knob[field]
        if "mode" in knob:
            scroll = encoder.setdefault("scroll",{"enabled":True})
            if not isinstance(scroll,dict):
                raise ValueError("原配置的旋钮设置无法识别")
            scroll["mode"] = knob["mode"]
    if "sleep" in edits:
        doc["idle_sleep_minutes"] = edits.pop("sleep")
    for index,value in edits.items():
        if not 0<=index<8:
            raise ValueError("只允许修改八个实体主键")
        keys[KEY_NAMES[index]]["press"] = value
    data = json.dumps(doc,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")
    if len(data)>2048:
        raise ValueError("合并后配置超过 2048 字节")
    return data


def backup(data,directory):
    directory.mkdir(parents=True,exist_ok=True)
    file = directory / f"keyboard-before-{secrets.token_hex(8)}.json"
    with file.open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    if file.read_bytes()!=data:
        raise OSError("原配置备份校验失败")
    return file


def sync_keys(path,original,edits,directory,platform,factory=False):
    if not edits:
        raise ValueError("没有待同步的按键")
    still_current = (original,platform,factory)
    return write_verified(path,still_current,patch_keys(original,edits),directory)


def restore_keys(path,baseline,saved,directory):
    original,_,_ = baseline
    _,keys = configuration(original)
    _,previous = configuration(saved)
    edits = {i:previous[k]["press"] for i,k in enumerate(KEY_NAMES)
             if keys[k]["press"]!=previous[k]["press"]}
    if not edits:
        raise ValueError("备份和当前八键动作一致")
    return write_verified(path,baseline,patch_keys(original,edits),directory)


def set_platform(path,baseline,target,directory):
    """Switch the keyboard's system mode by writing the same config with a new
    target_platform. The firmware saves config and platform together."""
    if target not in ("windows","macos"):
        raise ValueError("系统模式无效")
    original,platform,_ = baseline
    if platform==target:
        raise ValueError("键盘已经是这个系统模式")
    doc,keys = configuration(original)
    _guard_legacy_preset(keys)
    doc["target_platform"] = target
    data = json.dumps(doc,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf-8")
    if len(data)>2048:
        raise ValueError("配置超过 2048 字节")
    return write_verified(path,baseline,data,directory,target)


def write_verified(path,baseline,data,directory,new_platform=None):
    original,platform,_ = baseline
    final_platform = new_platform or platform
    dev = hid.device()
    dev.open_path(path)
    try:
        if read_baseline(dev)!=baseline:
            raise ValueError("设备配置已变化，请重新读取")
        backup(original,directory)
        if read_baseline(dev)!=baseline:
            raise ValueError("备份后设备配置已变化，请重新读取")
        for packet in reports(data):
            if dev.send_feature_report(packet)!=64:
                raise OSError("USB 写入未确认，请重新读取状态")
        end = time.monotonic()+5
        while time.monotonic()<end:
            if acknowledged(bytes(dev.read(64,100)),data):
                break
        else:
            raise TimeoutError("键盘未确认保存，请读取状态后再处理")
        if read_baseline(dev)!=(data,final_platform,False):
            raise ValueError("设备保存回读不一致，请重新读取")
        return data
    finally:
        dev.close()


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


def run(ids,stop,events,path=None):
    if path is None:
        path = device_path(usb_keyboards(),True)
    dev=hid.device()
    try:
        dev.open_path(path)
        events.put(("key_status","USB 实体键监听已开启 · 现在可以按键"))
        while not stop.is_set():
            index=decode(bytes(dev.read(64,100)),ids)
            if index is not None and not stop.is_set():
                events.put(("key",index))
    finally:
        dev.close()
