"""TAPES 往日: local history of dictations.

Text stays until the user deletes it. Audio (16 kHz mono PCM16 WAV) is kept
only for ``audio_hours`` (default 24 h) and then removed from disk.
Everything lives under the local data folder and never leaves the computer.
"""
import sqlite3
import struct
import threading
import time
import wave
from datetime import date, datetime, timedelta
from pathlib import Path

RATE = 16000
SCHEMA = """
CREATE TABLE IF NOT EXISTS entries(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts REAL NOT NULL,
  day TEXT NOT NULL,
  app TEXT NOT NULL DEFAULT '',
  duration REAL NOT NULL DEFAULT 0,
  flow TEXT NOT NULL DEFAULT 'raw',
  raw TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'done',
  latency_ms INTEGER,
  audio TEXT
);
CREATE INDEX IF NOT EXISTS entries_day ON entries(day);
"""


def wav_header(data_bytes):
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + data_bytes, b"WAVE", b"fmt ", 16, 1, 1,
                       RATE, RATE * 2, 2, 16, b"data", data_bytes)


def remove(path):
    """Windows refuses to delete a file that is playing or being scanned. It
    is then an orphan, and purge_audio() removes it later."""
    try:
        path.unlink(missing_ok=True)
        return True
    except OSError:
        return False


class Recording:
    """A dictation that is being written to disk while the user talks."""

    def __init__(self, history, entry_id, path):
        self.history, self.id, self.path = history, entry_id, path
        self.file = open(path, "wb")
        self.file.write(wav_header(0))
        self.bytes = 0
        self.flushed = time.monotonic()

    @property
    def seconds(self):
        return self.bytes / 2 / RATE

    def write(self, pcm):
        if self.file.closed:
            return
        self.file.write(pcm)
        self.bytes += len(pcm)
        if time.monotonic() - self.flushed > 1:
            self.file.flush()  # reaches the OS, so it survives a crash of this program
            self.flushed = time.monotonic()

    def close(self):
        if not self.file.closed:
            self.file.seek(0)
            self.file.write(wav_header(self.bytes))
            self.file.close()

    def checkpoint(self, raw):
        self.history.update_raw(self.id, raw)

    def finish(self, **fields):
        """fields: raw, text, status, flow, latency_ms"""
        self.close()
        self.history.finish(self.id, duration=self.seconds, **fields)
        return self.id

    def discard(self):
        self.close()
        self.history.delete(self.id)


