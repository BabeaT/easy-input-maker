import binascii
import json
import queue
import struct
import subprocess
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
import numpy as np
import audio_engine as audio
import keyboard_link as board
import dictation
from controls import apply_flow


class Integration(unittest.TestCase):
    def test_surgical_sync_backs_up_before_writing_and_preserves_other_fields(self):
        import tempfile
        original = json.loads(self.data)
        original["wifi_ssid"] = "synthetic test only"
        original["profiles"][0]["keys"]["KEY3"]["another_field"] = 42
        original["profiles"].append({"id":"another_profile"})
        raw = json.dumps(original).encode()
        patch_data = board.patch_keys(raw,{2:"paste"})
        expected = json.loads(raw)
        expected["profiles"][0]["keys"]["KEY3"]["press"] = "paste"
        self.assertEqual(json.loads(patch_data),expected)
        ack = struct.pack("<7BHHB",17,3,0,1,7,1,1,*board.fingerprint(patch_data),1)
        with tempfile.TemporaryDirectory() as tmp, patch.object(board.hid,"device") as make, \
                patch.object(board,"read_baseline",side_effect=[(raw,"windows",False),(raw,"windows",False),(patch_data,"windows",False)]):
            folder = Path(tmp)
            dev = make.return_value
            def write(packet):
                (saved,) = folder.glob("*.json")
                self.assertEqual(saved.read_bytes(),raw)
                return len(packet)
            dev.send_feature_report.side_effect = write
            dev.read.return_value = ack
            self.assertEqual(board.sync_keys(b"usb",raw,{2:"paste"},folder,"windows"),patch_data)
            self.assertEqual([call.args[0] for call in dev.send_feature_report.call_args_list],
                             list(board.reports(patch_data)))

    def test_empty_or_changed_baseline_sends_no_write(self):
        import tempfile
        for observed in ((self.data,"windows",True),(b"other","windows",False)):
            with tempfile.TemporaryDirectory() as tmp, patch.object(board.hid,"device") as make, \
                    patch.object(board,"read_baseline",return_value=observed):
                with self.assertRaises(ValueError):
                    board.sync_keys(b"usb",self.data,{1:"copy"},Path(tmp),"windows")
                make.return_value.send_feature_report.assert_not_called()
                self.assertEqual(list(Path(tmp).iterdir()),[])

    def test_factory_snapshot_and_restore_leave_current_network_and_encoder(self):
        original = json.loads(self.data)
        original["profiles"][0]["keys"]["KEY1"]["press"] = "voice_ptt_hold"
        raw = json.dumps(original).encode()
        with patch.object(board,"read_config",return_value=(raw,True)), \
                patch.object(board,"read_status",return_value=dict(bytes=0,target_platform="windows")):
            self.assertEqual(board.read_baseline(object()),(raw,"windows",True))
        current = json.loads(self.data)
        current["wifi_ssid"] = "synthetic new setting"
        current["profiles"][0]["encoder"]["right"] = "scroll_axis_toggle"
        baseline = (json.dumps(current).encode(),"windows",False)
        with patch.object(board,"write_verified") as write:
            board.restore_keys(b"usb",baseline,raw,Path("."))
        current["profiles"][0]["keys"]["KEY1"]["press"] = "voice_ptt_hold"
        self.assertEqual(json.loads(write.call_args.args[2]),current)

    def test_input_transient_overflow(self):
        fifo = queue.Queue(12)
        stream = audio.InputBuffer(fifo)
        frame = np.ones((160,1),np.float32)
        stream.read(frame,160,None,True)
        stream.read(frame,160,None,False)
        self.assertFalse(stream.failed.is_set())
        self.assertEqual(fifo.qsize(),2)
        for _ in range(10):
            stream.read(frame,160,None,True)
        self.assertTrue(stream.failed.is_set())

    def test_capture_queue_full(self):
        stream = audio.InputBuffer(queue.Queue(1))
        for _ in range(2):
            stream.read(np.ones((160,1)),160,None,False)
        self.assertTrue(stream.failed.is_set())

    def setUp(self):
        self.ids=[str(uuid.uuid4()) for _ in range(8)]
        self.data=board.payload(["听写"]*8,self.ids)

    def test_receiver(self):
        packets=list(board.reports(self.data))
        self.assertTrue(all(len(p)==64 for p in packets))
        self.assertEqual(b"".join(p[12:12+p[9]] for p in packets),self.data)
        for i,key in enumerate(json.loads(self.data)["profiles"][0]["keys"].values()):
            self.assertEqual(key["press"],"host_action:"+self.ids[i])
        probe=Path(__file__).parent/".venv/protocol_probe.exe"
        if not probe.exists(): self.skipTest("build the firmware probe first")
        for wire,ok in [(b"".join(packets),True),(b"".join(packets[1:]),False),
                        (b"".join(packets).replace(b"host_action",b"host_actioX",1),False)]:
            self.assertEqual(subprocess.run([str(probe)],input=wire).returncode==0,ok)

    def test_sleep_time_changes_nothing_else(self):
        before,_=board.configuration(self.data)
        after,_=board.configuration(board.patch_keys(self.data,{"sleep":60}))
        self.assertEqual(after.pop("idle_sleep_minutes"),60)
        self.assertEqual(after,before)

    def test_play_keys_are_a_map_the_firmware_accepts(self):
        import beats
        ours=board.patch_keys(self.data,{**beats.PADS,"knob":beats.KNOB})
        doc,keys=board.configuration(ours)
        self.assertEqual([keys[f"KEY{i+1}"]["press"] for i in range(8)],list(beats.PADS.values()))
        self.assertEqual(doc["profiles"][0]["encoder"]["scroll"]["mode"],"keys")
        probe=Path(__file__).parent/".venv/protocol_probe.exe"
        if not probe.exists(): self.skipTest("build the firmware probe first")
        self.assertEqual(subprocess.run([str(probe),"any"],input=b"".join(board.reports(ours))).returncode,0)

    def test_studio_firmware_is_recognised(self):
        for version,ok in (("0.4.54-idf-v2-studio-v1",True),("0.4.54-idf-v2-st",True),("0.5.0-idf-v2-studio-v3",True),
                           ("0.4.53-idf-v2-ble-store-v1",False),("0.4.60-idf-v2-ble-store-v2",False),
                           ("0.4.53-idf-v2-studio-v0",False),(None,False)):
            self.assertEqual(board.studio_firmware(version),ok,version)

    def test_ack(self):
        ack=struct.pack("<7BHHB",17,3,0,1,7,1,1,len(self.data),binascii.crc_hqx(self.data,65535),1)
        self.assertTrue(board.acknowledged(ack,self.data))
        for i in range(len(ack)):
            invalid=bytearray(ack)
            invalid[i]^=1
            self.assertFalse(board.acknowledged(invalid,self.data))

    def test_hid(self):
        for i,uid in enumerate(self.ids):
            pkt=(bytes([17,5,0,1,36])+uid.encode()).ljust(64,b"\0")
            self.assertEqual(board.decode(pkt,self.ids),i)
            self.assertIsNone(board.decode(pkt.upper(),self.ids))
            self.assertIsNone(board.decode(pkt[:1]+b"\x04"+pkt[2:],self.ids))
            self.assertIsNone(board.decode(pkt[:-1],self.ids))

    def test_routing(self):
        usb=dict(interface_number=0,path=b"usb",usage_page=65280,usage=2)
        ble=dict(usb,interface_number=-1,path=b"ble")
        self.assertEqual(board.device_path([ble,usb]),b"usb")
        self.assertEqual(board.device_path([ble]),b"ble")
        with self.assertRaises(ValueError): board.device_path([usb,usb])
        with self.assertRaises(ValueError): board.device_path([ble],True)

    def test_workflow(self):
        self.assertEqual(apply_flow(" 识别\n对 ", "对=>正确","去首尾空白\n词库纠错\n合并换行\n前缀=正文\n复制"),("正文识别 正确",True))
        with self.assertRaises(ValueError): apply_flow("x","","复制\n合并换行")
        with self.assertRaises(ValueError): apply_flow("x","","run command")

    def test_speaker_guard(self):
        speaker={"name":"扬声器","max_output_channels":2}
        with self.assertRaises(ValueError): audio.select_device([(1,speaker)],"扬声器",True)
        self.assertEqual(audio.select_device([(2,dict(speaker,name="CABLE Input (VB-Audio Virtual Cable)"))],"CABLE Input (VB-Audio Virtual Cable)",True),2)

    def test_delivery_guard(self):
        original=(1,2,3)
        with patch.object(dictation,"USER") as user, patch.object(dictation,"target") as target:
            target.return_value=(1,2,4)
            self.assertFalse(dictation.deliver("测试",original))
            user.SendInput.assert_not_called()
            target.return_value=original
            user.GetAsyncKeyState.return_value=0
            user.SendInput.return_value=6
            self.assertTrue(dictation.deliver("测\n试",original))
            self.assertEqual(user.SendInput.call_args.args[1][2].payload.key.scan,32)

    def test_audio(self):
        x=np.random.default_rng(42).normal(0,.06,160000).astype("float32")
        y=np.roll(x,1600)*.5
        for level,echo,samples in [(0,True,y),(2,False,x)]:
            processor=audio.Enhance(level,False,echo,100)
            out=np.concatenate([processor.process(samples[k:k+160],audio.pcm(x[k:k+160]))
                                for k in range(0,len(x),160)])
            self.assertEqual(out.shape,samples.shape)
            self.assertLess(np.std(out[-32000:]),np.std(samples[-32000:])*.6)
        agc=audio.Enhance(0,True,False,0)
        self.assertTrue(agc.ap.agc_enabled())
        self.assertTrue(np.isfinite(agc.process(x[:160])).all())

    def test_buffer_lifetime(self):
        stop=threading.Event()
        with patch.object(audio,"capture",return_value=iter([np.ones(1600)]*20)):
            self.assertEqual(len(list(audio.buffered_capture("mock",stop,{},None))),20)
        self.assertTrue(stop.is_set())


if __name__=="__main__":
    unittest.main()
