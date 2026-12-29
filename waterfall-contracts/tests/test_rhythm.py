import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from harness import rhythm

VARIED = ("## One\n\nShort one. This sentence is quite a lot longer than the first one was, by design. Mid length here.\n\n"
          "## Two\n\nTiny. Another sentence that runs on for a good while so that lengths differ widely across the text. Ok then.\n")
FLAT = "## A\n\nOne two three.\n\n## B\n\nFour five six.\n\n## C\n\nSeven eight nine.\n"


class RhythmTests(unittest.TestCase):
    def test_varied_text_passes(self):
        r = rhythm.measure({"L4-901": VARIED})
        self.assertEqual(r["status"], "OK")
        self.assertEqual(r["items"][0]["sentence_count"], 6)
        self.assertEqual(r["single_sentence_section_ratio"], 0.0)
        self.assertGreaterEqual(r["sentence_len_std_words"], 4.5)
        self.assertTrue(r["passed"])

    def test_flat_single_sentence_sections_fail(self):
        r = rhythm.measure({"L4-901": FLAT})
        self.assertEqual(r["single_sentence_section_ratio"], 1.0)
        self.assertEqual(r["sentence_len_std_words"], 0.0)
        self.assertFalse(r["passed"])

    def test_missing_parts_are_skipped_not_fatal(self):
        r = rhythm.measure({"L4-901": VARIED, "L4-904": None, "L4-905": ""})
        self.assertEqual(r["parts_skipped"], ["L4-904", "L4-905"])
        self.assertEqual(len(r["items"]), 1)

    def test_no_parts_is_insufficient(self):
        r = rhythm.measure({"L4-901": None})
        self.assertEqual(r["status"], "INSUFFICIENT_INPUT")
        self.assertIsNone(r["passed"])

    def test_banned_phrases_and_determinism(self):
        text = VARIED + "\nWe delve into the tapestry.\n"
        a, b = rhythm.measure({"p": text}), rhythm.measure({"p": text})
        self.assertEqual(a, b)
        self.assertEqual(a["items"][0]["banned_phrases_found"], ["delve into", "tapestry"])

    def test_thresholds_match_spec(self):
        self.assertEqual((rhythm.MAX_SINGLE_SENTENCE_RATIO, rhythm.MIN_SENTENCE_LEN_STD), (0.20, 4.5))


if __name__ == "__main__":
    unittest.main()
