"""Windows implementations of everything services.Studio touches."""
import sys
import wave
from pathlib import Path

import numpy as np

import audio_engine as audio
import flows
import inserter
import keyboard_link as board
import padmap
import voice_core as core
import wireless
from recognizer import ModelError, Recognizer

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "BabeaT Studio"


class WinDeps:
    # ---------- engine / errors ----------
    def recognizer(self):
        return Recognizer()

    def message(self, exc, fallback):
        from services import StudioError
        if isinstance(exc, (StudioError, wireless.AudioError, ModelError)):
            return str(exc)
        if isinstance(exc, ValueError) and str(exc) and not str(exc).isascii():
            return str(exc)  # our own Chinese validation messages
        return fallback

    # ---------- audio ----------
    def capture(self, *args, **kwargs):
        return audio.capture(*args, **kwargs)

    def devices(self):
        devs = audio.wasapi_devices()
        mics = [d["name"] for _, d in devs if d["max_input_channels"] and "cable output" not in d["name"].lower()]
        mics.append(wireless.SOURCE)
        cables = [d["name"] for _, d in devs
                  if d["max_output_channels"] and d["name"].lower().startswith("cable input (vb-audio")]
        return dict(mics=mics, cables=cables)

    def default_source(self):
        mics = self.devices()["mics"]
        usb = [m for m in mics if "EasyInput AI Microphone" in m]
        return usb[0] if len(usb) == 1 else wireless.SOURCE

    def default_cable(self):
        cables = self.devices()["cables"]
        return cables[0] if len(cables) == 1 else ""

    # ---------- desktop ----------
    def foreground(self):
        return inserter.foreground()

    def label(self, target):
        return inserter.label(target)

    def insert(self, text, target, mode, enter):
        return inserter.insert(text, target, mode, enter)

    def copy_selection(self):
        return inserter.copy_selection()

    def set_clipboard(self, text):
        inserter.set_text(text, private=False)

    def cue(self, name):
        try:
            import winsound
            winsound.PlaySound(str(_cue_file(name)), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
        except Exception:
            pass

    def play(self, path):
        import winsound
        winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

    def stop_play(self):
        import winsound
        winsound.PlaySound(None, 0)

    def set_autostart(self, on):
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if on:
                exe = Path(sys.executable)
                pythonw = exe.with_name("pythonw.exe") if exe.name.lower() == "python.exe" else exe
                script = Path(__file__).with_name("studio_app.py")
                command = f'"{exe}" --tray' if getattr(sys, "frozen", False) else f'"{pythonw}" "{script}" --tray'
                winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command)
            else:
                try:
                    winreg.DeleteValue(key, RUN_NAME)
                except FileNotFoundError:
                    pass

    # ---------- AI ----------
    def read_key(self, url):
        return flows.read_key(url)

    def write_key(self, url, secret):
        flows.write_key(url, secret)

    def stream_chat(self, url, key, model, prompt, on_delta=None):
        return flows.stream_chat(url, key, model, prompt, on_delta=on_delta)

    # ---------- keyboard ----------
    def usb_keyboards(self):
        return board.usb_keyboards()

    def decode_keys(self, data):
        _, keys = board.configuration(data)
        return [dict(index=i, **padmap.decode(keys[name]["press"])) for i, name in enumerate(board.KEY_NAMES)]

    def kb_export(self, path):
        return board.export_config(path)

    def kb_backup(self, data):
        board.backup(data, core.DATA / "Backups" / "Keymap")

    def kb_sync(self, path, baseline, edits):
        original, platform, factory = baseline
        return board.sync_keys(path, original, edits, core.DATA / "Backups" / "Keymap", platform, factory)

    def kb_platform(self, path, baseline, target):
        return board.set_platform(path, baseline, target, core.DATA / "Backups" / "Keymap")


def _synth(name, rate=22050):
    t = np.arange(int(rate * 0.16)) / rate
    if name == "kick":
        freq = 55 + 110 * np.exp(-t * 30)
        wave_ = np.sin(2 * np.pi * np.cumsum(freq) / rate) * np.exp(-t * 18)
    else:
        rng = np.random.default_rng(7)
        wave_ = (rng.uniform(-1, 1, len(t)) * 0.7 + 0.3 * np.sin(2 * np.pi * 190 * t)) * np.exp(-t * 28)
    return (np.clip(wave_ * 0.35, -1, 1) * 32767).astype("<i2").tobytes()


def _cue_file(name):
    folder = core.DATA / "Sounds"
    path = folder / f"{name}.wav"
    if not path.is_file():
        folder.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(_synth(name))
    return path
