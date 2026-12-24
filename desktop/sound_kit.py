"""The keyboard's own sounds: encoding, the set stored on this computer, USB transfer.

The keyboard replaces its whole set in one transaction and cannot send sounds
back, so the set lives here and is always written completely. Formats and the
transfer protocol are defined by features/speaker_assets in the firmware;
sound_probe.cpp checks this file against that code."""
import base64
import hashlib
import json
import os
import secrets
import struct
import time
import zlib
from pathlib import Path

import numpy as np

RATE = 48000
FRAME = 480
BLOCK = 4096
MAX_PAYLOAD = 0x80000
PLAN_BYTES = 640
SLOTS = ("boot",) + tuple(f"key{i}" for i in range(1, 9)) + ("left", "right", "press")
TARGETS = {"boot": (1, 0), "left": (3, 0), "right": (4, 0), "press": (5, 0),
           **{f"key{i}": (2, i) for i in range(1, 9)}}

STEPS = (7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88,
         97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724,
         796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026,
         4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500,
         20350, 22385, 24623, 27086, 29794, 32767)
DELTA = (-1, -1, -1, -1, 2, 4, 6, 8) * 2


class SoundError(ValueError):
    """A message for the user."""


def limit(slot):
    """Longest sound in samples."""
    return RATE * (8 if slot == "boot" else 2)


def _nibble(code, predictor, index):
    step = STEPS[index]
    diff = step >> 3
    if code & 4:
        diff += step
    if code & 2:
        diff += step >> 1
    if code & 1:
        diff += step >> 2
    predictor = max(-32768, predictor - diff) if code & 8 else min(32767, predictor + diff)
    return predictor, min(88, max(0, index + DELTA[code]))


def encode(samples):
    """int16 mono 48 kHz -> EIAD v1 (IMA ADPCM, one independent frame per 10 ms)."""
    data = np.asarray(samples, dtype="<i2").tolist()
    if not data:
        raise SoundError("这段声音是空的")
    frames = [data[i:i + FRAME] for i in range(0, len(data), FRAME)]
    out = [struct.pack("<4sBBIHHIH", b"EIAD", 1, 1, RATE, FRAME, len(frames), len(data), 20)]
    index = 0
    for frame in frames:
        predictor = frame[0]
        out.append(struct.pack("<HhBB", len(frame), predictor, index, 0))
        codes = []
        for sample in frame[1:]:
            step = STEPS[index]
            diff = sample - predictor
            code = 0
            if diff < 0:
                code, diff = 8, -diff
            if diff >= step:
                code |= 4
                diff -= step
            if diff >= step >> 1:
                code |= 2
                diff -= step >> 1
            if diff >= step >> 2:
                code |= 1
            predictor, index = _nibble(code, predictor, index)
            codes.append(code)
        if len(codes) % 2:
            codes.append(0)
        out.append(bytes(low | high << 4 for low, high in zip(codes[::2], codes[1::2])))
    return b"".join(out)


