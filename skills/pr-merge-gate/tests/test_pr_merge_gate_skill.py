from __future__ import annotations

import json
import unittest
from pathlib import Path


SKILL_DIR = Path(__file__).resolve().parents[1]


class PrMergeGateSkillTest(unittest.TestCase):
    def test_required_frontmatter(self) -> None:
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        for field in [
            "name: pr-merge-gate",
            "description:",
            "user-invocable:",
            "category:",
            "status:",
            "updated:",
        ]:
            self.assertIn(field, text)

    def test_direct_merge_fallback_is_forbidden(self) -> None:
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Use `python3 -m harness.delivery merge", text)
        self.assertIn("Do not bypass protection", text)
        self.assertIn("Do not bypass protection or claim atomic base/merge-queue guarantees", text)

    def test_uncertain_result_allows_read_only_reconciliation_only(self) -> None:
        text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
        for phrase in [
            "On a lost response, inspect the same PR",
            "instead of issuing blind duplicate mutations",
            "Read back MERGED and merge SHA",
        ]:
            self.assertIn(phrase, text)

    def test_release_promotions_and_unverified_merges_are_exercised(self) -> None:
        data = json.loads((SKILL_DIR / "evals" / "evals.json").read_text())
        cases = {row["id"]: row for row in data["evals"]}
        self.assertTrue({"promote", "head-changed", "wrong-source", "unknown-result",
                         "missing-check", "unresolved"} <= set(cases))

    def test_trigger_eval_has_balanced_near_misses(self) -> None:
        data = json.loads((SKILL_DIR / "evals" / "trigger-eval.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(data), 24)
        self.assertGreaterEqual(sum(1 for item in data if item["should_trigger"]), 12)
        self.assertGreaterEqual(sum(1 for item in data if not item["should_trigger"]), 12)


if __name__ == "__main__":
    unittest.main()
