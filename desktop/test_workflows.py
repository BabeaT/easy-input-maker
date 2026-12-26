"""Prompt workflows: the file format, the folder on disk, and the key."""
import contextlib
import io
import os
import tempfile
import time
import unittest
from pathlib import Path

import test_services as base  # first: it moves the settings folder away from the real profile
import padmap
import workflows as wf

FLOW = "# 周报\n\n给自己看的备注\n\n## 开场\n\n你是我的助手。\n\n## 大纲\n\n列三点。\n\n## 成稿\n\n写出来。\n"


class Format(unittest.TestCase):
    def test_reads_title_note_and_cards(self):
        f = wf.parse(FLOW)
        self.assertEqual((f["title"], f["note"]), ("周报", "给自己看的备注"))
        self.assertEqual([c["name"] for c in f["cards"]], ["开场", "大纲", "成稿"])
        self.assertEqual(f["cards"][1]["text"], "列三点。")

    def test_text_survives_a_round_trip(self):
        text = "先看：\n\n### 小标题\n## 不是新卡\n\n```md\n## 代码里的\n```\n  缩进"
        flow = dict(title="t", note="", cards=[dict(name="a", text=text), dict(name="b", text="尾")])
        self.assertEqual(wf.parse(wf.render(flow))["cards"], flow["cards"])

    def test_windows_files_read_the_same(self):
        self.assertEqual(wf.parse("\ufeff" + FLOW.replace("\n", "\r\n")), wf.parse(FLOW))
        self.assertEqual(wf.digest(FLOW.replace("\n", "\r\n")), wf.digest(FLOW))

    def test_problems_are_named(self):
        self.assertEqual(wf.problems(FLOW), [])
        for bad, word in (("没有标题", "流程名"), ("# t\n", "还没有卡片"), ("# t\n## a\nx\n## a\ny", "重名"),
                          ("# t\n## a\n\n## b\nx", "是空的"), ("# t\n## a\n```\nx\n## b\ny", "没有结尾"),
                          ("# t\n## a\n" + "字" * 20001, "太长")):
            self.assertTrue(any(word in p for p in wf.problems(bad)), (word, wf.problems(bad)))

    def test_built_in_workflows_are_fine(self):
        found = [p for p in wf.TEMPLATES.glob("*.md") if p.stem.lower() != "readme"]
        self.assertTrue(found)
        for p in found:
            self.assertEqual(wf.problems(p.read_text("utf-8")), [], p.name)


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.templates, self.dir = root / "t", root / "w"
        self.templates.mkdir()
        (self.templates / "README.md").write_text("# 说明", "utf-8")
        self.built_in(FLOW)
        self.s = self.again()

    def built_in(self, text):
        (self.templates / "week.md").write_text(text, "utf-8")

    def again(self):
        """Studio started anew."""
        s = wf.Store(self.dir, self.templates)
        s.seed()
        return s

    def outside(self, text, wid="week"):
        """Another program saves the file."""
        p = self.dir / f"{wid}.md"
        p.write_text(text, "utf-8")
        t = time.time() + 5
        os.utime(p, (t, t))

    def version(self):
        return self.s.get("week")["version"]

    def test_first_start_puts_the_built_in_flow_there_without_the_readme(self):
        self.assertEqual([f["id"] for f in self.s.view()["flows"]], ["week"])
        self.assertTrue(self.s.view()["flows"][0]["builtin"])

    def test_new_built_in_version_arrives_only_while_untouched(self):
        self.built_in(FLOW.replace("列三点", "列五点"))
        self.s = self.again()
        self.assertIn("列五点", self.s.get("week")["cards"][1]["text"])
        self.s.save_card("week", self.version(), 1, "大纲", "我的写法")
        self.built_in(FLOW.replace("列三点", "列九点"))
        self.assertEqual(self.again().get("week")["cards"][1]["text"], "我的写法")

    def test_deleted_flow_stays_deleted_and_can_come_back(self):
        self.s.delete("week")
        self.assertEqual(self.again().view()["flows"], [])
        self.s.restore("week", self.s.versions("week")[0]["name"])
        self.assertEqual(self.s.get("week")["title"], "周报")

    def test_outside_edit_is_seen_and_the_old_text_kept(self):
        self.s.refresh()
        self.assertFalse(self.s.refresh())
        self.outside(FLOW.replace("列三点。", "AI 改过"))
        self.assertTrue(self.s.refresh())
        self.assertEqual(self.s.get("week")["cards"][1]["text"], "AI 改过")
        self.s.restore("week", self.s.versions("week")[1]["name"])
        self.assertEqual(self.s.get("week")["cards"][1]["text"], "列三点。")

    def test_a_file_that_is_not_utf8_keeps_the_last_good_one(self):
        self.s.refresh()
        (self.dir / "week.md").write_bytes("# 周报".encode("gbk"))
        self.s.refresh()
        self.assertEqual(len(self.s.get("week")["cards"]), 3)

    def test_edit_on_an_old_version_is_refused(self):
        old = self.version()
        self.outside(FLOW + "\n## 发布\n\n发出去\n")
        with self.assertRaises(wf.WorkflowError):
            self.s.save_card("week", old, 0, "开场", "旧的覆盖新的")
        self.assertEqual(len(self.s.get("week")["cards"]), 4)

    def test_cards_can_be_added_moved_renamed_and_removed(self):
        s = self.s
        s.add_card("week", self.version(), 0)
        s.save_card("week", self.version(), 1, "素材", "找素材")
        s.move_card("week", self.version(), 1, 3)
        self.assertEqual([c["name"] for c in s.get("week")["cards"]], ["开场", "大纲", "成稿", "素材"])
        s.delete_card("week", self.version(), 0)
        self.assertEqual(len(s.get("week")["cards"]), 3)
        with self.assertRaises(wf.WorkflowError):
            s.save_card("week", self.version(), 0, "素材", "重名")
        s.reset("week")
        self.assertEqual(wf.render(s.get("week")), FLOW)

    def test_place_is_kept_over_restarts_and_follows_its_card(self):
        self.s.go("week", 1)
        self.s.move_card("week", self.version(), 1, 2)
        self.assertEqual(self.again().at("week"), 2)
        self.s.delete_card("week", self.version(), 2)
        self.assertEqual(self.s.at("week"), 1)
        self.s.go("week", 2)       # past the last one: from the start
        self.assertEqual(self.s.at("week"), 0)

    def test_new_and_copied_flows_get_safe_file_names(self):
        a = self.s.create("a/b: 新*流程?")
        self.assertTrue((self.dir / f"{a}.md").is_file())
        b = self.s.create("周报", "week")
        self.assertEqual(len(self.s.get(b)["cards"]), 3)
        self.assertNotEqual(b, self.s.create("周报"))
        self.assertNotEqual(self.s.create("README").lower(), "readme")
        for bad in ("../x", "", ".studio", "README"):
            with self.assertRaises(wf.WorkflowError):
                self.s.get(bad) if bad == "" else self.s.path(bad)

    def test_a_key_of_its_own_does_not_move_the_first_key(self):
        other = self.s.create("别的")
        self.s.go("week", 1)
        self.s.assign("step_b", other)
        self.assertEqual((self.s.slot("step"), self.s.slot("step_b")), ("week", other))
        self.s.go(other, 0)
        self.assertEqual(self.s.current(), "week")
        self.s.assign("step_b", "")
        self.assertEqual(self.s.slot("step_b"), "week")

    def test_picker_turns_and_changes_flow(self):
        other = self.s.create("另一个")
        self.s.go("week", 2)
        p = wf.Picker(self.s, "step")
        p.turn(1)
        self.assertEqual(p.state(), dict(title="周报", index=0, names=["开场", "大纲", "成稿"]))
        p.turn(-1)
        p.next_flow()
        self.assertEqual(p.wid, other)
        p.next_flow()
        self.assertEqual((p.wid, p.index), ("week", 2))

    def test_text_for_the_ai_names_the_file_and_the_steps(self):
        text = self.s.brief("week")
        for part in (str(self.dir / "week.md"), "1 大纲", "check"):
            self.assertIn(part, text)


