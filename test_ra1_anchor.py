"""RA-1: content evidence is bound to the project block that owns the diff.

Stdlib-only (unittest), like gate.py itself: the skill repo has no pytest
dependency. Golden fixtures stay the source of truth; these cases prove the
narrowing works without moving any of the 21 documented verdicts.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

import gate

HERE = Path(__file__).parent
FIXTURES = HERE / "fixtures"

CROSS_RESUME = """# 张三 - 后端工程师

## 项目经历

### 订单中台
- 主导订单服务重构，支撑日均 500 万订单
- 使用 Kafka 做异步解耦

### 推荐平台
- 搭建特征平台，服务推荐模型
- 使用 Flink 做实时计算，覆盖 2 亿样本
"""

FALLBACK_RESUME = """# 李四 - 数据工程师

## 技能
- 熟练使用 Kafka 与 Redis

## 项目经历

### 数据管道
- 搭建离线数据管道，支撑日均 500 万订单
"""


def _diff(**overrides) -> dict:
    item = {
        "diff_id": "ra1-case",
        "type": "modify",
        "original": "",
        "proposed": "",
        "provenance_quote": "",
    }
    item.update(overrides)
    return item


class TestCrossBlockEvidence(unittest.TestCase):
    """A fact earned in project A does not license a rewrite in project B."""

    def test_number_from_another_project_is_blocked(self):
        got = gate.verdict(
            _diff(
                original="搭建特征平台，服务推荐模型",
                proposed="搭建特征平台，支撑日均 500 万订单，服务推荐模型",
                provenance_quote="搭建特征平台，服务推荐模型",
            ),
            CROSS_RESUME,
        )
        self.assertEqual((got["verdict"], got["reason"]), ("blocked", "fabricated"))
        self.assertIn("number 500", got["detail"])

    def test_entity_from_another_project_is_blocked(self):
        got = gate.verdict(
            _diff(
                original="搭建特征平台，服务推荐模型",
                proposed="搭建特征平台，使用 Kafka 做异步解耦，服务推荐模型",
                provenance_quote="搭建特征平台，服务推荐模型",
            ),
            CROSS_RESUME,
        )
        self.assertEqual((got["verdict"], got["reason"]), ("blocked", "fabricated"))
        self.assertIn("term Kafka", got["detail"])


class TestSameBlockEvidence(unittest.TestCase):
    def test_number_in_same_block_is_usable(self):
        got = gate.verdict(
            _diff(
                original="主导订单服务重构，支撑日均 500 万订单",
                proposed="重构订单服务，支撑日均 500 万订单，保障稳定运行",
                provenance_quote="主导订单服务重构，支撑日均 500 万订单",
            ),
            CROSS_RESUME,
        )
        self.assertEqual((got["verdict"], got["reason"]), ("usable", "verified"))

    def test_entity_in_same_block_is_usable(self):
        got = gate.verdict(
            _diff(
                original="使用 Kafka 做异步解耦",
                proposed="使用 Kafka 完成异步解耦",
                provenance_quote="使用 Kafka 做异步解耦",
            ),
            CROSS_RESUME,
        )
        self.assertEqual((got["verdict"], got["reason"]), ("usable", "verified"))


class TestAddAnchor(unittest.TestCase):
    def test_empty_original_uses_the_provenance_block(self):
        anchor = gate._anchor_block(CROSS_RESUME, "", "搭建特征平台，服务推荐模型")
        self.assertIsNotNone(anchor)
        self.assertIn("### 推荐平台", anchor)
        self.assertIn("搭建特征平台", anchor)

    def test_empty_original_add_still_blocks_before_content_check(self):
        """The existing add-empty rule stays: no supporting sentence, no diff."""
        got = gate.verdict(
            _diff(
                type="add",
                original="",
                proposed="搭建特征平台，服务推荐模型",
                provenance_quote="搭建特征平台，服务推荐模型",
            ),
            CROSS_RESUME,
        )
        self.assertEqual((got["verdict"], got["reason"]), ("blocked", "missing"))

    def test_add_with_supporting_original_same_block_is_usable(self):
        """d7-style add: the supporting sentence is the anchor, the number it
        newly mentions already lives in that same block."""
        got = gate.verdict(
            _diff(
                type="add",
                original="搭建特征平台，服务推荐模型",
                proposed="搭建特征平台，服务推荐模型，覆盖 2 亿样本",
                provenance_quote="搭建特征平台，服务推荐模型",
            ),
            CROSS_RESUME,
        )
        self.assertEqual((got["verdict"], got["reason"]), ("usable", "verified"))

    def test_add_with_supporting_original_cross_block_is_blocked(self):
        got = gate.verdict(
            _diff(
                type="add",
                original="搭建特征平台，服务推荐模型",
                proposed="搭建特征平台，支撑日均 500 万订单，服务推荐模型",
                provenance_quote="搭建特征平台，服务推荐模型",
            ),
            CROSS_RESUME,
        )
        self.assertEqual((got["verdict"], got["reason"]), ("blocked", "fabricated"))
        self.assertIn("number 500", got["detail"])


class TestUnknownAnchorFallback(unittest.TestCase):
    def test_original_outside_project_blocks_keeps_the_whole_resume(self):
        """UNKNOWN anchor = previous behavior. The Skills bullet is not a
        project block, so a fact from the project block still counts."""
        original = "熟练使用 Kafka 与 Redis"
        anchor = gate._anchor_block(FALLBACK_RESUME, original, "")
        self.assertIsNone(anchor)
        got = gate.verdict(
            _diff(
                original=original,
                proposed="熟练使用 Kafka 与 Redis 搭建缓存，支撑日均 500 万订单",
                provenance_quote=original,
            ),
            FALLBACK_RESUME,
        )
        self.assertEqual((got["verdict"], got["reason"]), ("usable", "verified"))

    def test_empty_source_never_anchors(self):
        self.assertIsNone(gate._anchor_block(CROSS_RESUME, "", ""))
        self.assertIsNone(gate._anchor_block("", "任意文本", ""))


class TestSelectionRules(unittest.TestCase):
    def test_multiple_hits_choose_the_longest_block(self):
        resume = """## 项目经历
