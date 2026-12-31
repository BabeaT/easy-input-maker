"""Per-session audio. Never selects a system default or plays to a speaker."""
from contextlib import ExitStack, contextmanager
from queue import Queue, Full, Empty
import threading
import ctypes
import time
import wireless
from mic_watch import is_cable
from collections import deque
import numpy as np
import sounddevice as sd
from aec_audio_processing import AudioProcessor
from recognizer import RATE

FRAME = RATE // 100
LEVELS = ("关闭", "轻度", "标准", "强力")


USB_MIC = "EasyInput AI Microphone"
SWITCH_S = 2.0          # Bluetooth silent for this long: use the cable if there is one

# PortAudio reads the device list once, when it starts. Restarting it is the
# only way to see a microphone plugged in later, and would cut every open
# stream, so ``_pa`` counts them.
_pa_lock = threading.RLock()
_pa_open = 0


@contextmanager
def _stream_open():
    global _pa_open
    with _pa_lock:
        _pa_open += 1
    try:
        yield
    finally:
        with _pa_lock:
            _pa_open -= 1


def rescan():
    """Read the device list again. False while any sound stream is open.

    Call from one long-lived thread: PortAudio ties COM to the caller."""
    with _pa_lock:
        if _pa_open:
            return False
        sd._terminate()
        sd._initialize()
        return True


def wasapi_devices():
    with _pa_lock:
        return [(i, d) for i, d in enumerate(sd.query_devices())
                if sd.query_hostapis(d["hostapi"])["name"] == "Windows WASAPI"]


def usb_microphone():
    """Name of the keyboard's USB microphone, or None."""
    names = [d["name"] for _, d in wasapi_devices() if d["max_input_channels"] and USB_MIC in d["name"]]
    return names[0] if len(names) == 1 else None


VIRTUAL = ("cable output", "voicemeeter", "virtual")
# Opening the microphone of a Bluetooth speaker switches it to call quality.
HANDS_FREE = ("hands-free", "handsfree", "免提", "ag audio")


def default_speaker():
    """Name of the Windows default playback device, or ""."""
    with _pa_lock:
        api = next((a for a in sd.query_hostapis() if a["name"] == "Windows WASAPI"), None)
        index = api["default_output_device"] if api else -1
        return sd.query_devices(index)["name"] if index >= 0 else ""


def default_microphone():
    """The Windows default microphone, or the first real one. None if absent."""
    with _pa_lock:
        devices = [(i, d) for i, d in wasapi_devices() if d["max_input_channels"]]
        apis = sd.query_hostapis()
    names = [d["name"] for _, d in devices]

    def usable(name):
        low = name.lower()
        return names.count(name) == 1 and not any(w in low for w in VIRTUAL + HANDS_FREE)
    api = next((a for a in apis if a["name"] == "Windows WASAPI"), None)
    preferred = api["default_input_device"] if api else -1
    for i, d in devices:
        if i == preferred and usable(d["name"]):
            return d["name"]
    return next((n for n in names if usable(n)), None)


def select_device(devices, name, output=False):
    if output and not is_cable(name):
        raise ValueError("只允许输出到 VB-CABLE")
    field = "max_output_channels" if output else "max_input_channels"
    matches = [i for i, d in devices if d[field] and d["name"] == name]
    if len(matches) != 1:
        raise ValueError("设备未连接或名称重复，请重新选择")
    return matches[0]


def pcm(data):
    return np.rint(np.clip(data * 32768., -32768, 32767)).astype("<i2").tobytes()


class InputBuffer:
    """Keep valid WASAPI samples after an isolated input overflow."""
    def __init__(self, fifo):
        self.fifo = fifo
        self.failed = threading.Event()
        self.glitches = 0

    def read(self, data, n, timing, status):
        self.glitches = self.glitches + 1 if status or n != FRAME else 0
        if self.glitches >= 10:
            self.failed.set()
            return
        if n != FRAME or not len(data):
            return
        try:
            self.fifo.put_nowait(data[:,0].copy())
        except Full:
            self.failed.set()


