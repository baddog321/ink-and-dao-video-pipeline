import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_episode as be
import subtitles_en as se
from next_topic import next_topic
from validate_copy import validate_copy


class PipelineTests(unittest.TestCase):
    def load(self, relative):
        path = ROOT / relative
        return path, json.loads(path.read_text(encoding="utf-8"))

    def test_examples_are_valid(self):
        for name in ("examples/ep20/storyboard.json", "examples/ep20/en/storyboard.json"):
            path, sb = self.load(name)
            be.validate_storyboard(sb, path.parent)
            self.assertEqual(validate_copy(sb.get("copy", {})), [])

    def test_platform_limits(self):
        copy = {
            "douyin": {"title": "长" * 31, "tags": [f"#tag{i}" for i in range(6)]},
            "xiaohongshu": {"title": "短", "tags": ["#国学#大学"]},
            "shipinhao": {"title": "心乱的时候，读大学"},
            "kuaishou": {"title": "国学", "tags": [f"#tag{i}" for i in range(5)]},
        }
        issues = validate_copy(copy)
        for platform in copy:
            self.assertTrue(any(i.startswith(platform + ":") for i in issues), platform)
        self.assertEqual(len(issues), 5)

    def test_chinese_wrapping(self):
        text = "知止而后有定，定而后能静，静而后能安，安而后能虑，虑而后能得。"
        wrapped = be.wrap_cn(text, 11)
        self.assertEqual(wrapped.replace("\\N", ""), text)

    def test_english_wrapping(self):
        text = "From peace comes clear thought; from clear thought comes attainment when you act."
        wrapped = se.wrap_en(text, "Quote")
        self.assertEqual(wrapped.replace("\\N", " "), text)
        for line in wrapped.split("\\N"):
            self.assertLessEqual(se._w(line, "Quote"), se.MAXW["Quote"])

    def test_english_subtitles_include_original_quote(self):
        _, sb = self.load("examples/ep20/en/storyboard.json")
        lines = [ln for sc in sb["scenes"] for ln in sc["lines"]]
        timeline = [
            {"k": i, "caption": ln["text"], "style": ln.get("style", "Default"),
             "start": 1 + i * 3, "end": 3 + i * 3, "sub_end": 3.4 + i * 3}
            for i, ln in enumerate(lines)
        ]
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "subs.ass"
            se.build_ass_en(sb, timeline, 60, out)
            content = out.read_text(encoding="utf-8")
        self.assertIn("ZhQuote", content)
        self.assertIn("知止而后有定", content)

    def test_music_selection(self):
        ep = ROOT / "examples" / "ep20"
        self.assertIsNone(be.choose_bgm_source({"bgm": "synth"}, ep))
        self.assertEqual(be.choose_bgm_source({}, ep), be.choose_bgm_source({}, ep / "en"))
        self.assertEqual(be.bgm_gain_db({}), -15.0)
        self.assertEqual(be.bgm_gain_db({"bgm_gain_db": -24}), -24.0)

    def test_next_topic(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "episodes" / "ep03").mkdir(parents=True)
            (root / "topics.json").write_text(json.dumps({"topics": [
                {"id": "a", "status": "produced"},
                {"id": "b", "status": "pending"},
            ]}), encoding="utf-8")
            result = next_topic(root)
            self.assertEqual(result["next_episode"], "ep04")
            self.assertEqual(result["next_topic"]["id"], "b")


if __name__ == "__main__":
    unittest.main()
