"""Local PCM speech recognizer. No capture, playback or network access."""
from pathlib import Path
import os
import time
import wave
import threading
import numpy as np
import sherpa_onnx as so

ROOT = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share") / "BabeaVoice" / "Models"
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
        if not path.is_file() or not path.stat().st_size:
            raise FileNotFoundError(name)
    return factory()


class Recognizer:
    def __init__(self):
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

    @staticmethod
    def load_final():
        return so.OfflineRecognizer.from_sense_voice(
            model=str(FINAL / "model.int8.onnx"), tokens=str(FINAL / "tokens.txt"),
            language="auto", use_itn=True, num_threads=2)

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
        stream = self.final.create_stream()
        stream.accept_waveform(RATE, samples)
        self.final.decode_stream(stream)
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
