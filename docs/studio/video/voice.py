"""Speak every line of story.py with edge-tts: open source, free, no key.

python voice.py OUT_DIR [VOICE]
The text is read by Microsoft's online voices, so this step needs the network;
only the narration is sent. Lines already spoken are kept.
"""
import asyncio, hashlib, re, subprocess, sys, wave
from pathlib import Path

RATE = 24000


def spoken(text): return re.sub(r"键 (\d)", lambda m: "一二三四五六七八"[int(m[1]) - 1] + "号键", text)  # 键 2 is easily misheard


class Reader:
    """Stands in for the player and only collects what is said."""
    def __init__(self): self.lines = []
    def say(self, text, voice="", **_): self.lines.append((text, spoken(voice or text)))
    def lesson(self, text, voice=""): self.say(text, voice)
    def __getattr__(self, name): return lambda *a, **k: None


def lines():
    import story
    r = Reader()
    for text, voice in story.OPEN: r.say(text, voice)
    for c in story.CHAPTERS: c(r)
    for text, voice in story.CLOSE: r.say(text, voice)
    return r.lines


def name(voice): return hashlib.sha1(voice.encode()).hexdigest()[:12]


def trim(x, rate):
    """Cut the quiet ends and bring the voice to one level."""
    import numpy as np
    x = np.asarray(x, dtype="float32").reshape(-1); n = int(rate * .01); level = np.sqrt(np.convolve(x ** 2, np.ones(n) / n, "same"))
    loud = np.flatnonzero(level > .012 * max(.1, np.abs(x).max()) * 3); a, b = max(0, loud[0] - int(.04 * rate)), min(len(x), loud[-1] + int(.12 * rate)); x = x[a:b].copy()
    voiced = level[a:b] > level.max() * .1; x *= .1 / np.sqrt(np.mean(x[voiced] ** 2)); f = int(.01 * rate); x[:f] *= np.linspace(0, 1, f); x[-f:] *= np.linspace(1, 0, f)
    return np.tanh(x * 1.1) / 1.1


async def speak(todo, out, speaker):
    import edge_tts, numpy as np
    at_once = asyncio.Semaphore(4)
    async def one(text, voice):
        async with at_once:
            for attempt in range(6):
                try: mp3 = b"".join([c["data"] async for c in edge_tts.Communicate(voice, speaker, rate="+4%").stream() if c["type"] == "audio"]); break
                except Exception:
                    if attempt == 5: raise
                    await asyncio.sleep(2 + attempt * 2)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", "-", "-f", "s16le", "-ac", "1", "-ar", str(RATE), "-"], input=mp3, capture_output=True, check=True).stdout
        x = trim(np.frombuffer(raw, "<i2") / 32768, RATE)
        with wave.open(str(out / (name(voice) + ".wav")), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes((x * 32767).astype("<i2").tobytes())
        print(f"{len(x) / RATE:5.1f} s  {text}", flush=True)
    await asyncio.gather(*(one(*x) for x in todo))


if __name__ == "__main__":
    out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
    todo = [(t, v) for t, v in lines() if not (out / (name(v) + ".wav")).exists()]; print(len(lines()), "lines,", len(todo), "to speak", flush=True)
    asyncio.run(speak(todo, out, sys.argv[2] if len(sys.argv) > 2 else "zh-CN-XiaoxiaoNeural"))
