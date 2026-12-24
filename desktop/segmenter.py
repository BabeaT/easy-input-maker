"""Cut long speech at pauses and recognize each piece while the user talks.

The sentence model takes a bounded window. Cutting on a clock can split a word
in half, so cuts are made in quiet moments, and each piece is recognized in the
background as soon as it is complete. When the user stops, only the last piece
is still outstanding.
"""
import re
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from marks import tidy

RATE = 16000
FRAME = RATE // 50        # 20 ms analysis frames
MIN_S = 6.0               # below this a pause does not end a piece
PAUSE_S = 0.6             # normal pause that ends a piece
LONG_S = 15.0             # after this a short breath is enough
BREATH_S = 0.26
MAX_S = 28.0              # hard limit: cut at the quietest recent moment
EDGE_S = 0.3              # the sentence model drops a word that starts at once
PREVIEW_S = 120           # finished recordings up to this length also get a preview
SHORT_PAUSE_S = 1.0       # shorter pauses do not end a sentence


def frame_levels(samples):
    n = len(samples) // FRAME
    if not n:
        return np.zeros(0)
    x = np.asarray(samples[:n * FRAME], dtype=np.float64).reshape(n, FRAME)
    return np.sqrt((x * x).mean(axis=1))


class Level:
    """Tracks what "quiet" means for this microphone and room."""

    def __init__(self):
        self.recent = deque(maxlen=20 * 50)  # 20 s

    def add(self, levels):
        self.recent.extend(levels)

    def threshold(self):
        if not self.recent:
            return 0.003
        values = np.fromiter(self.recent, dtype=np.float64)
        floor, loud = np.percentile(values, (4, 90))
        if loud < 3 * max(floor, 1e-5):
            return 0.003  # steady sound: only near-silence counts as a pause
        # One third of the way from the room to the voice, on a log scale.
        return max(0.003, floor * (loud / max(floor, 1e-5)) ** 0.33)


class Segmenter:
    """feed(chunk) -> list of finished pieces; flush() -> the rest or None."""

    def __init__(self):
        self.parts = []
        self.size = 0
        self.level = Level()
        self.quiet = 0.0
        self.spoken = False

    def feed(self, chunk):
        chunk = np.asarray(chunk, dtype=np.float32)
        self.parts.append(chunk)
        self.size += len(chunk)
        levels = frame_levels(chunk)
        self.level.add(levels)
        limit = self.level.threshold()
        for v in levels:
            if v <= limit:
                self.quiet += FRAME / RATE
            else:
                self.quiet = 0.0
                self.spoken = True
        seconds = self.size / RATE
        if ((seconds >= MIN_S and self.quiet >= PAUSE_S)
                or (seconds >= LONG_S and self.quiet >= BREATH_S)):
            # Cut in the middle of the pause so both sides keep a little room.
            return [self._cut(self.size - int(self.quiet * RATE / 2))]
        if seconds >= MAX_S:
            return [self._cut(self._quietest())]
        return []

    def _quietest(self):
        audio = np.concatenate(self.parts)
        start = len(audio) - 10 * RATE
        levels = frame_levels(audio[start:])
        window = 5  # 100 ms
        smooth = np.convolve(levels, np.ones(window) / window, mode="valid")
        return start + (int(np.argmin(smooth)) + window // 2) * FRAME

    def _cut(self, at):
        audio = np.concatenate(self.parts)
        head, tail = audio[:at], audio[at:]
        self.parts = [tail] if len(tail) else []
        self.size = len(tail)
        self.quiet = min(self.quiet, len(tail) / RATE)
        return head

    def flush(self):
        if not self.size:
            return None
        audio = np.concatenate(self.parts)
        self.parts, self.size, self.quiet = [], 0, 0.0
        return audio


def edge_silence(samples, limit, tail):
    levels = frame_levels(samples)
    if tail:
        levels = levels[::-1]
    loud = np.nonzero(levels > limit)[0]
    return (int(loud[0]) if len(loud) else len(levels)) * FRAME / RATE


def join_pieces(pieces):
    """pieces: [(text, silence_before_s)]. A short breath is not a full stop."""
    out = ""
    for text, gap in pieces:
        text = text.strip()
        if not text:
            continue
        if out:
            if out[-1].isalnum():  # no mark between two pieces: the pause tells which
                english = out[-1].isascii() and text[0].isascii()
                out += (", " if english else "，") if gap < SHORT_PAUSE_S else (". " if english else "。")
            elif gap < SHORT_PAUSE_S and out.endswith("。"):
                out = out[:-1] + "，"
            if re.search(r"[A-Za-z0-9.,!?;:]$", out) and re.match(r"[A-Za-z0-9]", text):
                out += " "
        out += text
    return out


def sentence(engine, audio, preview=""):
    room = np.zeros(int(EDGE_S * RATE), dtype=np.float32)
    return tidy(engine.sentence(np.concatenate((room, audio, room))), preview)


def transcribe(engine, chunks, update, on_piece=None):
    """Recognize a chunk iterator. ``on_piece(text_so_far)`` runs whenever a
    finished piece can be saved, so a crash loses at most the current piece."""
    seg = Segmenter()
    pieces = []  # dict(future, partial, gap)
    partial = ""
    stream = engine.live.create_stream() if engine.live is not None else None
    tail_gap = 0.0

    def text_of(p, wait):
        if not wait and not p["future"].done():
            return p["partial"]
        try:
            return p["future"].result() or p["partial"]
        except Exception:
            if p["partial"]:
                return p["partial"]
            raise

    def joined(wait=False):
        return join_pieces([(text_of(p, wait), p["gap"]) for p in pieces])

    saved = 0
    with ThreadPoolExecutor(1, thread_name_prefix="studio-asr") as pool:
        def submit(audio, live_text):
            nonlocal tail_gap
            limit = seg.level.threshold()
            gap = tail_gap + edge_silence(audio, limit, tail=False)
            tail_gap = edge_silence(audio, limit, tail=True)
            pieces.append(dict(future=pool.submit(sentence, engine, audio, live_text), partial=live_text, gap=gap))

        for chunk in chunks:
            if stream is not None:
                partial = engine.preview(stream, chunk)
                update(join_pieces([(joined(), 9.0), (partial, 9.0)]))
            for audio in seg.feed(chunk):
                submit(audio, partial)
                partial = ""
                if stream is not None:
                    stream = engine.live.create_stream()
            done = sum(1 for p in pieces if p["future"].done())
            if done > saved:
                saved = done
                text = joined()
                if stream is None:
                    update(text)
                if on_piece:
                    on_piece(text)
        rest = seg.flush()
        # The models invent words for pure silence after the last sentence.
        if rest is not None and (partial or not pieces or
                                 (frame_levels(rest) > seg.level.threshold()).any()):
            submit(rest, partial)
        return joined(wait=True).strip()


def transcribe_samples(engine, samples):
    """Recognize a complete recording of any length."""
    if getattr(engine, "live", None) is None or len(samples) > PREVIEW_S * RATE:
        class Final:  # the preview is slow, and pauses still give the main marks
            live = None
            sentence = staticmethod(engine.sentence)
        engine = Final
    step = RATE // 10
    return transcribe(engine, (samples[i:i + step] for i in range(0, len(samples), step)), lambda _t: None)
