"""娱乐模式: what is stored on this computer, and the keyboard's temporary keys.

The page owns the meaning of the setup (kit, pads, effects); this module only
keeps it. The keyboard has one key map, so play mode writes its own and puts
the user's back. ``keymap.json`` exists exactly while the user's map is not in
the keyboard, which also covers a crash or a pulled cable."""
import base64
import json
import os
import secrets
import struct
import threading
from datetime import datetime
from pathlib import Path

RATE = 48000
MAX_SECONDS = 30
MAX_SAMPLES = 64
# One function key per control, all distinct from what programs use. Without USB
# the firmware opens the microphone on a *key* sending F13-F15, so no pad may
# use those; turning the knob does not do that.
PADS = {i: {"hotkey": f"F{16 + i}"} for i in range(8)}
KNOB = dict(left={"hotkey": "F13"}, right={"hotkey": "F14"}, press={"hotkey": "F24"}, mode="keys")
KEYS = {0x7F + i: f"pad{i}" for i in range(8)} | {0x7C: "fx_down", 0x7D: "fx_up", 0x87: "fx_next"}


class BeatsError(ValueError):
    """A message for the user."""


def _replace(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    with temp.open("wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    os.replace(temp, path)


def _load(path):
    try:
        data = json.loads(path.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class WavOut:
    """A 16-bit stereo file written while it is being played. The header is
    kept correct, so the file is usable even if the program stops half way."""
    MAX_BYTES = 48000 * 4 * 60 * 30

    def __init__(self, folder, rate):
        if rate not in range(8000, 192001):
            raise BeatsError("采样率不对，没法存 WAV")
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        name, n = f"Beats {datetime.now():%Y-%m-%d %H%M%S}", 1
        while True:
            self.path = folder / (name + (f" ({n})" if n > 1 else "") + ".wav")
            try:
                self.file = self.path.open("xb")
                break
            except FileExistsError:
                n += 1
        self.id, self.rate, self.size = secrets.token_hex(6), rate, 0
        self.lock = threading.Lock()
        self._header()

    def _header(self):
        self.file.seek(0)
        self.file.write(struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + self.size, b"WAVE", b"fmt ", 16, 1, 2,
                                    self.rate, self.rate * 4, 4, 16, b"data", self.size))
        self.file.seek(0, os.SEEK_END)

    def add(self, pcm):
        try:
            raw = base64.b64decode(pcm, validate=True)
        except (ValueError, TypeError):
            raise BeatsError("声音数据不完整") from None
        with self.lock:
            if len(raw) % 4 or self.size + len(raw) > self.MAX_BYTES:
                raise BeatsError("录满半小时了，先停下保存")
            self.file.write(raw)
            self.size += len(raw)
            self._header()

    def close(self):
        """The path, or None when nothing was recorded."""
        with self.lock:
            self.file.close()
            if self.size:
                return self.path
            self.path.unlink(missing_ok=True)
            return None


class Store:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.samples = {k: dict(name=str(v.get("name", ""))[:80], ms=int(v.get("ms", 0)))
                        for k, v in _load(self.folder / "samples.json").items()
                        if isinstance(v, dict) and k.isalnum() and (self.folder / f"{k}.pcm").is_file()}

    def state(self):
        return dict(setup=_load(self.folder / "setup.json") or None, samples=self.samples)

    def save(self, setup):
        data = json.dumps(setup, ensure_ascii=False).encode("utf-8")
        if not isinstance(setup, dict) or len(data) > 200_000:
            raise BeatsError("娱乐模式的配置存不下")
        _replace(self.folder / "setup.json", data)

    def _index(self):
        _replace(self.folder / "samples.json", json.dumps(self.samples, ensure_ascii=False).encode("utf-8"))

    def add(self, name, pcm):
        """pcm: base64 int16 mono 48 kHz. Returns the new sample's id."""
        try:
            raw = base64.b64decode(pcm, validate=True)
        except (ValueError, TypeError):
            raise BeatsError("声音数据不完整") from None
        if len(raw) % 2 or not RATE // 100 <= len(raw) // 2 <= RATE * MAX_SECONDS:
            raise BeatsError(f"长度要在 0.01–{MAX_SECONDS} 秒之间")
        if len(self.samples) >= MAX_SAMPLES:
            raise BeatsError(f"最多放 {MAX_SAMPLES} 个自己的声音，先删几个")
        key = secrets.token_hex(6)
        _replace(self.folder / f"{key}.pcm", raw)
        self.samples[key] = dict(name=str(name or "声音")[:80], ms=round(len(raw) / 2 * 1000 / RATE))
        self._index()
        return key

    def _known(self, key):
        if key not in self.samples:
            raise BeatsError("这个声音已经不在了")
        return self.folder / f"{key}.pcm"

    def read(self, key):
        return base64.b64encode(self._known(key).read_bytes()).decode("ascii")

    def remove(self, key):
        path = self._known(key)
        del self.samples[key]
        self._index()
        path.unlink(missing_ok=True)

    # ---------- the user's key map while the keyboard has ours ----------
    @property
    def _borrowed(self):
        return self.folder / "keymap.json"

    def borrow(self, original, ours):
        _replace(self._borrowed, json.dumps({"original": base64.b64encode(original).decode("ascii"),
                                             "ours": base64.b64encode(ours).decode("ascii")}).encode("ascii"))

    def borrowed(self):
        """(the user's map, ours) or None."""
        data = _load(self._borrowed)
        try:
            return base64.b64decode(data["original"], validate=True), base64.b64decode(data["ours"], validate=True)
        except (KeyError, ValueError, TypeError):
            return None

    def returned(self):
        self._borrowed.unlink(missing_ok=True)
