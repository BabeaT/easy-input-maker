"""BabeaT Studio BLE. No pairing, discovery broadcasts, file or network I/O."""
import asyncio
from contextlib import contextmanager
from queue import Full
import secrets
import struct
import threading
import time

import numpy as np

SOURCE = "BabeaT Studio · 蓝牙键盘麦克风"
LEGACY_SOURCE = "Babea Voice · 蓝牙键盘麦克风"
BASE = "6657e7e6-0996-4f51-a460-b0a197cf19"
SERVICE, CONTROL, STREAM = (BASE + s for s in ("01", "02", "03"))
STEPS = (7,8,9,10,11,12,13,14,16,17,19,21,23,25,28,31,34,37,41,45,50,
         55,60,66,73,80,88,97,107,118,130,143,157,173,190,209,230,253,
         279,307,337,371,408,449,494,544,598,658,724,796,876,963,1060,
         1166,1282,1411,1552,1707,1878,2066,2272,2499,2749,3024,3327,
         3660,4026,4428,4871,5358,5894,6484,7132,7845,8630,9493,10442,
         11487,12635,13899,15289,16818,18500,20350,22385,24623,27086,29794,32767)
ADJUST = (-1,-1,-1,-1,2,4,6,8)


class AudioError(Exception):
    """Only static, privacy-safe messages are shown in the UI."""


class Decoder:
    def __init__(self, token):
        self.token = token
        self.expected = None
        self.missing = 0

    def feed(self, packet):
        if len(packet) != 89:
            return []
        token, seq, sample, index = struct.unpack_from("<IHhB", packet)
        if token != self.token or index > 88:
            return []
        gap = 0 if self.expected is None else (seq-self.expected) & 65535
        if gap >= 32768:
            return []
        self.expected = (seq+1) & 65535
        self.missing += gap
        samples = [sample]
        for i in range(159):
            code = (packet[9+i//2] >> (4*(i%2))) & 15
            step = STEPS[index]
            change = step >> 3
            if code & 4: change += step
            if code & 2: change += step >> 1
            if code & 1: change += step >> 2
            sample = max(-32768, min(32767, sample + (-change if code & 8 else change)))
            samples.append(sample)
            index = max(0, min(88, index + ADJUST[code & 7]))
        return [np.zeros(160, np.float32) for _ in range(min(4, gap))] + [
            np.array(samples, dtype=np.float32) / 32768.]


async def keyboard():
    from winrt.windows.devices.bluetooth import BluetoothLEDevice
    from winrt.windows.devices.enumeration import DeviceInformation
    from bleak.backends.device import BLEDevice
    selector = BluetoothLEDevice.get_device_selector_from_pairing_state(True)
    entries = await DeviceInformation.find_all_async(selector, [])
    matches = [e for e in entries if e.name == "EasyInput AI"]
    if len(matches) != 1:
        raise AudioError("未找到唯一的已配对 EasyInput AI，未连接其他设备")
    dev = await BluetoothLEDevice.from_id_async(matches[0].id)
    if dev is None:
        raise AudioError("无法访问已配对键盘")
    try:
        address = dev.bluetooth_address.to_bytes(6, "big").hex(":").upper()
        return BLEDevice(address, matches[0].name, None)
    finally:
        dev.close()


async def receive(client, fifo, stopping):
    service = client.services.get_service(SERVICE)
    if not service or not all(service.get_characteristic(c) for c in (STREAM, CONTROL)):
        raise AudioError("未发现 BabeaT Studio 蓝牙音频服务，请检查固件版本")
    token = secrets.randbelow(0xffffffff) + 1
    decoder = Decoder(token)
    last = None
    overflow = False

    def notify(_, data):
        nonlocal last, overflow
        for block in decoder.feed(data):
            last = time.monotonic()
            try: fifo.put_nowait(block)
            except Full: overflow = True

    async def send(code):
        await with_timeout(client.write_gatt_char(
            CONTROL, struct.pack("<BI", code, token), response=True), 1.5,
            {0: "停止蓝牙录音超时", 1: "键盘未确认启动录音", 2: "键盘未确认录音心跳"}[code])

    await with_timeout(client.start_notify(STREAM, notify), 3, "订阅键盘音频通知超时")
    start_requested = False
    try:
        if stopping.is_set(): return
        start_requested = True
        await send(1)
        begin = beat = time.monotonic()
        while not stopping.is_set():
            now = time.monotonic()
            if overflow:
                raise AudioError("蓝牙音频处理积压，转发已停止")
            if not client.is_connected or (last and now-last > 1.5):
                raise AudioError("键盘蓝牙音频中断，已停止收音")
            if last is None and now-begin > 3:
                raise AudioError("未收到蓝牙音频，检查 USB 麦克风是否正在被占用")
            if now-beat >= .75:
                await send(2)
                beat = now
            await asyncio.sleep(.04)
    finally:
        if client.is_connected:
            # An ACK may be lost after the keyboard accepts Start. Attempt
            # Stop even then. The firmware lease also expires without a heartbeat.
            if start_requested:
                try: await send(0)
                except Exception: pass
            try:
                await asyncio.wait_for(client.stop_notify(STREAM), 1)
            except Exception:
                pass


async def with_timeout(call, seconds, message):
    try:
        return await asyncio.wait_for(call, seconds)
    except TimeoutError:
        raise AudioError(message) from None


async def connect(fifo, stopping):
    from bleak import BleakClient
    device = await with_timeout(keyboard(), 5, "查询已配对键盘超时")
    if stopping.is_set(): return
    from bleak.exc import BleakGATTProtocolError
    # Windows may reject uncached discovery on a paired HID device (error 22).
    # Cache only GATT metadata. Never replay a recording command on failure.
    try:
        for cached in (True, False):
            if stopping.is_set(): return
            opening = True
            try:
                async with BleakClient(device, services=[SERVICE], timeout=8,
                                       winrt={"use_cached_services": cached}) as client:
                    opening = False
                    if stopping.is_set(): return
                    service = client.services.get_service(SERVICE)
                    if cached and (not service or not all(service.get_characteristic(c)
                                                           for c in (CONTROL, STREAM))):
                        continue
                    await receive(client, fifo, stopping)
                    return
            except TimeoutError:
                if opening:
                    raise AudioError("连接键盘蓝牙音频服务超时，请确认键盘开机并已唤醒") from None
                raise
    except PermissionError as exc:
        raise AudioError("Windows 拒绝访问键盘蓝牙音频服务，已停止收音") from exc
    except BleakGATTProtocolError as exc:
        if exc.args and exc.args[0] == 14:
            raise AudioError("键盘拒绝了蓝牙音频请求（ATT 0x0E），请检查键盘连接和通知订阅") from None
        raise


@contextmanager
def stream(fifo):
    stopping = threading.Event()
    errors = []

    def run():
        try: asyncio.run(connect(fifo, stopping))
        except AudioError as exc: errors.append(exc)
        except Exception: errors.append(AudioError("蓝牙连接或控制失败，请检查配对、键盘电源和音频服务"))

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    try:
        yield errors
    finally:
        stopping.set()
        thread.join(timeout=2)
