"""How high the recording bars stand. No Qt, so it can be tested.

A voice at the keyboard's microphone peaks at a few percent of full scale. On a
linear scale that is one pixel, so the bars work in decibels, the way loudness
is heard, and find the talker's own level.
"""
import math

QUIET_DB = -45.0        # room noise; below this nothing moves
RANGE_DB = 30.0         # from the loudest recent sound down to flat
TOP_DB = (-30.0, -8.0)  # what counts as loud: at least, at most
STALE_S = 0.3           # no sound for this long: let the bars fall


class Meter:
    def __init__(self, bars=18):
        self.bars = bars
        self.reset()

    def reset(self):
        self.top = TOP_DB[0]
        self.now = 0.0
        self.peak = None     # loudest since the last step; sound may come in bursts
        self.target = 0.0
        self.heard = None
        self.trail = [0.0] * (self.bars // 2 + 1)

    def feed(self, peak, at):
        self.peak = max(self.peak or 0.0, abs(float(peak)))
        self.heard = at

    def step(self, at):
        """One picture (about 30 a second) -> bar heights 0-1. Sound starts in
        the middle and runs outwards."""
        if self.peak is not None:
            db = 20 * math.log10(max(self.peak, 1e-6))
            self.top = min(TOP_DB[1], max(TOP_DB[0], db, self.top - 0.15))
            floor = max(QUIET_DB, self.top - RANGE_DB)
            self.target = min(1.0, max(0.0, (db - floor) / (self.top - floor)))
            self.peak = None
        elif self.heard is None or at - self.heard > STALE_S:
            self.target = 0.0
        # Up quickly, down slowly, like a voice.
        self.now += (self.target - self.now) * (0.5 if self.target > self.now else 0.16)
        self.trail = [self.now] + self.trail[:-1]
        middle = (self.bars - 1) / 2
        out = []
        for i in range(self.bars):
            away = abs(i - middle)
            shape = 1 - 0.5 * (away / middle) ** 2
            # A slow, different sway per bar keeps a held vowel from looking frozen.
            sway = 0.8 + 0.2 * math.sin(at * (5.1 + 0.7 * (i % 5)) + i * 1.7)
            out.append(self.trail[int(away)] * shape * sway)
        return out
