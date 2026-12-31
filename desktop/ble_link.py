"""One long-lived Bluetooth link to the keyboard, shared by every recording.

The keyboard is already connected as an input device; this keeps the voice
service open next to it, so starting the microphone is one small write instead
of a multi-second connect. If audio stops half way, the recording is resumed
on the same link, or on a new one, and what was already said is kept.

Nothing here logs audio, text or device addresses.
"""
import asyncio
import json
import logging
import secrets
import struct
import threading
import time
from contextlib import contextmanager
from queue import Full

import wireless
from wireless import CONTROL, SERVICE, STREAM, AudioError, Decoder

CONFIG = "7d2f4d10-6f6b-4a2d-8b01-6d4653320001"
CONFIG_STATUS = "7d2f4d10-6f6b-4a2d-8b01-6d4653320003"
AGENT_STATUS = "7d2f4d10-6f6b-4a2d-8b01-6d4653320004"
STOP, START, BEAT, START_PREROLL = 0, 1, 2, 3
BEAT_S = 0.7            # the keyboard stops by itself after 2.5 s without one
SILENT_S = 1.5          # no packets for this long: restart the stream
WRITE_S = 2.0
WAIT_LINK_S = 18        # how long a recording waits for a sleeping keyboard
RESUME_S = 12           # how long a broken recording keeps trying
RETRY_S = (2, 5, 15, 30, 60)
log = logging.getLogger("studio.ble")


class Session:
    def __init__(self, fifo, preroll):
        self.fifo = fifo
        self.preroll = preroll
        self.stopping = threading.Event()
        self.done = threading.Event()
        self.errors = []
        self.created = time.monotonic()
        self.broken_at = None
        self.packets = self.missing = self.resumes = 0

    def fail(self, message):
        if not self.errors:
            self.errors.append(AudioError(message))
        self.done.set()


async def _connect():
    """Yields a connected BleakClient that offers the voice service."""
    from bleak import BleakClient
    device = await wireless.with_timeout(wireless.keyboard(), 5, "查询已配对键盘超时")
    for cached in (True, False):
        # Windows may refuse uncached discovery on a paired HID device.
        client = BleakClient(device, services=[SERVICE, CONFIG], timeout=8,
                             winrt={"use_cached_services": cached})
        try:
            await client.connect()
            service = client.services.get_service(SERVICE)
            if service and all(service.get_characteristic(c) for c in (CONTROL, STREAM)):
                return client
        except BaseException:
            await _quietly(client.disconnect(), 2)
            raise
        await _quietly(client.disconnect(), 2)
    raise AudioError("未发现 BabeaT Studio 蓝牙音频服务，请检查固件版本")


async def _quietly(call, seconds):
    try:
        return await asyncio.wait_for(call, seconds)
    except Exception:
        return None