def decode(data):
    """What the keyboard will play, as int16 samples."""
    if len(data) < 20:
        raise ValueError("声音文件不完整")
    magic, version, channels, rate, size, count, total, header = struct.unpack_from("<4sBBIHHIH", data)
    if (magic, version, channels, rate, size, header) != (b"EIAD", 1, 1, RATE, FRAME, 20):
        raise ValueError("声音文件格式不对")
    out, at = [], 20
    for _ in range(count):
        n, predictor, index, zero = struct.unpack_from("<HhBB", data, at)
        body = data[at + 6:at + 6 + n // 2]
        if not 0 < n <= FRAME or index > 88 or zero or len(body) != n // 2:
            raise ValueError("声音文件不完整")
        out.append(predictor)
        for i in range(n - 1):
            predictor, index = _nibble(body[i >> 1] >> 4 if i & 1 else body[i >> 1] & 15, predictor, index)
            out.append(predictor)
        at += 6 + n // 2
    if at != len(data) or len(out) != total:
        raise ValueError("声音文件不完整")
    return np.array(out, dtype="<i2")


def bundle(sounds):
    """{slot: EIAD bytes} -> (manifest, payload). The same sound is stored once."""
    resources, order, mappings, payload = {}, [], [], b""
    for slot in SLOTS:
        data = sounds.get(slot)
        if not data:
            continue
        digest = hashlib.sha256(data).digest()
        if digest not in resources:
            frames, samples = struct.unpack_from("<HI", data, 12)
            resources[digest] = len(order)
            order.append(digest + struct.pack("<IIIHBB", len(payload), len(data), samples, frames, 1, 1))
            payload += data
        if struct.unpack_from("<I", data, 14)[0] > limit(slot):
            raise SoundError("这段声音太长了")
        mappings.append(struct.pack("<BBH", *TARGETS[slot], resources[digest]))
    if len(payload) > MAX_PAYLOAD:
        raise SoundError(f"这一套声音共 {len(payload) // 1024} KB，键盘最多存 {MAX_PAYLOAD // 1024} KB。剪短几段再写")
    body = b"".join(order) + b"".join(mappings)
    head = struct.pack("<4sHHIIHH12x", b"EISM", 1, 32, 32 + len(body), len(payload), len(order), len(mappings))
    return head + body, payload


def bundle_digest(manifest, payload):
    return hashlib.sha256(b"EASYINPUT-SND-V1" + struct.pack("<I", len(manifest)) + manifest
                          + struct.pack("<I", len(payload)) + payload).digest()


def plan(manifest, payload, base_generation, base_digest):
    crcs = [zlib.crc32(payload[i:i + BLOCK]) for i in range(0, len(payload), BLOCK)]
    data = (struct.pack("<4sHHQ32sIII32s32s", b"EIBP", 1, PLAN_BYTES, base_generation, base_digest, len(manifest),
                        len(payload), zlib.crc32(manifest), hashlib.sha256(manifest).digest(),
                        bundle_digest(manifest, payload))
            + struct.pack("<128I", *crcs, *[0] * (128 - len(crcs))))
    return data + struct.pack("<I", zlib.crc32(data))


# ---------- transfer ----------
CURRENT, BEGIN, DATA, QUERY, COMMIT, ABORT, RECOVER = 9, 2, 4, 5, 6, 7, 8
OK, BUSY, STALE, PINNED, PAUSED, RECOVERY = 0, 4, 6, 10, 13, 15
PROBLEMS = {
    1: "键盘不认识这次写入，请更新固件", 2: "键盘的固件版本不支持写声音", 3: "写入校验失败，请重写一次",
    BUSY: "键盘里有一份没写完的声音，占着位置。如果刚用过别的软件写声音，请在那边写完或取消，再回来写",
    5: "键盘还没准备好，请稍后再试", STALE: "键盘里的声音刚被别的软件改过，请重写一次", 7: "写入被打断，请重写一次",
    8: "声音没有传完整，请重写一次", 9: "键盘的声音存储读写失败", PINNED: "键盘正在放声音，请稍后再试",
    11: "键盘的声音存储已用尽次数", 12: "键盘里的声音存储状态冲突，已停止写入", 14: "键盘内部出错，请重新插拔后再试",
    RECOVERY: "键盘里上次没写完的声音无法清理"}


class _Restart(Exception):
    """The unit has to be sent again from its first fragment."""


class Refused(SoundError):
    def __init__(self, status):
        super().__init__(PROBLEMS.get(status, "键盘拒绝了这次写入"))
        self.status = status


class Transfer:
    """One request at a time over HID reports 0x14 (feature) and 0x15 (input)."""

    def __init__(self, dev, cancelled=lambda: False, patience=30, resend=0.6):
        self.dev, self.cancelled, self.patience, self.resend = dev, cancelled, patience, resend
        self.cookie, self.final, self.started = 0, None, time.monotonic()

    def check_cancel(self):
        if self.cancelled():
            raise SoundError("已取消，键盘里还是原来的声音")

    def frame(self, opcode, flags, request, cookie, offset, body):
        head = struct.pack("<3sBBBHIII", b"EIA", 1, opcode, flags, len(body), request, cookie, offset)
        crc = zlib.crc32(body, zlib.crc32(b"\0" * 4, zlib.crc32(head)))
        return b"\x14" + (head + struct.pack("<I", crc) + body).ljust(63, b"\0")

    def exchange(self, opcode, flags, request, cookie, offset, body=b"", ack=None):
        """Send one frame and return (status, cookie, offset, body). ``ack``: the
        offset the keyboard must have reached, so a late duplicate is ignored."""
        packet = self.frame(opcode, flags, request, cookie, offset, body)
        sent = 0
        deadline = time.monotonic() + self.patience
        while time.monotonic() < deadline:
            if self.dev.send_feature_report(packet) != 64:
                raise OSError("USB 写入未确认")
            sent += 1
            until = time.monotonic() + self.resend
            while time.monotonic() < until:
                reply = self.parse(bytes(self.dev.read(64, 50)), opcode, request)
                if not reply:
                    continue
                status, _, reached, data = reply
                if status == PAUSED:
                    # A key is held or the microphone is on: wait, then repeat.
                    self.check_cancel()
                    deadline = max(deadline, time.monotonic() + 5)
                    if time.monotonic() > self.started + 300:
                        raise SoundError("键盘一直在忙，松开按键、停止录音后再写")
                    time.sleep(0.05)
                    break
                # An earlier copy may be answered late. Progress replies name the
                # first missing byte; only the last fragment has a final reply.
                if status == OK and (reached < ack if ack is not None else self.final not in (None, len(data))):
                    continue
                if status == 1 and sent > 1 and opcode in (BEGIN, RECOVER, DATA):
                    raise _Restart  # the lost reply was the final one
                return reply
            else:
                if opcode in (BEGIN, RECOVER, DATA) and sent >= 8 and sent % 8 == 0:
                    raise _Restart
        raise TimeoutError("键盘没有回应")

    @staticmethod
    def parse(report, opcode, request):
        if len(report) != 64 or report[0] != 0x15 or report[1:5] != b"EIA\x01":
            return None
        op, flags, size, seen, cookie, offset, crc = struct.unpack_from("<BBHIIII", report, 5)
        body = report[25:25 + size]
        if op != opcode or seen != request or not flags & 1 or not 0 < size <= 39:
            return None
        if crc != zlib.crc32(body, zlib.crc32(b"\0" * 4, zlib.crc32(report[1:21]))):
            return None
        return body[0], cookie, offset, body

    def unit(self, opcode, data, base=0, cookie=0, region=0, final=38, sent=None):
        """Send one object in fragments; the last reply carries the result."""
        self.final = final
        request = secrets.randbits(32) or 1
        for _ in range(6):
            try:
                for at in range(0, len(data), 39):
                    part = data[at:at + 39]
                    last = at + len(part) == len(data)
                    flags = 4 | region | (8 if at == 0 else 0) | (16 if last else 0)
                    reply = self.exchange(opcode, flags, request, cookie, base + at, part,
                                          None if last else base + at + len(part))
                    if last or reply[0] != OK:
                        return reply
                    if sent:
                        sent(at + len(part))
            except _Restart:
                continue
        raise TimeoutError("键盘没有回应")

    def single(self, opcode, cookie=0):
        self.final = None
        return self.exchange(opcode, 0x1C, secrets.randbits(32) or 1, cookie, 0)

    def patiently(self, call, seconds=15, codes=(BUSY, PINNED)):
        end = time.monotonic() + seconds
        while True:
            reply = call()
            if reply[0] not in codes or time.monotonic() > end:
                return reply
            self.check_cancel()
            time.sleep(0.4)

    def current(self):
        """(generation, digest) of the set in the keyboard; (0, zeros) if there is none."""
        status, _, low, body = self.patiently(lambda: self.single(CURRENT))
        if status != OK:
            raise Refused(status)
        if len(body) != 38:
            raise ValueError("键盘的回答长度不对")
        if body[1] == 0xFF:
            return 0, b"\0" * 32
        return struct.unpack_from("<I", body, 2)[0] << 32 | low, body[6:38]

    def begin(self, data):
        reply = self.unit(BEGIN, data, final=36)
        if reply[0] == RECOVERY:
            cleaned = self.unit(RECOVER, data, final=36)
            if cleaned[0] != OK:
                return cleaned
            reply = self.unit(BEGIN, data, final=36)
        return reply

    def abort(self):
        if self.cookie:
            cookie, self.cookie = self.cookie, 0
            self.cancelled = lambda: False
            # A half-sent block has to time out (5 s) before the keyboard listens.
            return self.patiently(lambda: self.single(ABORT, cookie), 8, (BUSY, 7))[0] == OK
        return False

    def write(self, manifest, payload, progress=lambda done, total: None, journal=None):
        """Replace the keyboard's set. ``journal``: remembers an unfinished plan,
        because only its exact plan can release the space it holds."""
        self.started = time.monotonic()
        wanted = bundle_digest(manifest, payload)
        generation, digest = self.current()
        if digest == wanted:
            return wanted
        self.discard(journal, plan(manifest, payload, generation, digest))
        data = plan(manifest, payload, generation, digest)
        if journal:
            journal.write_bytes(data)
        reply = self.patiently(lambda: self.begin(data))
        if reply[0] != OK:
            raise Refused(reply[0])
        self.cookie = reply[1]
        try:
            total = len(manifest) + len(payload)
            state = self.single(QUERY, self.cookie)
            if state[0] != OK:
                raise Refused(state[0])
            done = 0
            if not state[3][1]:
                self.send(manifest, 0, 0, lambda n: progress(n, total))
            done = len(manifest)
            for number, at in enumerate(range(0, len(payload), BLOCK)):
                self.check_cancel()
                block = payload[at:at + BLOCK]
                if not state[3][22 + number // 8] >> number % 8 & 1:
                    self.send(block, at, 0x20, lambda n, d=done: progress(d + n, total))
                done += len(block)
                progress(done, total)
            reply = self.patiently(lambda: self.single(COMMIT, self.cookie))
            if reply[0] != OK:
                raise Refused(reply[0])
        except BaseException:
            try:
                if self.abort() and journal:
                    journal.unlink(missing_ok=True)
            except (OSError, ValueError):
                pass
            raise
        self.cookie = 0
        if self.current()[1] != wanted:
            raise SoundError("写完后回读不一致，请重写一次")
        if journal:
            journal.unlink(missing_ok=True)
        return wanted

    def send(self, data, base, region, sent):
        reply = self.unit(DATA, data, base, self.cookie, region, sent=sent)
        if reply[0] != OK:
            raise Refused(reply[0])

    def discard(self, journal, wanted):
        """Release an update that an earlier run could not finish."""
        try:
            old = journal.read_bytes() if journal else b""
        except OSError:
            return
        if len(old) != PLAN_BYTES or old == wanted:
            return
        reply = self.begin(old)
        if reply[0] == OK:
            self.cookie = reply[1]
            self.abort()
        journal.unlink(missing_ok=True)


# ---------- the set on this computer ----------
def factory_sound():
    here = Path(__file__).resolve().parent
    for path in (here / "sounds" / "waytoagi.eiad",
                 here.parent / "features" / "speaker_assets" / "assets" / "waytoagi.eiad"):
        if path.is_file():
            return path.read_bytes()
    raise SoundError("找不到出厂开机声，请重新安装 Studio")


class Kit:
    """Sounds chosen by the user. ``boot`` is "factory", "off" or a sound."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.journal = self.folder / "unfinished.plan"
        try:
            saved = json.loads((self.folder / "kit.json").read_text("utf-8"))
            slots = saved["slots"]
            self.slots = {k: dict(name=str(v["name"])[:80], ms=int(v["ms"])) for k, v in slots.items()
                          if k in SLOTS and self.path(k).is_file()}
            self.boot = saved["boot"] if saved["boot"] in ("factory", "off", "file") else "factory"
            self.written = saved.get("written") if isinstance(saved.get("written"), str) else None
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.slots, self.boot, self.written = {}, "factory", None
        if self.boot == "file" and "boot" not in self.slots:
            self.boot = "factory"

    def path(self, slot):
        return self.folder / f"{slot}.eiad"

    def save(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        temp = self.folder / "kit.tmp"
        temp.write_text(json.dumps(dict(slots=self.slots, boot=self.boot, written=self.written), ensure_ascii=False),
                        "utf-8")
        os.replace(temp, self.folder / "kit.json")

    def put(self, slot, name, pcm):
        """pcm: base64 int16 mono 48 kHz, already trimmed by the page."""
        if slot not in SLOTS:
            raise SoundError("未知的位置")
        try:
            raw = base64.b64decode(pcm, validate=True)
        except (ValueError, TypeError):
            raise SoundError("声音数据不完整") from None
        samples = np.frombuffer(raw[:len(raw) // 2 * 2], dtype="<i2")
        if not RATE // 100 <= len(samples) <= limit(slot):
            raise SoundError(f"长度要在 0.01–{limit(slot) // RATE} 秒之间")
        if not np.any(samples):
            raise SoundError("这一段是静音，换一段再剪")
        data = encode(samples)
        self.folder.mkdir(parents=True, exist_ok=True)
        temp = self.folder / f"{slot}.tmp"
        temp.write_bytes(data)
        os.replace(temp, self.path(slot))
        self.slots[slot] = dict(name=str(name or "声音")[:80], ms=round(len(samples) * 1000 / RATE))
        if slot == "boot":
            self.boot = "file"
        self.save()

    def clear(self, slot):
        if slot not in SLOTS:
            raise SoundError("未知的位置")
        self.slots.pop(slot, None)
        self.path(slot).unlink(missing_ok=True)
        if slot == "boot":
            self.boot = "off"
        self.save()

    def set_boot(self, mode):
        if mode not in ("factory", "off", "file") or mode == "file" and "boot" not in self.slots:
            raise SoundError("先选一段开机声")
        self.boot = mode
        self.save()

    def sound(self, slot):
        if slot == "boot" and self.boot != "file":
            return factory_sound() if self.boot == "factory" else None
        return self.path(slot).read_bytes() if slot in self.slots else None

    def sounds(self):
        return {slot: data for slot in SLOTS if (data := self.sound(slot))}

    def state(self):
        manifest, payload = b"", b""
        problem = None
        try:
            manifest, payload = bundle(self.sounds())
        except (OSError, ValueError) as exc:
            problem = str(exc) if isinstance(exc, SoundError) else "有一段声音读不出来，请重新选"
        used = len(payload) if payload else sum(p.stat().st_size for s in self.slots if (p := self.path(s)).is_file())
        digest = bundle_digest(manifest, payload).hex() if manifest else None
        return dict(slots=self.slots, boot=self.boot, used=used, max=MAX_PAYLOAD, problem=problem,
                    keys=any(s != "boot" for s in self.slots), written=self.written is not None,
                    pending=digest is None or digest != self.written)