class Command(unittest.TestCase):
    def run_tool(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = wf.main(list(args))
        return code, out.getvalue()

    def test_what_an_agent_uses(self):
        self.assertIn("Workflows", self.run_tool("where")[1])
        self.assertIn("video", self.run_tool("list")[1])
        self.assertIn("## ", self.run_tool("show", "video")[1])
        self.assertEqual(self.run_tool("check")[0], 0)
        path = Path(self.run_tool("new", "命令行", "新建")[1].strip())
        self.assertTrue(path.is_file())
        self.assertEqual(self.run_tool("check", str(path))[0], 1)  # its first card is empty
        self.assertEqual(self.run_tool("nonsense")[0], 2)
        path.unlink()


class Key(unittest.TestCase):
    make = base.StudioLoopTests.make
    tearDown = base.StudioLoopTests.tearDown

    def ready(self, **kw):
        self.studio = s = self.make(**kw)
        s.steps.seed()
        self.wid = s.steps.create("测试")
        for i, name in enumerate(("开场", "大纲", "成稿")):
            if i:
                s.steps.add_card(self.wid, None, i - 1)
            s.steps.save_card(self.wid, None, i, name, f"第 {i} 步")
        s.steps.go(self.wid, 0)
        return s

    def tap(self, turns=0, slot="step"):
        self.studio.step_down(slot)
        for _ in range(abs(turns)):
            self.studio.turn(1 if turns > 0 else -1)
        pick = self.studio.step_up()
        if pick:
            self.studio.paste_step(pick)

    def steps(self):
        return [p for k, p in self.rec.events if k == "steps"]

    def test_each_tap_pastes_the_next_step(self):
        self.ready()
        for _ in range(4):
            self.tap()
        self.assertEqual(self.deps.inserted, ["第 0 步", "第 1 步", "第 2 步", "第 0 步"])
        done = [p for p in self.steps() if p["state"] == "pasted"]
        self.assertEqual([p["wrapped"] for p in done], [False, False, True, False])
        self.assertEqual(done[0]["next"], "1 大纲")

    def test_turning_while_held_chooses_and_does_not_scroll(self):
        self.ready()
        self.tap(turns=2)
        self.assertEqual(self.deps.inserted, ["第 2 步"])
        self.assertEqual(self.deps.scrolled, [])
        self.assertEqual(self.studio.steps.at(self.wid), 0)

    def test_failed_paste_stays_at_the_step(self):
        self.ready(insert_result="copied")
        self.tap()
        self.assertEqual(self.steps()[-1]["state"], "copied")
        self.assertEqual(self.studio.steps.at(self.wid), 0)

    def test_escape_and_a_lost_release_paste_nothing(self):
        s = self.ready()
        s.step_down("step")
        s.step_cancel()
        self.assertIsNone(s.step_up())
        s.step_down("step")
        s.pick_since -= 60
        self.assertIsNone(s.step_up())
        self.assertEqual(self.deps.inserted, [])
        self.tap()
        self.assertEqual(self.deps.inserted, ["第 0 步"])

    def test_empty_card_and_recording_only_say_so(self):
        s = self.ready()
        s.steps.save_card(self.wid, None, 0, "开场", "")
        self.tap()
        self.assertIn("还是空的", self.steps()[-1]["msg"])
        s.start()
        self.assertTrue(s.engine_ready.wait(5))
        s.start_session("clean")
        self.tap()
        self.assertIn("先收工", self.steps()[-1]["msg"])
        s.knob_enter()
        s.cancel()
        self.assertTrue(self.rec.ended.wait(5))
        self.assertEqual(self.deps.inserted, [])
        self.assertFalse(getattr(self.deps, "entered", 0))

    def test_second_press_while_pasting_is_ignored(self):
        s = self.ready()
        s.step_down("step")
        pick = s.step_up()
        s.step_down("step")
        self.assertIsNone(s.step_up())
        s.paste_step(pick)
        self.tap()
        self.assertEqual(self.deps.inserted, ["第 0 步", "第 1 步"])

    def test_knob_press_sends_enter_or_changes_the_flow(self):
        s = self.ready()
        s.knob_enter()
        self.assertEqual(self.deps.entered, 1)
        s.set_setting("knob_enter", False)
        s.knob_enter()
        self.assertEqual(self.deps.entered, 1)
        s.set_setting("knob_enter", True)
        self.assertFalse(s.step_flow())
        s.step_down("step")
        self.assertTrue(s.step_flow())
        self.assertNotEqual(self.steps()[-1]["title"], "测试")
        s.step_cancel()

    def test_page_calls(self):
        s = self.ready()
        view = s.workflow("create", "新的", self.wid)
        self.assertEqual(len(next(f for f in view["flows"] if f["id"] == view["made"])["cards"]), 3)
        s.workflow("brief", self.wid)
        self.assertIn(f"{self.wid}.md", self.deps.clip)
        self.assertTrue(s.workflow("versions", self.wid))
        with self.assertRaises(base.services.StudioError):
            s.workflow("_write", "x", "y")


class Codes(unittest.TestCase):
    def test_keys_have_their_own_codes(self):
        used = [spec["hotkey"] for _, kind, spec in padmap.ACTIONS.values() if kind == "studio"]
        self.assertEqual(len(used), len(set(used)))
        self.assertNotIn("F23", used)
        for slot in wf.SLOTS:
            self.assertEqual(padmap.DEFAULT_TRIGGERS[padmap.ACTIONS[slot][2]["hotkey"]], slot)


if __name__ == "__main__":
    unittest.main()
