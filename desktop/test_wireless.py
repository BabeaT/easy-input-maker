from contextlib import contextmanager
from pathlib import Path
from queue import Queue
import asyncio
import struct
import subprocess
import threading
import unittest
from unittest.mock import patch, AsyncMock, MagicMock
import numpy as np
import audio_engine as audio
import wireless as w


class Wireless(unittest.TestCase):
    def test_cached_discovery(self):
        for missing in (False, True):
            with patch.object(w, "keyboard", new_callable=AsyncMock), \
                    patch("bleak.BleakClient") as make, patch.object(w, "receive") as receive:
                clients = [MagicMock(), MagicMock()]
                for client in clients:
                    client.__aenter__.return_value = client
                make.side_effect = clients
                if missing:
                    clients[0].__aenter__.return_value.services.get_service.return_value = None
                asyncio.run(w.connect(Queue(), threading.Event()))
                self.assertEqual([call.kwargs["winrt"]["use_cached_services"]
                                  for call in make.call_args_list], [True,False] if missing else [True])
                receive.assert_awaited_once()

    def test_no_replay_after_start_failure(self):
        with patch.object(w,"keyboard",new_callable=AsyncMock), patch("bleak.BleakClient") as make, \
                patch.object(w,"receive",side_effect=w.AudioError("中断")) as receive:
            make.return_value.__aenter__.return_value = make.return_value
            with self.assertRaises(w.AudioError):
                asyncio.run(w.connect(Queue(),threading.Event()))
            make.assert_called_once()
            receive.assert_awaited_once()

    def test_connection_timeout_has_actionable_error(self):
        with patch.object(w,"keyboard",new_callable=AsyncMock), patch("bleak.BleakClient") as make:
            make.return_value.__aenter__.side_effect = TimeoutError()
            with self.assertRaisesRegex(w.AudioError,"连接键盘蓝牙音频服务超时"):
                asyncio.run(w.connect(Queue(),threading.Event()))

    def test_missing_start_ack_still_attempts_stop(self):
        connection = MagicMock()
        connection.start_notify = AsyncMock()
        connection.stop_notify = AsyncMock()
        connection.write_gatt_char = AsyncMock(side_effect=[TimeoutError(), None])
        with self.assertRaisesRegex(w.AudioError,"键盘未确认启动录音"):
            asyncio.run(w.receive(connection,Queue(),threading.Event()))
        commands = [struct.unpack("<BI", call.args[1])
                    for call in connection.write_gatt_char.await_args_list]
        self.assertEqual([code for code, _ in commands],[1,0])
        self.assertEqual(commands[0][1],commands[1][1])
        connection.stop_notify.assert_awaited_once()

    def test_com_balance(self):
        for hr in (0,1,-2147417850):
            with patch.object(audio.ctypes,"WinDLL") as dll:
                dll.return_value.CoInitializeEx.return_value = hr
                with self.assertRaises(RuntimeError):
                    with audio.audio_apartment():
                        raise RuntimeError()
                self.assertEqual(dll.return_value.CoUninitialize.call_count, int(hr >= 0))

    def test_real_encoder(self):
        pcm = (np.sin(np.arange(16000)*.11)*16000).astype("<i2")
        path = Path(__file__).parent / ".venv/voice_probe.exe"
        data = subprocess.check_output([str(path)],input=pcm.tobytes())
        self.assertEqual(len(data),8900)
        dec = w.Decoder(123)
        blocks = [dec.feed(data[i:i+89])[0] for i in range(0,len(data),89)]
        self.assertEqual(dec.missing,0)
        result = np.concatenate(blocks)*32768
        self.assertLess(np.std(result-pcm),350)
        self.assertEqual(dec.feed(data[-89:]),[])
        self.assertEqual(w.Decoder(456).feed(data[:89]),[])
        dec = w.Decoder(123)
        dec.feed(data[:89])
        after = dec.feed(data[178:267])
        self.assertEqual(len(after),2)
        self.assertFalse(after[0].any())
        np.testing.assert_array_equal(after[1],blocks[2])

    def test_bad_payload(self):
        dec = w.Decoder(0)
        for packet in [bytes(88), bytes(90), bytes(8)+bytes([89])+bytes(80)]:
            self.assertEqual(dec.feed(packet),[])
        self.assertIsNone(dec.expected)

    def test_session(self):
        stop, fifo, log = threading.Event(), Queue(4), []
        class Fake:
            is_connected = True
            def get_service(self,k): return self if k == w.SERVICE else None
            def get_characteristic(self,k): return k in (w.CONTROL,w.STREAM)
            async def start_notify(self,k,cb):
                self.cb = cb
                log.append(k)
            async def write_gatt_char(self,k,data,response):
                code, token = struct.unpack("<BI",data)
                log.append((code,token))
                if code == 1: self.cb(None,data[1:]+bytes(85))
                if code == 2: stop.set()
            async def stop_notify(self,k): log.append(k)
        fake = Fake()
        fake.services = fake
        asyncio.run(asyncio.wait_for(w.receive(fake,fifo,stop),2))
        self.assertEqual(log[0],w.STREAM)
        self.assertEqual(log[-1],w.STREAM)
        self.assertEqual([e[0] for e in log[1:-1]],[1,2,0])
        self.assertEqual(len(set(e[1] for e in log[1:-1])),1)
        self.assertEqual(fifo.get_nowait().shape,(160,))

    def test_jitter(self):
        player = audio.Playout()
        out = np.ones((160,1))
        for i in range(5): player.blocks.append(np.ones(160))
        player.render(out,160,None,None)
        self.assertFalse(out.any())
        for i in range(24): player.blocks.append(np.full(160,i))
        self.assertEqual(len(player.blocks),16)
        for i in range(8,24):
            player.render(out,160,None,None)
            self.assertTrue((out==i).all())
        player.render(out,160,None,None)
        self.assertFalse(out.any())

    def test_silent_bluetooth_goes_on_over_usb(self):
        mic = "麦克风 (EasyInput AI Microphone)"
        plugged = []
        opened, released, told = [], [], []
        class Link:
            @contextmanager
            def stream(self, fifo, preroll):
                for _ in range(20): fifo.put(np.full(160,.25,np.float32))
                yield []
            def release(self): released.append(1)
        @contextmanager
        def usb(device,callback,**kwargs):
            opened.append(device)
            for _ in range(20): callback(np.full((160,1),.5,np.float32),160,None,None)
            yield
        opts = dict(ns=0,echo=False,agc=False,delay=0,cable="",link=Link(),on_source=told.append)
        with patch.object(audio,"wasapi_devices",side_effect=lambda: list(plugged)), \
                patch.object(audio,"SWITCH_S",.3), patch.object(audio.sd,"InputStream",usb):
            stop = threading.Event()
            source = audio.capture(w.SOURCE,stop,opts,lambda v:None)
            self.assertTrue((next(source)==.25).all())
            next(source)
            threading.Timer(.8, lambda: plugged.append((7,dict(name=mic,max_input_channels=1)))).start()
            self.assertTrue((next(source)==.5).all())   # nothing lost its place, no error
            stop.set()
            list(source)
        self.assertEqual((opened,released,told),([7],[1],[mic]))

    def test_no_rescan_while_a_stream_is_open(self):
        with patch.object(audio.sd,"_terminate") as end, patch.object(audio.sd,"_initialize") as begin:
            with audio._stream_open():
                self.assertFalse(audio.rescan())
            end.assert_not_called()
            self.assertTrue(audio.rescan())
            end.assert_called_once(); begin.assert_called_once()

    def test_a_dictation_in_a_meeting_keeps_its_own_sound_settings(self):
        made = []
        class Enhance:
            def __init__(self, ns, agc, echo, delay):
                self.ns, self.blocks = ns, 0
                made.append(self)
            def process(self, block, ref=None):
                self.blocks += 1
                return np.full(160,self.ns/10,np.float32)
        @contextmanager
        def ble(fifo):
            for _ in range(40): fifo.put(np.zeros(160,np.float32))
            yield []
        base = dict(agc=False,echo=False,delay=0)
        opts = dict(base,ns=1,cable="",voice=dict(base,ns=3))
        with patch.object(audio,"wasapi_devices",return_value=[]), patch.object(w,"stream",ble), \
                patch.object(audio,"Enhance",Enhance):
            stop, taps, tap = threading.Event(), [], Queue()
            source = audio.capture(w.SOURCE,stop,opts,lambda v:None,taps=taps)
            self.assertTrue(np.allclose(next(source),.1))
            self.assertEqual(made[1].blocks,0)          # costs nothing while nobody dictates
            taps.append(tap)
            self.assertTrue(np.allclose(next(source),.1))
            self.assertTrue(np.allclose(tap.get(),.3))
            stop.set()
            list(source)

    def test_meeting(self):
        cable = "CABLE Input (VB-Audio Virtual Cable)"
        devices = [(2,dict(name=cable,max_output_channels=2)),
                   (3,dict(name="speaker",max_output_channels=2))]
        opts = dict(ns=0,echo=False,agc=False,delay=0,cable=cable)
        ready, blocks = [], []
        @contextmanager
        def ble(fifo):
            for _ in range(20): fifo.put(np.full(160,.25,np.float32))
            yield []
        @contextmanager
        def output(device,callback,**kwargs):
            self.assertEqual(device,2)
            class Output:
                @property
                def active(self):
                    y = np.empty((160,1))
                    callback(y,160,None,None)
                    blocks.append(y)
                    return True
            yield Output()
        with patch.object(audio,"wasapi_devices",return_value=devices), \
                patch.object(audio.sd,"InputStream",side_effect=AssertionError), \
                patch.object(audio.sd,"OutputStream",output), patch.object(w,"stream",ble):
            stop = threading.Event()
            source = audio.capture(w.SOURCE,stop,opts,lambda v:None,True,lambda:ready.append(1))
            self.assertEqual(next(source).size,1600)
            next(source)
            stop.set()
            list(source)
            self.assertEqual(ready,[1])
            self.assertTrue((blocks[-1]==.25).all())
            opts["cable"]="speaker"
            with self.assertRaises(ValueError):
                next(audio.capture(w.SOURCE,threading.Event(),opts,None,True))