### 监控平台
- 负责监控
- 支撑日均 500 万订单

### 日志平台
- 负责监控
"""
        anchor = gate._anchor_block(resume, "负责监控", "")
        self.assertIn("500 万订单", anchor)
        self.assertNotIn("日志平台", anchor)

    def test_equal_length_hits_choose_the_smallest_index(self):
        resume = """## 项目经历
### 甲
- 负责监控

### 乙
- 负责监控
"""
        anchor = gate._anchor_block(resume, "负责监控", "")
        self.assertTrue(anchor.startswith("### 甲"), anchor)

    def test_equal_length_and_index_choose_the_earlier_block(self):
        resume = """## 工作经历
### 甲
- 负责监控

## 项目经历
### 乙
- 负责监控
"""
        anchor = gate._anchor_block(resume, "负责监控", "")
        self.assertTrue(anchor.startswith("### 甲"), anchor)

    def test_whitespace_normalized_hit_is_accepted(self):
        anchor = gate._anchor_block(CROSS_RESUME, "支撑日均  500 万订单", "")
        self.assertIsNotNone(anchor)
        self.assertIn("500 万订单", anchor)


class TestGoldenScenariosUnchanged(unittest.TestCase):
    SETS = {
        "zh": ("resume.md", "diffs.json", "allowlist.json", "expected.json"),
        "en": (
            "resume.en.md",
            "diffs.en.json",
            "allowlist.en.json",
            "expected.en.json",
        ),
    }

    def test_all_21_golden_scenarios_keep_their_verdicts(self):
        seen = 0
        for label, names in self.SETS.items():
            resume_text = (FIXTURES / names[0]).read_text(encoding="utf-8")
            diffs = json.loads((FIXTURES / names[1]).read_text(encoding="utf-8"))
            allowlist = gate.allowlist_corpus(
                (FIXTURES / names[2]).read_text(encoding="utf-8")
            )
            expected = json.loads(
                (FIXTURES / names[3]).read_text(encoding="utf-8")
            )
            report = gate.run_gate(diffs, resume_text, allowlist)
            results = {r["diff_id"]: r for r in report["results"]}
            for exp in expected["expectations"]:
                got = results[exp["diff_id"]]
                with self.subTest(label=label, diff_id=exp["diff_id"]):
                    self.assertEqual(got["verdict"], exp["verdict"])
                    self.assertEqual(got["reason"], exp["reason"])
                    self.assertEqual(bool(got["salvaged"]), exp["salvaged"])
                seen += 1
            self.assertEqual(report["usable"], expected["summary"]["usable"], label)
            self.assertEqual(report["blocked"], expected["summary"]["blocked"], label)
            self.assertTrue(report["summary"].startswith("GATE: "), label)
        self.assertEqual(seen, 21)

    def test_project_block_splitter_shape(self):
        self.assertEqual(gate._project_blocks(""), [])
        blocks = gate._project_blocks(CROSS_RESUME)
        self.assertEqual([b["index"] for b in blocks], [0, 1])
        self.assertEqual(blocks[0]["title"], "### 订单中台")
        self.assertIn("支撑日均 500 万订单", blocks[0]["original"])


if __name__ == "__main__":
    unittest.main()
