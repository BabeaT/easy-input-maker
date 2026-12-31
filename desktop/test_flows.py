import io
import json
import unittest

import flows


class FillerTests(unittest.TestCase):
    def test_strips_leading_interjections_and_tics(self):
        spoken = "嗯那个，大家好，今天我们来聊一下。呃，其实原因很简单，然后，说出来更自然。"
        self.assertEqual(flows.strip_fillers(spoken),
                         "大家好，今天我们来聊一下。其实原因很简单，说出来更自然。")

    def test_keeps_meaningful_words(self):
        self.assertEqual(flows.strip_fillers("那个人就是他。"), "那个人就是他。")
        self.assertEqual(flows.strip_fillers("好啊，没问题"), "好啊，没问题")

    def test_mark_fillers_runs_cover_whole_text(self):
        text = "嗯，大家好，那个，我们开始"
        runs = flows.mark_fillers(text)
        self.assertEqual("".join(s for s, _ in runs), text)
        self.assertIn(("嗯，", True), runs)
        self.assertIn(("那个，", True), runs)


class PromptTests(unittest.TestCase):
    def test_render_and_override(self):
        self.assertIn("口述", flows.render_prompt("bars", "你好"))
        self.assertTrue(flows.render_prompt("bars", "你好").endswith("你好"))
        self.assertEqual(flows.render_prompt("clean", "x", {"clean": "A{{voice}}B"}), "AxB")
        with self.assertRaises(ValueError):
            flows.render_prompt("clean", "x", {"clean": "no placeholder"})

    def test_edit_prompt_includes_selection(self):
        p = flows.render_prompt("edit", "改短一点", selection="原来的一段话")
        self.assertIn("改短一点", p)
        self.assertIn("原来的一段话", p)


def sse(*chunks):
    lines = [b": keep-alive\n"]
    for c in chunks:
        lines.append(b"data: " + json.dumps({"choices": [{"delta": {"content": c}}]}).encode() + b"\n")
        lines.append(b"\n")
    lines.append(b"data: [DONE]\n")
    return lines


class FakeResponse(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): self.close()


class FakeOpener:
    def __init__(self, body):
        self.body, self.request = body, None
    def open(self, req, timeout):
        self.request = req
        return FakeResponse(self.body)


class StreamTests(unittest.TestCase):
    def test_parse_sse(self):
        self.assertEqual(list(flows.parse_sse(sse("大家", "好"))), ["大家", "好"])
        self.assertEqual(list(flows.parse_sse([b"data: {broken\n", b"data: [DONE]\n", b"data: x\n"])), [])

    def test_stream_chat_collects_and_reports_progress(self):
        opener = FakeOpener(b"".join(sse("大家", "好，", "今天")))
        seen = []
        out = flows.stream_chat("https://api.deepseek.com/chat/completions", "k", "deepseek-flash",
                                "p", on_delta=seen.append, opener=opener)
        self.assertEqual(out, "大家好，今天")
        self.assertEqual(seen[-1], "大家好，今天")
        body = json.loads(opener.request.data)
        self.assertTrue(body["stream"])
        self.assertEqual((body["model"], body["thinking"]), ("deepseek-flash", {"type": "disabled"}))
        self.assertEqual(opener.request.get_header("Authorization"), "Bearer k")

    def test_a_model_name_that_was_switched_off_is_replaced(self):
        for old in ("", None, "deepseek-chat", "deepseek-reasoner"):
            self.assertEqual(flows.current_model(flows.DEFAULT_URL, old), "deepseek-flash")
        self.assertEqual(flows.current_model(flows.DEFAULT_URL, "deepseek-v4-pro"), "deepseek-v4-pro")
        self.assertEqual(flows.current_model("https://ai.test/v1/chat/completions", "deepseek-chat"), "deepseek-chat")

    def test_other_providers_get_no_deepseek_options(self):
        opener = FakeOpener(b"".join(sse("好")))
        flows.stream_chat("https://ai.test/v1", "k", "m", "p", opener=opener)
        self.assertNotIn("thinking", json.loads(opener.request.data))

    def test_long_answer_is_not_cut_by_total_time(self):
        now = [0.0]
        opener = FakeOpener(b"".join(sse(*["字"] * 60)))
        out = flows.stream_chat("https://ai.test/v1", "k", "m", "p", opener=opener, clock=lambda: now[0],
                                on_delta=lambda _t: now.__setitem__(0, now[0] + 2))
        self.assertEqual((len(out), now[0]), (60, 120.0))

    def test_only_keepalives_time_out(self):
        now = [0.0]

        def clock():
            now[0] += 1
            return now[0]
        with self.assertRaises(TimeoutError):
            flows.stream_chat("https://ai.test/v1", "k", "m", "p", opener=FakeOpener(b": keep-alive\n" * 50), clock=clock)

    def test_truncated_answer_is_rejected(self):
        body = b'data: {"choices":[{"delta":{"content":"half"},"finish_reason":"length"}]}\n'
        with self.assertRaises(flows.Truncated):
            flows.stream_chat("https://ai.test/v1", "k", "m", "p", opener=FakeOpener(body))

    def test_split_text(self):
        text = "一二三四五六七八九。" * 50
        parts = flows.split_text(text, 95)
        self.assertEqual("".join(parts), text)
        self.assertTrue(all(len(p) <= 95 and p.endswith("。") for p in parts))
        self.assertEqual(flows.split_text("短"), ["短"])
        self.assertEqual("".join(flows.split_text("字" * 250, 100)), "字" * 250)

    def test_empty_stream_raises(self):
        with self.assertRaises(ValueError):
            flows.stream_chat("https://ai.test/v1", "k", "m", "p", opener=FakeOpener(b"data: [DONE]\n"))


if __name__ == "__main__":
    unittest.main()
