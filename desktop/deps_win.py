"""Windows implementations of everything services.Studio touches."""
import sys
import wave
from pathlib import Path

import numpy as np

import audio_engine as audio
import ble_link
import flows
import inserter
import keyboard_link as board
import mic_watch
import padmap
import voice_core as core
import wireless
from recognizer import ModelError, Recognizer

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "BabeaT Studio"


class WinDeps:
    def __init__(self, on_link=None):
        self.link = ble_link.Link(on_link)

    # ---------- engine / errors ----------
    def recognizer(self, language="auto"):
        return Recognizer(language)

    def message(self, exc, fallback):
        from services import StudioError
        if isinstance(exc, (StudioError, wireless.AudioError, ModelError)):
            return str(exc)
        if isinstance(exc, ValueError) and str(exc) and not str(exc).isascii():
            return str(exc)  # our own Chinese validation messages
        return fallback

    # ---------- audio ----------
    def capture(self, name, stop, options, meter, **kwargs):
        return audio.capture(name, stop, dict(options, link=self.link), meter, **kwargs)

    def is_wireless(self, source):
        return source == wireless.SOURCE

    def devices(self):
        devs = audio.wasapi_devices()
        mics = [d["name"] for _, d in devs if d["max_input_channels"] and "cable output" not in d["name"].lower()]
        mics.append(wireless.SOURCE)
        cables = [d["name"] for _, d in devs
                  if d["max_output_channels"] and d["name"].lower().startswith("cable input (vb-audio")]
        return dict(mics=mics, cables=cables)

    def default_source(self, from_pad=False):
        """EasyInput over USB, else over Bluetooth when the keyboard is known
        to be awake, else the Windows default microphone."""
        usb = audio.usb_microphone()
        if usb:
            return usb
        if from_pad or self.link.ready:
            return wireless.SOURCE
        return audio.default_microphone() or wireless.SOURCE

    def usb_microphone(self):
        return audio.usb_microphone()

    def rescan(self):
        """See microphones plugged in or out since the last look. False: busy."""
        return audio.rescan()

    def default_cable(self):
        cables = self.devices()["cables"]
        return cables[0] if len(cables) == 1 else ""

    def cable_users(self, cable):
        """Names of the programs listening to the virtual cable right now."""
        pids = mic_watch.users(mic_watch.output_name(cable)) or []
        return sorted({inserter._process_facts(pid)[0].removesuffix(".exe") or "?" for pid in pids})

    # ---------- desktop ----------
    def foreground(self):
        return inserter.foreground()

    def label(self, target):
        return inserter.label(target)

    def insert(self, text, target, mode, enter):
        return inserter.insert(text, target, mode, enter)

    def enter(self, target):
        return inserter.press_enter(target)

    def place(self, target):
        """Centre of a window in screen pixels, or None."""
        import win32gui
        try:
            left, top, right, bottom = win32gui.GetWindowRect(target["hwnd"])
        except Exception:
            return None
        return ((left + right) // 2, (top + bottom) // 2) if left > -30000 else None  # not minimised

    def blocked(self, target):
        return inserter.blocked(target)

    def replace_last(self, text, target, mode):
        return inserter.replace_last(text, target, mode)

    def scroll(self, step, horizontal):
        inserter.scroll(step, horizontal)

    def copy_selection(self, target=None):
        return inserter.copy_selection(exe=(target or {}).get("exe", ""))

    def documents(self):
        from win32com.shell import shell, shellcon
        return Path(shell.SHGetFolderPath(0, shellcon.CSIDL_PERSONAL, None, 0))

    def reveal(self, path):
        import subprocess
        subprocess.Popen(["explorer", "/select,", str(path)])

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

    def light(self, payload):
        usb = board.usb_keyboards()
        if len(usb) == 1:
            board.set_light(usb[0]["path"], payload)
        else:
            self.link.show_light(payload)

    def battery(self, path=None):
        """Percent or None. ``path``: USB keyboard, otherwise Bluetooth."""
        return board.read_battery(path) if path else board.battery(self.link.read_status())

    def link_trace(self, path):
        return board.read_trace(path)

    def keep_link(self, on):
        self.link.set_keep(on)

    def link_state(self):
        return self.link.state

    def close(self):
        self.link.close()

    def decode_keys(self, data):
        _, keys = board.configuration(data)
        return [dict(index=i, **padmap.decode(keys[name]["press"])) for i, name in enumerate(board.KEY_NAMES)]

    def decode_knob(self, data):
        doc, _ = board.configuration(data)
        return padmap.decode_knob(doc["profiles"][0]["encoder"])

    def decode_sleep(self, data):
        doc, _ = board.configuration(data)
        minutes = doc.get("idle_sleep_minutes", 30)
        return minutes if type(minutes) is int and (minutes == 0 or 5 <= minutes <= 240) else 30

    def kb_studio_firmware(self, path):
        """Whether the keyboard has our firmware; raises if it does not answer."""
        return board.studio_firmware(board.snapshot(path).get("firmware"))

    def kb_sounds(self, path, manifest, payload, progress, journal, cancelled):
        return board.write_sounds(path, manifest, payload, progress, journal, cancelled)

    def kb_export(self, path):
        return board.export_config(path)

    def kb_backup(self, data):
        board.backup(data, core.DATA / "Backups" / "Keymap")

    def kb_sync(self, path, baseline, edits):
        original, platform, factory = baseline
        return board.sync_keys(path, original, edits, core.DATA / "Backups" / "Keymap", platform, factory)

    def kb_patch(self, data, edits):
        return board.patch_keys(data, edits)

    def kb_write(self, path, baseline, data):
        """Write a complete configuration. ``baseline``: what must be there now.
        Kept apart from the backups of the user's own changes."""
        return board.write_verified(path, baseline, data, core.DATA / "Backups" / "PlayMode")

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
