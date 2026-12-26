"""The keyboard's own record of its wireless link, as sentences.

Read over USB (firmware 0.4.55 and later). It holds times, events and numbers
only: no addresses, no key assignments, no text, no audio. The wire format is
components/keyboard/include/keyboard/link_trace.h.
"""
import struct

RESETS = {1: "上电", 3: "软件重启", 4: "程序崩溃", 5: "看门狗", 6: "看门狗", 7: "看门狗", 8: "从休眠醒来", 9: "电压过低"}
REASONS = {0x208: "信号丢失（双方收不到对方）", 0x213: "电脑主动断开", 0x216: "键盘主动断开",
           0x23E: "连接没有建立成功", 0x23D: "加密校验失败", 0x205: "配对信息不匹配"}
ENDS = {0: "电脑让它停", 1: "收不到电脑的心跳，自己停了", 2: "连接断了"}
COMMANDS = {0: "停止", 1: "开始录音", 2: "心跳", 3: "开始录音（含按键前的声音）"}


def parse(data):
    """-> (now in ms, events ever, [(ms, event, value, detail)])"""
    if len(data) < 12 or data[:4] != b"KLT\x01" or (len(data) - 12) % 8:
        raise ValueError("键盘日志格式不对")
    now, total = struct.unpack_from("<II", data, 4)
    return now, total, [struct.unpack_from("<IBBH", data, at) for at in range(12, len(data), 8)]


def sentence(event, value, detail):
    if event == 1:
        return f"键盘启动（{RESETS.get(value, f'原因 {value}')}）"
    if event == 2:
        return "蓝牙连上" if value else f"蓝牙连接失败，代码 {detail}"
    if event == 3:
        return f"蓝牙断开：{REASONS.get(detail, '其他原因')}，代码 {detail}"
    if event == 4:
        return "加密完成" if value else f"加密失败，代码 {detail}"
    if event == 5:
        return f"连接间隔 {detail * 1.25:g} 毫秒" + (f"，更新失败 {value}" if value else "")
    if event == 6:
        return "电脑接上了蓝牙麦克风" if value else "电脑放开了蓝牙麦克风"
    if event == 7:
        return "开始录音" + ("（含按键前的声音）" if value else "")
    if event == 8:
        return f"录音结束：{ENDS.get(value, value)}"
    if event == 9:
        return f"发出 {detail} 个语音包" + (f"，缓冲区最少剩 {value} 格" if value < 255 else "")
    if event == 10:
        return f"发送拥堵 {'255 次以上' if value == 255 else f'{value} 次'}，还有 {detail} 个包在排队"
    if event == 11:
        return f"拒绝了电脑的命令：{COMMANDS.get(value, value)}"
    if event == 12:
        return f"按下 KEY{value}" + ("" if detail else "，但蓝牙没连着")
    if event == 13:
        return "USB 接上" if value else "USB 拔掉"
    return f"事件 {event}（{value}，{detail}）"


def render(data):
    """Newest last. Times count back from the moment of reading."""
    now, total, events = parse(data)
    lines = [f"键盘记录 {len(events)} 条（开机以来共 {total} 条）"]
    for ms, event, value, detail in events:
        ago = ((now - ms) & 0xffffffff) / 1000
        back = f"{int(ago // 60)} 分 {ago % 60:04.1f} 秒前" if ago >= 60 else f"{ago:.1f} 秒前"
        lines.append(f"{ms / 1000:10.2f} 秒  {back:>14}  {sentence(event, value, detail)}")
    return "\n".join(lines)