class History:
    def __init__(self, root, audio_hours=24):
        self.root = Path(root)
        self.audio_dir = self.root / "History" / "audio"
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        self.audio_hours = audio_hours
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(self.root / "history.db"), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.executescript(SCHEMA)
            self.db.commit()
        self.recovered = self.recover()

    def close(self):
        with self.lock:
            self.db.close()

    def add(self, *, app="", duration=0.0, flow="raw", raw="", text="", status="done",
            latency_ms=None, pcm=None, ts=None):
        ts = time.time() if ts is None else ts
        day = datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO entries(ts,day,app,duration,flow,raw,text,status,latency_ms) VALUES(?,?,?,?,?,?,?,?,?)",
                (ts, day, app[:80], float(duration), flow, raw, text, status, latency_ms))
            entry_id = cur.lastrowid
            if pcm:
                name = f"{entry_id}.wav"
                with wave.open(str(self.audio_dir / name), "wb") as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(RATE)
                    w.writeframes(pcm)
                self.db.execute("UPDATE entries SET audio=? WHERE id=?", (name, entry_id))
            self.db.commit()
        return entry_id

    def begin(self, *, app="", flow="raw"):
        entry_id = self.add(app=app, flow=flow, status="recording")
        name = f"{entry_id}.wav"
        rec = Recording(self, entry_id, self.audio_dir / name)
        with self.lock:
            self.db.execute("UPDATE entries SET audio=? WHERE id=?", (name, entry_id))
            self.db.commit()
        return rec

    def finish(self, entry_id, *, duration, raw="", text="", status="done", flow="raw", latency_ms=None):
        with self.lock:
            self.db.execute("UPDATE entries SET duration=?, raw=?, text=?, status=?, flow=?, latency_ms=? WHERE id=?",
                            (float(duration), raw, text, status, flow, latency_ms, entry_id))
            self.db.commit()

    def recover(self):
        """Repair recordings left open by a crash or power loss. Only one
        Studio runs per user, so any open recording at startup is abandoned."""
        with self.lock:
            rows = self.db.execute("SELECT id, raw, audio FROM entries WHERE status='recording'").fetchall()
        saved = []
        for r in rows:
            path = self.audio_dir / (r["audio"] or "missing")
            size = path.stat().st_size - 44 if path.is_file() else 0
            size -= size % 2
            if size < RATE and not r["raw"]:  # under half a second: nothing to save
                self.delete(r["id"])
                continue
            if size > 0:
                try:
                    with open(path, "r+b") as f:
                        f.write(wav_header(size))
                except OSError:
                    continue  # locked right now: try again at the next start
            self.finish(r["id"], duration=max(0, size) / 2 / RATE, raw=r["raw"], text=r["raw"], status="recovered")
            saved.append(r["id"])
        return saved

    def _row(self, r):
        audio = r["audio"]
        path = self.audio_dir / audio if audio else None
        return dict(id=r["id"], ts=r["ts"], day=r["day"],
                    time=datetime.fromtimestamp(r["ts"]).strftime("%H:%M"),
                    app=r["app"], duration=r["duration"], flow=r["flow"], raw=r["raw"],
                    text=r["text"], status=r["status"], latency_ms=r["latency_ms"],
                    audio=bool(path and path.is_file()))

    def get(self, entry_id):
        with self.lock:
            r = self.db.execute("SELECT * FROM entries WHERE id=?", (entry_id,)).fetchone()
        return self._row(r) if r else None

    def last(self, status="done"):
        with self.lock:
            r = self.db.execute("SELECT * FROM entries WHERE status IN (?,'copied') ORDER BY ts DESC LIMIT 1",
                                (status,)).fetchone()
        return self._row(r) if r else None

    def list(self, day=None, query=None, limit=200):
        sql, args = "SELECT * FROM entries WHERE status<>'recording'", []
        if day:
            sql += " AND day=?"
            args.append(day)
        if query:
            sql += " AND (text LIKE ? OR raw LIKE ?)"
            args += [f"%{query}%"] * 2
        sql += " ORDER BY ts DESC LIMIT ?"
        args.append(limit)
        with self.lock:
            rows = self.db.execute(sql, args).fetchall()
        return [self._row(r) for r in rows]

    def days(self, year, month):
        prefix = f"{year:04d}-{month:02d}-"
        with self.lock:
            rows = self.db.execute("SELECT DISTINCT day FROM entries WHERE day LIKE ?", (prefix + "%",)).fetchall()
        return sorted(int(r["day"][-2:]) for r in rows)

    def audio_path(self, entry_id):
        with self.lock:
            r = self.db.execute("SELECT audio FROM entries WHERE id=?", (entry_id,)).fetchone()
        if not r or not r["audio"]:
            return None
        path = self.audio_dir / r["audio"]
        return path if path.is_file() else None

    def read_pcm(self, entry_id):
        path = self.audio_path(entry_id)
        if not path:
            return None
        with wave.open(str(path), "rb") as w:
            return w.readframes(w.getnframes())

    def update_text(self, entry_id, text, flow):
        with self.lock:
            self.db.execute("UPDATE entries SET text=?, flow=? WHERE id=?", (text, flow, entry_id))
            self.db.commit()

    def recovered_text(self, entry_id, raw):
        with self.lock:
            self.db.execute("UPDATE entries SET raw=?, text=? WHERE id=? AND status='recovered'", (raw, raw, entry_id))
            self.db.commit()

    def update_raw(self, entry_id, raw):
        with self.lock:
            self.db.execute("UPDATE entries SET raw=? WHERE id=?", (raw, entry_id))
            self.db.commit()

    def delete(self, entry_id):
        path = self.audio_path(entry_id)
        with self.lock:
            self.db.execute("DELETE FROM entries WHERE id=?", (entry_id,))
            self.db.commit()
        if path:
            remove(path)

    def purge_audio(self, now=None):
        """Delete audio older than the retention window. Returns count removed."""
        cutoff = (time.time() if now is None else now) - self.audio_hours * 3600
        with self.lock:
            rows = self.db.execute("SELECT id, audio FROM entries WHERE audio IS NOT NULL AND status<>'recording' AND ts < ?",
                                   (cutoff,)).fetchall()
            for r in rows:
                remove(self.audio_dir / r["audio"])
            self.db.execute("UPDATE entries SET audio=NULL WHERE audio IS NOT NULL AND status<>'recording' AND ts < ?", (cutoff,))
            self.db.commit()
        known = {r["audio"] for r in rows}
        # Orphans (e.g. crash between file write and commit) older than the window.
        for f in self.audio_dir.glob("*.wav"):
            if f.name not in known and f.stat().st_mtime < cutoff:
                remove(f)
        return len(rows)

    def stats(self, today=None):
        today = today or date.today()
        day = today.strftime("%Y-%m-%d")
        with self.lock:
            rows = self.db.execute("SELECT text, duration, latency_ms FROM entries WHERE day=? AND status IN ('done','copied')",
                                   (day,)).fetchall()
            days = {r["day"] for r in self.db.execute(
                "SELECT DISTINCT day FROM entries WHERE status IN ('done','copied')").fetchall()}
        chars = sum(len("".join(r["text"].split())) for r in rows)
        latencies = [r["latency_ms"] for r in rows if r["latency_ms"] is not None]
        streak, cursor = 0, today
        if day not in days:
            cursor = today - timedelta(days=1)
        while cursor.strftime("%Y-%m-%d") in days:
            streak += 1
            cursor -= timedelta(days=1)
        return dict(chars=chars, count=len(rows), minutes=round(chars / 70),
                    longest=max((r["duration"] for r in rows), default=0),
                    latency_ms=round(sum(latencies) / len(latencies)) if latencies else None,
                    streak=streak)
