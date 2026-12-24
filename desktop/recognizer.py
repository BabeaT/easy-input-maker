"""Local PCM speech recognizer. No capture, playback or network access."""
from pathlib import Path
import os
import time
import wave
import threading
import numpy as np
import sherpa_onnx as so

def model_root():
    explicit_models = os.environ.get("BABEAT_MODEL_DIR")
    if explicit_models:
        return Path(explicit_models)
    configured = os.environ.get("BABEAT_DATA_DIR")
    if configured:
        return Path(configured) / "Models"
    if os.name == "nt":
        import ctypes

        folder = ctypes.create_unicode_buffer(32768)
        shell = ctypes.WinDLL("shell32")
        # CSIDL_LOCAL_APPDATA is independent of the launcher's environment.
        if shell.SHGetFolderPathW(None, 0x1C, None, 0, folder) == 0 and folder.value:
            return Path(folder.value) / "BabeaVoice" / "Models"
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "BabeaVoice" / "Models"


ROOT = model_root()
FINAL = ROOT / "sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09"
LIVE = ROOT / "sherpa-onnx-x-asr-160ms-streaming-zipformer-transducer-zh-en-punct-int8-2026-06-05"
RATE = 16000


class ModelError(RuntimeError):
    """Only public model labels and error categories may reach the UI."""


def _reason(error):
    if isinstance(error, FileNotFoundError): return "缺少 " + error.args[0]
    if isinstance(error, PermissionError): return "无读取权限"
    if isinstance(error, MemoryError): return "内存分配失败"
    if isinstance(error, OSError): return "系统错误 " + str(getattr(error,"winerror",None) or error.errno)
    return type(error).__name__


def _load(folder, files, factory):
    for name in files:
        path = folder / name
        try:
            size = path.stat().st_size
        except FileNotFoundError:
            raise FileNotFoundError(name) from None
        if not size:
            raise ValueError(f"{name} is empty")
    return factory()


LANGUAGES = ("auto", "zh", "en", "yue", "ja", "ko")


class Recognizer:
    def __init__(self, language="auto"):
        self.language = language if language in LANGUAGES else "auto"
        self.live = self.final = None
        issues = {}

        def load(attr, label, folder, files, factory):
            try:
                setattr(self, attr, _load(folder, files, factory))
            except Exception as exc:
                issues[attr] = label + " " + _reason(exc)

        # Load both models at the same time; native loading may overlap.
        jobs = [threading.Thread(target=load, args=("live", "实时预览", LIVE,
                    ("tokens.txt","encoder.int8.onnx","decoder.onnx","joiner.int8.onnx"), self.load_live)),
                threading.Thread(target=load, args=("final", "整句识别", FINAL,
                    ("tokens.txt","model.int8.onnx"), self.load_final))]
        for job in jobs: job.start()
        for job in jobs: job.join()
        self.notice = "，".join(issues[k] for k in ("live", "final") if k in issues)
        if self.live is None and self.final is None:
            raise ModelError("模型加载失败 · " + self.notice)
        if self.live is None:
            self.notice += "，停止后出文字"
        elif self.final is None:
            self.notice += "，使用实时结果"

    @staticmethod
    def load_live():
        return so.OnlineRecognizer.from_transducer(
            tokens=str(LIVE / "tokens.txt"), encoder=str(LIVE / "encoder.int8.onnx"),
            decoder=str(LIVE / "decoder.onnx"), joiner=str(LIVE / "joiner.int8.onnx"),
            num_threads=2)

    def load_final(self, language=None):
        return so.OfflineRecognizer.from_sense_voice(
            model=str(FINAL / "model.int8.onnx"), tokens=str(FINAL / "tokens.txt"),
            language=language or self.language, use_itn=True, num_threads=2)

    def set_language(self, language):
        """The language is fixed when the model loads, so load it again and
        swap. Recordings in progress keep the old one for the current piece."""
        if language not in LANGUAGES or language == self.language:
            return
        if self.final is not None:
            fresh = self.load_final(language)
            fresh.decode_stream(self._stream(fresh, np.zeros(RATE // 2, dtype=np.float32)))
            self.final = fresh
        self.language = language

    def compare(self, samples, languages):
        """[(language, text)] for one recording, one model in memory at a time."""
        from segmenter import transcribe_samples
        out = []
        for language in languages:
            model = self.final if language == self.language else self.load_final(language)

            class Once:
                @staticmethod
                def sentence(audio):
                    stream = Recognizer._stream(model, audio)
                    model.decode_stream(stream)
                    return stream.result.text.strip()
            out.append((language, transcribe_samples(Once, samples)))
        return out

    @staticmethod
    def _stream(model, samples):
        stream = model.create_stream()
        stream.accept_waveform(RATE, samples)
        return stream

    def warm(self):
        """Run one silent inference so the first real dictation is not slow."""
        silence = np.zeros(RATE // 2, dtype=np.float32)
        if self.live is not None:
            self.preview(self.live.create_stream(), silence)
        if self.final is not None:
            self.sentence(silence)

    def preview(self, stream, samples):
        stream.accept_waveform(RATE, samples)
        while self.live.is_ready(stream):
            self.live.decode_stream(stream)
        return self.live.get_result(stream).strip()

    def sentence(self, samples):
        if self.final is None:
            stream = self.live.create_stream()
            self.preview(stream, samples)
            stream.accept_waveform(RATE, np.zeros(RATE//2, dtype=np.float32))
            stream.input_finished()
            while self.live.is_ready(stream):
                self.live.decode_stream(stream)
            return self.live.get_result(stream).strip()
        model = self.final  # may be swapped by set_language()
        stream = self._stream(model, samples)
        model.decode_stream(stream)
        return stream.result.text.strip()


def read_pcm(path):
    with wave.open(str(path), "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("Expected 16 kHz mono PCM16 WAV")
        return np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").astype(np.float32) / 32768


if __name__ == "__main__":
    start = time.perf_counter()
    engine = Recognizer()
    print("load seconds", round(time.perf_counter() - start, 3))
    for name in ("zh.wav", "en.wav"):
        audio = read_pcm(next(FINAL.rglob(name)))
        stream = engine.live.create_stream()
        start = time.perf_counter()
        for i in range(0, len(audio), 1600):
            engine.preview(stream, audio[i:i+1600])
        engine.preview(stream, np.zeros(8000, dtype=np.float32))
        stream.input_finished()
        while engine.live.is_ready(stream):
            engine.live.decode_stream(stream)
        preview = engine.live.get_result(stream)
        mid = time.perf_counter()
        final = engine.sentence(audio)
        end = time.perf_counter()
        print(name, "duration", len(audio)/RATE, "preview", round(mid-start, 3),
              "final", round(end-mid, 3), "chars", len(preview), len(final))
        if not preview.strip() or not final:
            raise RuntimeError("Empty recognition result")