class Enhance:
    def __init__(self, level, agc, echo, delay):
        self.echo = echo
        self.delay = min(500, max(0, int(delay)))
        self.ap = None
        if level or agc or echo:
            self.ap = AudioProcessor(enable_aec=echo, enable_ns=bool(level),
                                     ns_level=level, enable_agc=agc, agc_mode=2,
                                     enable_vad=False)
            self.ap.set_stream_format(RATE, 1)
            if echo:
                self.ap.set_reverse_stream_format(RATE, 1)

    def process(self, data, reference=None):
        if len(data) != FRAME:
            raise ValueError("Expected a 10 ms block")
        if self.ap is None:
            return data
        if self.echo:
            self.ap.process_reverse_stream(reference if reference is not None else bytes(FRAME*2))
            self.ap.set_stream_delay(self.delay)
        result = self.ap.process_stream(pcm(data))
        return np.frombuffer(result, "<i2").astype(np.float32) / 32768.


@contextmanager
def reference_stream():
    import pyaudiowpatch as pa
    refs = Queue(8)
    with pa.PyAudio() as api:
        dev = api.get_default_wasapi_loopback()
        if is_cable(dev["name"].removesuffix(" [Loopback]")):
            raise ValueError("不能将虚拟通道用作回声参考")
        rate, channels = int(dev["defaultSampleRate"]), dev["maxInputChannels"]
        if rate % 100 or rate < RATE or channels < 1:
            raise ValueError("不支持此输出格式")
        count = rate // 100
        positions = np.arange(FRAME) * rate / RATE
        indices = np.arange(count)

        def receive(raw, n, timing, status):
            if n == count:
                mono = np.frombuffer(raw, "<i2").reshape(-1,channels).mean(axis=1)
                block = np.interp(positions, indices, mono).astype("<i2").tobytes()
                if refs.full():
                    try: refs.get_nowait()
                    except Empty: pass
                refs.put_nowait(block)
            return None, pa.paContinue

        source = api.open(input=True, input_device_index=dev["index"], rate=rate,
                          channels=channels, format=pa.paInt16, frames_per_buffer=count,
                          stream_callback=receive)
        try:
            yield refs
        finally:
            source.close()


class Playout:
    """Bound latency and prime the output before playing each burst."""
    def __init__(self):
        self.blocks = deque(maxlen=16)
        self.ready = False
        self.active = threading.Event()

    def render(self, dest, n, timing, status):
        dest.fill(0)
        if n != FRAME or not self.blocks:
            self.ready = False
            return
        if not self.ready and len(self.blocks) < 6:
            return
        self.ready = True
        dest[:,0] = self.blocks.popleft()
        self.active.set()


@contextmanager
def audio_apartment():
    # WASAPI needs COM on the worker that opens and closes its streams.
    ole = ctypes.WinDLL("ole32")
    hr = ole.CoInitializeEx(None, 0)
    if hr == -2147417850:  # RPC_E_CHANGED_MODE: already initialized as STA.
        yield
        return
    if hr not in (0, 1):
        raise wireless.AudioError("无法初始化 Windows 音频线程")
    try:
        yield
    finally:
        ole.CoUninitialize()


def capture(name, stop, options, meter, meeting=False, on_air=None, gate=None, taps=None):
    """Yield 100 ms float32 chunks.

    gate: callable; while it returns True the meeting output receives silence
          (dictation in progress or meeting mute). Capture itself continues.
    taps: list of queues; every processed 10 ms block is also offered to each
          queue so dictation can share a running meeting stream (one BLE stream).
    """
    with audio_apartment():
        try:
            yield from _capture(name, stop, options, meter, meeting, on_air, gate, taps)
        except sd.PortAudioError as exc:
            raise wireless.AudioError("音频流启动或传输失败，请检查所选麦克风和虚拟声卡") from exc


def _capture(name, stop, options, meter, meeting, on_air, gate=None, taps=None):
    with _stream_open():
        yield from _capture_open(name, stop, options, meter, meeting, on_air, gate, taps)