class Link:
    """States reported to ``on_state``: off, connecting, ready."""

    def __init__(self, on_state=None, connect=_connect):
        self.on_state = on_state or (lambda _s: None)
        self.connect = connect
        self.state = "off"
        self.keep = False
        self.session = None
        self.lock = threading.Lock()
        self.thread = None
        self.loop = None
        self.wake = None
        self.closed = False
        self.client = None
        self.decoder = None
        self.last_packet = 0.0
        self.preroll_ok = True
        self.light = None

    # ---------- called from any thread ----------
    @property
    def ready(self):
        return self.state == "ready"

    def set_keep(self, on):
        """Keep the link open between recordings."""
        on = bool(on)
        if on == self.keep and (self.thread or not on):
            return
        self.keep = on
        if on:
            self._ensure_thread()
        self._poke()

    def close(self):
        self.closed = True
        self.keep = False
        if self.session:
            self.session.stopping.set()
        self._poke()
        if self.thread:
            self.thread.join(4)

    @contextmanager
    def stream(self, fifo, preroll=False):
        """Same contract as wireless.stream(): yields a list that receives the
        error if the recording cannot continue."""
        s = Session(fifo, preroll)
        with self.lock:
            busy = self.session is not None and not self.session.done.is_set()
            if not busy:
                self.session = s
        if busy:
            raise AudioError("键盘麦克风正在使用中，请稍后再试")
        self._ensure_thread()
        self._poke()
        try:
            yield s.errors
        finally:
            s.stopping.set()
            self._poke()
            s.done.wait(3)

    def release(self):
        """End the current recording without waiting for the keyboard."""
        if self.session:
            self.session.stopping.set()
        self._poke()

    def show_light(self, payload):
        """Best effort; only the latest value matters."""
        self.light = payload
        self._poke()

    def read_status(self, timeout=3):
        """Keyboard status (battery etc.) or None. Never disturbs a recording."""
        recording = self.session is not None and not self.session.done.is_set()
        if not self.ready or recording or not self.loop:
            return None
        call = asyncio.run_coroutine_threadsafe(self._read_status(), self.loop)
        try:
            return call.result(timeout)
        except Exception:
            call.cancel()
            return None

    # ---------- link thread ----------
    def _ensure_thread(self):
        with self.lock:
            if self.thread and self.thread.is_alive() or self.closed:
                return
            started = threading.Event()

            def run():
                async def main():
                    self.loop = asyncio.get_running_loop()
                    self.wake = asyncio.Event()
                    started.set()
                    await self._main()
                asyncio.run(main())
            self.thread = threading.Thread(target=run, name="studio-ble", daemon=True)
            self.thread.start()
        started.wait(2)

    def _poke(self):
        loop, wake = self.loop, self.wake
        if loop and wake and not loop.is_closed():
            try:
                loop.call_soon_threadsafe(wake.set)
            except RuntimeError:
                pass

    def _set_state(self, state):
        if state != self.state:
            self.state = state
            try:
                self.on_state(state)
            except Exception:
                pass

    async def _sleep(self, seconds):
        try:
            await asyncio.wait_for(self.wake.wait(), seconds)
        except TimeoutError:
            pass
        self.wake.clear()

    def _wanted(self):
        s = self.session
        return self.keep or (s is not None and not s.done.is_set())

    def _expire(self, reason):
        """Called while there is no link. Ends a recording that waited too long."""
        s = self.session
        if s is None or s.done.is_set():
            return
        if s.stopping.is_set():
            s.done.set()
        elif s.broken_at is not None:
            if time.monotonic() - s.broken_at > RESUME_S:
                s.fail("键盘蓝牙音频中断，已停止收音")
        elif time.monotonic() - s.created > WAIT_LINK_S:
            s.fail(reason)

    async def _main(self):
        attempt = 0
        while not self.closed:
            if not self._wanted():
                self._set_state("off")
                attempt = 0
                await self._sleep(3600)
                continue
            self._set_state("connecting")
            reason = "连接键盘蓝牙音频服务超时，请确认键盘开机并已唤醒"
            began = time.monotonic()
            try:
                self.client = await self.connect()
                await wireless.with_timeout(self.client.start_notify(STREAM, self._on_packet), 3,
                                            "订阅键盘音频通知超时")
                log.info("link ready in %.1fs", time.monotonic() - began)
                attempt = 0
                self.preroll_ok = True
                self._set_state("ready")
                await self._serve()
            except AudioError as exc:
                reason = str(exc)
                log.info("link attempt failed: %s", type(exc).__name__)
            except PermissionError:
                reason = "Windows 拒绝访问键盘蓝牙音频服务，已停止收音"
                log.info("link attempt failed: PermissionError")
            except Exception as exc:
                log.info("link attempt failed: %s", type(exc).__name__)
            finally:
                client, self.client = self.client, None
                if client is not None:
                    await _quietly(client.stop_notify(STREAM), 1)
                    await _quietly(client.disconnect(), 2)
            if self.closed:
                break
            self._expire(reason)
            if self._wanted():
                self._set_state("connecting")
                active = self.session is not None and not self.session.done.is_set()
                await self._sleep(0.4 if active else RETRY_S[min(attempt, len(RETRY_S) - 1)])
                attempt += 1
        s = self.session
        if s and not s.done.is_set():
            s.done.set()
        self._set_state("off")

    async def _serve(self):
        """Runs while the link is up. Returns when it is lost or not wanted."""
        shown = None
        while not self.closed and self._wanted():
            if not self.client.is_connected:
                log.info("link lost")
                return
            s = self.session
            if s is not None and not s.done.is_set():
                if s.stopping.is_set():
                    s.done.set()
                elif not await self._record(s):
                    return
                continue
            if self.light is not None and self.light != shown:
                shown = self.light
                await self._write_light(shown)
                continue
            await self._sleep(5)

    async def _command(self, code, token):
        await asyncio.wait_for(self.client.write_gatt_char(
            CONTROL, struct.pack("<BI", code, token), response=True), WRITE_S)

    async def _start(self, s, token):
        if s.preroll and self.preroll_ok:
            try:
                await self._command(START_PREROLL, token)
                s.preroll = False  # a resumed recording must not replay it
                return
            except TimeoutError:
                raise
            except Exception as exc:
                if not self.client.is_connected:
                    raise
                # Firmware without key-press buffering rejects the command.
                log.info("pre-roll not available: %s", type(exc).__name__)
                self.preroll_ok = False
        await self._command(START, token)
        s.preroll = False

    def _on_packet(self, _sender, data):
        s, decoder = self.session, self.decoder
        if s is None or decoder is None or s.stopping.is_set():
            return
        for block in decoder.feed(bytes(data)):
            self.last_packet = time.monotonic()
            s.packets += 1
            try:
                s.fifo.put_nowait(block)
            except Full:
                s.fail("蓝牙音频处理积压，转发已停止")

    async def _record(self, s):
        """One stream until it is stopped or breaks. False = reconnect."""
        token = secrets.randbelow(0xffffffff) + 1
        self.decoder = Decoder(token)
        self.last_packet = 0.0
        shown = None
        beat = None
        began = time.monotonic()
        healthy = True
        try:
            try:
                await self._start(s, token)
            except Exception as exc:
                log.info("start refused: %s", type(exc).__name__)
                if s.broken_at is None:
                    s.broken_at = time.monotonic()
                self._expire("键盘未确认启动录音")
                await asyncio.sleep(0.3)
                return False
            next_beat = time.monotonic() + BEAT_S
            while not s.stopping.is_set() and not s.done.is_set() and not self.closed:
                now = time.monotonic()
                if not self.client.is_connected:
                    healthy = False
                    break
                if now - max(self.last_packet, began) > (SILENT_S if self.last_packet else 3):
                    break  # restart the stream on this link
                if self.last_packet and s.broken_at is not None:
                    log.info("recording resumed after %.1fs", now - s.broken_at)
                    s.broken_at = None
                # Beats run beside the loop: one slow reply must not end a
                # recording whose audio is still arriving.
                if beat is not None and beat.done():
                    if beat.exception() is not None:
                        log.info("heartbeat failed: %s", type(beat.exception()).__name__)
                        next_beat = now
                    beat = None
                if beat is None and now >= next_beat:
                    beat = asyncio.ensure_future(self._command(BEAT, token))
                    next_beat = now + BEAT_S
                if beat is None and self.light is not None and self.light != shown:
                    shown = self.light
                    await self._write_light(shown)
                await asyncio.sleep(0.04)
        finally:
            if beat is not None:
                beat.cancel()
                await asyncio.gather(beat, return_exceptions=True)
            s.missing += self.decoder.missing
            if self.client.is_connected:
                # The start reply may have been lost after the keyboard began.
                await _quietly(self._command(STOP, token), WRITE_S)
            self.decoder = None
        if s.stopping.is_set() or s.done.is_set() or self.closed:
            log.info("recording ended packets=%d missing=%d resumes=%d", s.packets, s.missing, s.resumes)
            s.done.set()
            return healthy
        s.resumes += 1
        if s.broken_at is None:
            s.broken_at = time.monotonic()
        log.info("audio stopped after %.1fs connected=%s resumes=%d missing=%d",
                 time.monotonic() - s.created, healthy, s.resumes, s.missing)
        if not s.packets and s.resumes >= 2:
            s.fail("未收到蓝牙音频，检查 USB 麦克风是否正在被占用")
            return healthy
        self._expire("键盘蓝牙音频中断，已停止收音")
        # A second silent restart in a row means the link itself is stale.
        return healthy and self.last_packet != 0.0

    async def _write_light(self, payload):
        service = self.client.services.get_service(CONFIG)
        target = service and service.get_characteristic(AGENT_STATUS)
        if target:
            await _quietly(self.client.write_gatt_char(target, payload, response=False), 1)

    async def _read_status(self):
        service = self.client.services.get_service(CONFIG)
        target = service and service.get_characteristic(CONFIG_STATUS)
        if not target:
            return None
        data = await asyncio.wait_for(self.client.read_gatt_char(target), 2)
        status = json.loads(bytes(data).decode("utf-8"))
        return status if isinstance(status, dict) else None
