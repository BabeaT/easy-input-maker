import unittest

from marks import tidy


class Marks(unittest.TestCase):
    def test_borrows_punctuation_and_case(self):
        # Real output of the two models for the same recordings.
        self.assertEqual(tidy("昨天是 MONDAY  TODAY IS 礼拜二 THE DAY AFTER TOMORROW  是星期三",
                              "昨天是 monday， today is 礼八二， the day after tomorrow 是星期三"),
                         "昨天是 monday, today is 礼拜二，the day after tomorrow 是星期三")
        self.assertEqual(tidy("THE TRIVBAL CHIEF THIN CALLED FOR THE BOY AND PRESENTED HIM WITH FIFTY PIECES OF COOD",
                              "The tribal chiefton called for the boy, and presented him with fifty pieces of gold"),
                         "The trivbal chief thin called for the boy, and presented him with fifty pieces of cood")

    def test_keeps_the_words_of_the_sentence_model(self):
        self.assertEqual(tidy("第一句是个什么时态加了 YES 是一般现代时", "第一句是个什么时代，加了 E S，是一般现代时"),
                         "第一句是个什么时态，加了 YES，是一般现代时")

    def test_no_mark_from_an_unfinished_preview(self):
        self.assertEqual(tidy("今天先到这里", "今天先到这里，"), "今天先到这里")
        self.assertEqual(tidy("你来吗", "你来吗？"), "你来吗？")

    def test_leaves_other_text_alone(self):
        self.assertEqual(tidy("已经有标点，不要动。", "已经，有标点"), "已经有标点，不要动。")
        self.assertEqual(tidy("完全不同的一句话", "hello, there"), "完全不同的一句话")
        self.assertEqual(tidy("", "你好"), "")

    def test_abbreviations_stay_in_capitals(self):
        self.assertEqual(tidy("用 USB 连接 KEYBOARD"), "用 USB 连接 keyboard")


if __name__ == "__main__":
    unittest.main()