def _capture_open(name, stop, options, meter, meeting, on_air, gate=None, taps=None):
    devices = wasapi_devices()
    ble = name == wireless.SOURCE
    try:
        mic = None if ble else select_device(devices, name)
    except ValueError as exc:
        raise wireless.AudioError("所选麦克风未连接或重名，请重新查找麦克风") from exc
    try:
        processor = Enhance(options["ns"], options["agc"], options["echo"], options["delay"])
    except Exception as exc:
        raise wireless.AudioError("降噪或增益初始化失败，请检查音频增强设置") from exc
    # A dictation that listens in has its own settings, not the meeting's.
    own = options.get("voice")
    kinds = ("ns", "agc", "echo", "delay")
    voice = Enhance(*(own[k] for k in kinds)) if own and any(own[k] != options[k] for k in kinds) else None
    # A key-press pre-roll arrives as one burst, much faster than real time.
    fifo = Queue(1500 if ble else 60)
    incoming = InputBuffer(fifo)
    shared = sd.WasapiSettings(auto_convert=True)
    with ExitStack() as stack:
        dest = None
        if meeting:
            idx = select_device(devices, options["cable"], True)
            playout = Playout()
            dest = stack.enter_context(sd.OutputStream(device=idx, channels=1, samplerate=RATE,
                blocksize=FRAME, dtype="float32", extra_settings=shared, callback=playout.render))
        refs = stack.enter_context(reference_stream()) if options["echo"] else None

        errors = []
        link = None

        def open_mic(index):
            stack.enter_context(sd.InputStream(device=index, channels=1, samplerate=RATE,
                blocksize=FRAME, dtype="float32", callback=incoming.read, extra_settings=shared))
        if ble:
            link = options.get("link")
            errors = stack.enter_context(link.stream(fifo, bool(options.get("preroll"))) if link
                                         else wireless.stream(fifo))
        else:
            open_mic(mic)
        batch = []
        deadline = time.monotonic() + (20 if ble else 2)
        heard = time.monotonic()
        while not stop.is_set():
            # Bluetooth went quiet and the cable is in: go on over USB. The
            # keyboard itself stops sending over Bluetooth once USB asks.
            if ble and (errors or time.monotonic() - heard > SWITCH_S):
                heard = time.monotonic()
                usb = usb_microphone()
                if usb:
                    try:
                        open_mic(select_device(wasapi_devices(), usb))
                    except (sd.PortAudioError, ValueError):
                        pass
                    else:
                        if link:
                            link.release()
                        ble, errors = False, []
                        deadline = time.monotonic() + 2
                        if options.get("on_source"):
                            options["on_source"](usb)
            if errors: raise errors[0]
            if incoming.failed.is_set():
                raise wireless.AudioError("麦克风连续丢帧或缓存已满，收音已停止")
            try: block = fifo.get(timeout=.1)
            except Empty:
                if time.monotonic() > deadline:
                    if ble:
                        raise wireless.AudioError("等待键盘蓝牙音频超时") from None
                    raise wireless.AudioError("所选麦克风没有返回声音") from None
                continue
            heard = time.monotonic()
            # The Bluetooth link resumes by itself and reports when it gives up.
            deadline = time.monotonic() + (15 if ble and options.get("link") else 2)
            try: ref = refs.get_nowait() if refs is not None else None
            except Empty: ref = None
            try:
                out = processor.process(block, ref)
                spoken = voice.process(block, ref) if voice and taps else out
            except Exception as exc:
                raise wireless.AudioError("音频增强处理失败，可关闭降噪、增益和回声消除后重试") from exc
            if taps:
                for q in list(taps):
                    try: q.put_nowait(spoken)
                    except Full: pass
            if dest is not None:
                if not dest.active:
                    raise wireless.AudioError("虚拟声卡输出中断，转发已停止")
                playout.blocks.append(np.zeros_like(out) if gate is not None and gate() else out)
                if on_air and playout.active.is_set():
                    on_air()
                    on_air = None
            batch.append(out)
            if len(batch) == 10:
                samples = np.concatenate(batch)
                meter(float(np.max(np.abs(samples))))
                yield samples
                batch.clear()
        if batch:
            yield np.concatenate(batch)


def buffered_capture(name, stop, options, meter):
    # Keep loopback and microphone aligned while the ASR model is busy.
    fifo = Queue(150)
    done = threading.Event()
    errors = []

    def produce():
        try:
            for chunk in capture(name, stop, options, meter):
                fifo.put(chunk, timeout=1)
        except Full:
            errors.append(wireless.AudioError("本地识别积压，已停止收音"))
        except wireless.AudioError as exc:
            errors.append(exc)
        except Exception:
            errors.append(wireless.AudioError("麦克风采集异常，请检查输入设备和回声参考"))
        finally:
            done.set()

    worker = threading.Thread(target=produce, daemon=True)
    worker.start()
    try:
        while not done.is_set() or not fifo.empty():
            try: yield fifo.get(timeout=.1)
            except Empty: continue
        if errors: raise errors[0]
    finally:
        stop.set()
        worker.join(timeout=3)
