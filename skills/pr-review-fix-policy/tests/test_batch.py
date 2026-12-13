import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).parents[1]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BATCH = load("batch", "scripts/fetch_review_batch.py")


class BatchTests(unittest.TestCase):
    @patch.object(BATCH, "run_graphql")
    def test_invalid_thread_cursor_never_certifies_complete_fetch(self, graphql):
        for cursor, blocker in [(None, "pagination_cursor_missing"),
                                ("repeat", "pagination_cursor_repeated")]:
            with self.subTest(cursor=cursor):
                payload = {"data": {"repository": {"pullRequest": {
                    "url": "u", "state": "OPEN", "baseRefName": "main", "headRefName": "b",
                    "headRefOid": "a" * 40,
                    "reviewThreads": {"nodes": [], "pageInfo": {
                        "hasNextPage": True, "endCursor": cursor}},
                    "reviews": {"nodes": [], "pageInfo": {"hasNextPage": False}},
                }}}}
                graphql.reset_mock()
                graphql.side_effect = [payload, payload, RuntimeError("Unexpected repeated request")]
                result = BATCH.fetch_one("owner", "repo", 1)
                self.assertEqual(blocker, result["blocker"])
                self.assertFalse(result["pagination_complete"])
                self.assertLessEqual(graphql.call_count, 2)

    def test_requires_explicit_owner_repo_number(self):
        self.assertEqual(("owner", "repo", 12), BATCH.parse_ref("owner/repo#12"))
        self.assertEqual(("Owner", "Repo", 12), BATCH.parse_ref("https://github.com/Owner/Repo/pull/12"))
        with self.assertRaises(ValueError):
            BATCH.parse_ref("#12")

    @patch.object(BATCH, "run_comment_graphql")
    def test_paginates_all_thread_comments(self, graphql):
        thread = {"id": "T1", "comments": {
            "nodes": [{"id": "C1", "body": "first"}],
            "pageInfo": {"hasNextPage": True, "endCursor": "next"},
        }}
        graphql.return_value = {"data": {"node": {"comments": {
            "nodes": [{"id": "C2", "body": "latest"}],
            "pageInfo": {"hasNextPage": False, "endCursor": None},
        }}}}
        self.assertEqual(["C1", "C2"], [item["id"] for item in BATCH.complete_comments(thread)])

    @patch.object(BATCH, "run_graphql")
    def test_paginates_and_filters_actionable_threads(self, graphql):
        graphql.side_effect = [
            {"data": {"repository": {"pullRequest": {
                "url": "u", "state": "OPEN", "baseRefName": "main", "headRefName": "b", "headRefOid": "a" * 40,
                "reviewThreads": {"nodes": [
                    {"id": "T1", "isResolved": False, "isOutdated": False, "path": "a.py", "line": 2, "originalLine": 2,
                     "comments": {"nodes": [{"author": {"login": "bot"}, "body": "fix me"}]}},
                    {"id": "T2", "isResolved": True, "isOutdated": False, "path": "b.py", "line": 3, "originalLine": 3,
                     "comments": {"nodes": []}},
                ], "pageInfo": {"hasNextPage": True, "endCursor": "next"}}
            }}}},
            {"data": {"repository": {"pullRequest": {
                "url": "u", "state": "OPEN", "baseRefName": "main", "headRefName": "b", "headRefOid": "a" * 40,
                "reviewThreads": {"nodes": [
                    {"id": "T3", "isResolved": False, "isOutdated": True, "path": "c.py", "line": 4, "originalLine": 4,
                     "comments": {"nodes": []}},
                ], "pageInfo": {"hasNextPage": False, "endCursor": None}}
            }}}},
            {"data": {"repository": {"pullRequest": {
                "url": "u", "state": "OPEN", "baseRefName": "main", "headRefName": "b", "headRefOid": "a" * 40,
                "reviewThreads": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}
            }}}},
        ]
        result = BATCH.fetch_one("owner", "repo", 1)
        self.assertTrue(result["pagination_complete"])
        self.assertEqual(["T1"], [item["thread_node_id"] for item in result["actionable_threads"]])
        self.assertEqual("untrusted_review_content", result["actionable_threads"][0]["content_trust"])
        self.assertEqual({"resolved": 1, "outdated": 1}, result["ignored"])
        self.assertEqual(3, graphql.call_count)

    @patch.object(BATCH, "run_graphql")
    def test_rejects_head_rollover_during_pagination(self, graphql):
        def page(head, has_next, cursor):
            return {"data": {"repository": {"pullRequest": {
                "url": "u", "state": "OPEN", "baseRefName": "main", "headRefName": "b", "headRefOid": head,
                "reviewThreads": {"nodes": [], "pageInfo": {"hasNextPage": has_next, "endCursor": cursor}},
            }}}}
        graphql.side_effect = [page("a" * 40, True, "next"), page("b" * 40, False, None)]
        result = BATCH.fetch_one("owner", "repo", 1)
        self.assertEqual("head_changed_during_fetch", result["blocker"])
        self.assertEqual([], result["actionable_threads"])

    @patch.object(BATCH, "run_graphql", side_effect=RuntimeError("denied"))
    def test_per_pr_fetch_failure_becomes_blocker(self, _graphql):
        self.assertIn("fetch_failed", BATCH.fetch_one("owner", "repo", 1)["blocker"])

    @patch.object(BATCH, "run_graphql")
    def test_final_pr_state_controls_blocker(self, graphql):
        def payload(state):
            return {"data": {"repository": {"pullRequest": {
                "url": "u", "state": state, "baseRefName": "main", "headRefName": "b", "headRefOid": "a" * 40,
                "reviewThreads": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}},
            }}}}
        graphql.side_effect = [payload("OPEN"), payload("CLOSED")]
        self.assertEqual("pr_state_closed", BATCH.fetch_one("owner", "repo", 1)["blocker"])

    @patch.object(BATCH, "run_graphql")
    def test_fetches_submitted_reviews_bound_to_current_head(self, graphql):
        def payload(state="OPEN"):
            return {"data": {"repository": {"pullRequest": {
                "url": "u", "state": state, "baseRefName": "main", "headRefName": "b",
                "headRefOid": "a" * 40,
                "reviewThreads": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}},
                "reviews": {"nodes": [{
                    "id": "R1", "state": "CHANGES_REQUESTED", "body": "blocking rationale",
                    "submittedAt": "2026-07-16T00:00:00Z", "updatedAt": "2026-07-16T00:01:00Z",
                    "commit": {"oid": "a" * 40}, "author": {"login": "reviewer"},
                }], "pageInfo": {"hasNextPage": False, "endCursor": None}},
            }}}}
        graphql.side_effect = [payload(), payload()]
        result = BATCH.fetch_one("owner", "repo", 1)
        self.assertEqual("R1", result["reviews"][0]["id"])
        self.assertEqual("CHANGES_REQUESTED", result["reviews"][0]["state"])
        self.assertEqual("a" * 40, result["reviews"][0]["commit_oid"])

    @patch.object(BATCH, "run_review_graphql")
    @patch.object(BATCH, "run_graphql")
    def test_paginates_submitted_reviews_and_retains_old_head_provenance(self, graphql, review_graphql):
        def payload(reviews, state="OPEN", has_next=False):
            return {"data": {"repository": {"pullRequest": {
                "url": "u", "state": state, "baseRefName": "main", "headRefName": "b",
                "headRefOid": "a" * 40,
                "reviewThreads": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}},
                "reviews": {"nodes": reviews, "pageInfo": {"hasNextPage": has_next, "endCursor": "next" if has_next else None}},
            }}}}
        first = {"id": "R1", "state": "COMMENTED", "body": "one", "commit": {"oid": "a" * 40}}
        old = {"id": "OLD", "state": "CHANGES_REQUESTED", "body": "old", "commit": {"oid": "b" * 40}}
        graphql.side_effect = [payload([first], has_next=True), payload([first])]
        review_graphql.return_value = {"data": {"repository": {"pullRequest": {
            "headRefOid": "a" * 40,
            "reviews": {"nodes": [old, {"id": "R2", "state": "APPROVED", "body": "two", "commit": {"oid": "a" * 40}}], "pageInfo": {"hasNextPage": False, "endCursor": None}},
        }}}}
        result = BATCH.fetch_one("owner", "repo", 1)
        self.assertEqual(["OLD", "R1", "R2"], [item["id"] for item in result["reviews"]])
        self.assertFalse(result["reviews"][0]["head_match"])
        self.assertTrue(all(item["head_match"] for item in result["reviews"][1:]))
        review_graphql.assert_called_once_with("owner", "repo", 1, "next")

    @patch.object(BATCH, "run_review_graphql")
    @patch.object(BATCH, "run_graphql")
    def test_missing_submitted_review_cursor_is_incomplete(self, graphql, review_graphql):
        def payload(has_next=True, cursor="next"):
            return {"data": {"repository": {"pullRequest": {
                "url": "u", "state": "OPEN", "baseRefName": "main", "headRefName": "b",
                "headRefOid": "a" * 40,
                "reviewThreads": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}},
                "reviews": {"nodes": [], "pageInfo": {"hasNextPage": has_next, "endCursor": cursor}},
            }}}}
        graphql.return_value = payload()
        review_graphql.return_value = {"data": {"repository": {"pullRequest": {
            "headRefOid": "a" * 40,
            "reviews": {"nodes": [], "pageInfo": {"hasNextPage": True, "endCursor": None}},
        }}}}
        result = BATCH.fetch_one("owner", "repo", 1)
        self.assertEqual("review_pagination_cursor_missing", result["blocker"])
        self.assertFalse(result["pagination_complete"])

    @patch.object(BATCH, "run_review_graphql")
    @patch.object(BATCH, "run_graphql")
    def test_repeated_submitted_review_cursor_is_incomplete(self, graphql, review_graphql):
        payload = {"data": {"repository": {"pullRequest": {
            "url": "u", "state": "OPEN", "baseRefName": "main", "headRefName": "b",
            "headRefOid": "a" * 40,
            "reviewThreads": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}},
            "reviews": {"nodes": [], "pageInfo": {"hasNextPage": True, "endCursor": "next"}},
        }}}}
        graphql.return_value = payload
        review_graphql.return_value = {"data": {"repository": {"pullRequest": {
            "headRefOid": "a" * 40,
            "reviews": {"nodes": [], "pageInfo": {"hasNextPage": True, "endCursor": "next"}},
        }}}}
        result = BATCH.fetch_one("owner", "repo", 1)
        self.assertEqual("review_pagination_cursor_repeated", result["blocker"])
        self.assertFalse(result["pagination_complete"])

    @patch.object(BATCH, "run_graphql")
    def test_submitted_review_keeps_full_body_alongside_summary(self, graphql):
        body = "initial context\n" + ("detail " * 60) + "FINDING_AT_END"
        payload = {"data": {"repository": {"pullRequest": {
            "url": "u", "state": "OPEN", "baseRefName": "main", "headRefName": "b",
            "headRefOid": "a" * 40,
            "reviewThreads": {"nodes": [], "pageInfo": {"hasNextPage": False, "endCursor": None}},
            "reviews": {"nodes": [{
                "id": "R1", "state": "CHANGES_REQUESTED", "body": body,
                "commit": {"oid": "a" * 40}, "author": {"login": "reviewer"},
            }], "pageInfo": {"hasNextPage": False, "endCursor": None}},
        }}}}
        graphql.side_effect = [payload, payload]
        result = BATCH.fetch_one("owner", "repo", 1)
        review = result["reviews"][0]
        self.assertEqual(body, review["body"])
        self.assertIn("FINDING_AT_END", review["body"])
        self.assertLess(len(review["summary"]), len(review["body"]))
        self.assertNotIn("FINDING_AT_END", review["summary"])
