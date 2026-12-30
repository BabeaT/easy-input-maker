"""Local PCM speech recognizer. No capture, playback or network access."""
import time
import wave
import threading
import numpy as np
import sherpa_onnx as so
import places
import prepare

ROOT = places.model_root()
FINAL, LIVE = ROOT / prepare.FINAL, ROOT / prepare.LIVE  # where they belong; see find()
RATE = 16000


def elsewhere():
    """Other folders on this computer that may hold the models."""
    return [folder / "Models" for folder, _ in places.homes() if folder / "Models" != ROOT]


def find(name):
    """A model is used where it is; services.py then copies it to ROOT."""
    return prepare.find(name, ROOT, elsewhere())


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
        self.live_dir, self.final_dir = find(prepare.LIVE), find(prepare.FINAL)
        issues = {}

        def load(attr, label, folder, files, factory):
            try:
                setattr(self, attr, _load(folder, files, factory))
            except Exception as exc:
                issues[attr] = label + " " + _reason(exc)

        # Load both models at the same time; native loading may overlap.
        jobs = [threading.Thread(target=load, args=("live", "实时预览", self.live_dir,
                    ("tokens.txt","encoder.int8.onnx","decoder.onnx","joiner.int8.onnx"), self.load_live)),
                threading.Thread(target=load, args=("final", "整句识别", self.final_dir,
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

    def load_live(self):
        folder = self.live_dir
        return so.OnlineRecognizer.from_transducer(
            tokens=str(folder / "tokens.txt"), encoder=str(folder / "encoder.int8.onnx"),
            decoder=str(folder / "decoder.onnx"), joiner=str(folder / "joiner.int8.onnx"),
            num_threads=2)

    def load_final(self, language=None):
        return so.OfflineRecognizer.from_sense_voice(
            model=str(self.final_dir / "model.int8.onnx"), tokens=str(self.final_dir / "tokens.txt"),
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
