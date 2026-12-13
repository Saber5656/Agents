from __future__ import annotations

import json
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def active_contract_files() -> list[Path]:
    """Return public skill contracts, excluding historical/reference/test prose."""
    return [
        REPO_ROOT / "README.md",
        REPO_ROOT / "TEMPLATE.md",
        *sorted(REPO_ROOT.glob("*/SKILL.md")),
        *sorted(REPO_ROOT.glob("*/evals/evals.json")),
    ]


class ControlPlaneRemovalTest(unittest.TestCase):
    def test_legacy_skill_artifacts_are_absent(self) -> None:
        legacy_dir = REPO_ROOT / ("configure" + "-organization")
        self.assertFalse(any(path.is_file() for path in legacy_dir.rglob("*")))

    def test_active_repository_has_no_legacy_control_references(self) -> None:
        forbidden_markers = [
            "configure" + "-organization",
            "configure" + "_organization",
            "Agent" + "-Teams-Viewer",
        ]
        failures: dict[str, list[str]] = {}

        for path in active_contract_files():
            text = path.read_text(encoding="utf-8")
            matches = [marker for marker in forbidden_markers if marker in text]
            if matches:
                failures[str(path.relative_to(REPO_ROOT))] = matches

        self.assertEqual({}, failures)

    def test_delivery_examples_use_current_inputs_and_are_marker_free(self):
        for name in ("pr", "pr-merge-gate", "pr-review-fix-policy", "push",
                     "gh-deliver-remaining-issues", "orchestrator-start", "merge"):
            with self.subTest(name=name):
                root = REPO_ROOT / name
                data = json.loads((root / "evals/evals.json").read_text())
                self.assertEqual(data["skill_name"], name)
                cases = data["evals"]
                self.assertTrue(cases)
                self.assertEqual(len(cases), len({case["id"] for case in cases}))
                for case in cases:
                    self.assertTrue(case["prompt"].strip())
                    self.assertTrue(case["expected_output"].strip())
                    self.assertTrue(any(str(v).strip() for v in case["expectations"]))
                for path in [root / "SKILL.md", *(root / "evals").glob("*.json")]:
                    text = path.read_text()
                    for token in ("<<<<<<<", ">>>>>>>", "saihai", "policy_merge_ready",
                                  "publication_intake_contract", "legacy_managed"):
                        self.assertNotIn(token, text.lower(), path)

    def test_migrated_evals_use_current_context_contracts(self) -> None:
        secretary_evals = json.loads(
            (REPO_ROOT / "secretary-ai/evals/evals.json").read_text(encoding="utf-8")
        )
        commit_evals = json.loads(
            (REPO_ROOT / "commit/evals/evals.json").read_text(encoding="utf-8")
        )

        secretary_case = next(case for case in secretary_evals["evals"] if case["id"] == 3)
        commit_case = next(case for case in commit_evals["evals"] if case["id"] == 6)

        self.assertIn("task handoff draft", secretary_case["expected_output"])
        self.assertIn("呼び出し元へ返す", secretary_case["expected_output"])
        self.assertIn("blocked", commit_case["expected_output"])
        self.assertIn("秘密値", commit_case["expected_output"])


if __name__ == "__main__":
    unittest.main()
