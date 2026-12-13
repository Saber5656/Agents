import io
import json
import os
from pathlib import Path
from datetime import datetime, timezone
import sqlite3
import hashlib
import tempfile
import unittest
from unittest import mock

from harness.status import build_status, emit_status
from harness.lifecycle import LifecycleStore
from harness.service import SCHEMA
from harness.tasks import TaskStore


class StatusTests(unittest.TestCase):
    def test_closed_wal_database_has_no_source_sidecar_creation(self):
        with TaskStore(agents_root=self.root, vault_root=self.vault) as store:
            store.create_task(purpose="closed database snapshot")
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in (self.root / ".local").iterdir()}
        report = build_status(agents_root=self.root)
        after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in (self.root / ".local").iterdir()}
        self.assertEqual(before, after)
        self.assertEqual(report["tasks"][0]["purpose"], "closed database snapshot")

    def test_live_committed_wal_rows_are_visible_without_source_writes(self):
        with TaskStore(agents_root=self.root, vault_root=self.vault) as store:
            store.create_task(purpose="committed in live WAL")
            before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in (self.root / ".local").iterdir()}
            report = build_status(agents_root=self.root)
            after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in (self.root / ".local").iterdir()}
            self.assertEqual(before, after)
            self.assertEqual(report["tasks"][0]["purpose"], "committed in live WAL")

    def test_concurrent_database_change_is_uncertain_not_a_mixed_snapshot(self):
        original_read = Path.read_bytes
        with TaskStore(agents_root=self.root, vault_root=self.vault) as store:
            store.create_task(purpose="before concurrent update")
            changed = []

            def read_and_update(path):
                data = original_read(path)
                if path.resolve() == store.db_path.resolve() and not changed:
                    changed.append(True)
                    store.create_task(purpose="concurrent update")
                return data

            with mock.patch.object(Path, "read_bytes", read_and_update):
                report = build_status(agents_root=self.root)
            self.assertTrue(report["uncertain"])
            self.assertEqual(report["sources"]["tasks"]["state"], "uncertain")
            self.assertEqual(report["tasks"], [])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.agents = self.root / "agents"
        self.vault = self.root / "vault"
        self.agents.mkdir()
        self.vault.mkdir()
        self.db = self.agents / ".local" / "tasks.sqlite3"
        self.env = {"AGENTS_ROOT": str(self.agents), "AGENTS_VAULT_ROOT": str(self.vault)}
        self.patcher = mock.patch.dict(os.environ, self.env, clear=False)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)
        self.addCleanup(self.temp.cleanup)

    def store(self):
        return TaskStore(self.db, agents_root=self.agents, vault_root=self.vault)

    def test_aggregates_lifecycle_evidence_issueization_and_links(self):
        with self.store() as store:
            running = store.create_task(purpose="running", execution_status="running", assignee="worker")
            auth = store.create_task(purpose="auth", execution_status="auth_error")
            quality = store.create_task(purpose="quality", execution_status="review_findings")
            awaiting = store.create_task(purpose="awaiting", execution_status="awaiting_user")
            merged = store.create_task(
                purpose="merged unsynced", execution_status="merged_unsynced",
                acceptance_evidence=["acceptance"], completion_evidence=["receipt"],
                work_unit="wu-1")
            complete = store.create_task(
                purpose="complete", execution_status="completed",
                acceptance_evidence=["acceptance"], completion_evidence=["receipt"],
                work_unit="wu-1")
            for task in (merged, complete):
                store.add_acceptance_evidence(task["id"], "acceptance", verified=True)
            claim = store.claim_issueization(complete["id"], "batch")
            store.link_issue(complete["id"], "org/repo", 8,
                             "https://github.com/org/repo/issues/8",
                             claim_token=claim["claim_token"], verified=True,
                             readback={"repository": "org/repo", "number": 8,
                                       "url": "https://github.com/org/repo/issues/8"})
            store.link_pr(complete["id"], "org/repo", 12,
                          "https://github.com/org/repo/pull/12", title="delivery")
            incomplete = store.create_task(purpose="provider exit zero", execution_status="completed")
            verified = store.create_task(
                purpose="verified", execution_status="verified",
                acceptance_evidence=["acceptance"], completion_evidence=["receipt"])
            store.add_acceptance_evidence(verified["id"], "acceptance", verified=True)
            stranded = store.create_task(purpose="expired issue claim")
            store.claim_issueization(stranded["id"], "batch", lease_seconds=-1)

        before = self.db.read_bytes()
        result = build_status(db_path=self.db, service_db_path=None)

        self.assertTrue(result["read_only"])
        self.assertEqual(self.db.read_bytes(), before)
        self.assertEqual({task["purpose"]: task["lifecycle"] for task in result["tasks"]}, {
            "running": "running", "auth": "auth_failed", "quality": "quality_failed",
            "awaiting": "awaiting_user", "merged unsynced": "merged_unsynced",
            "complete": "awaiting_verification", "provider exit zero": "awaiting_verification",
            "verified": "awaiting_verification",
            "expired issue claim": "planned",
        })
        complete_view = next(task for task in result["tasks"] if task["purpose"] == "complete")
        self.assertEqual(complete_view["issueization"]["state"], "issued")
        self.assertEqual(complete_view["stages"]["acceptance"], "verified")
        self.assertEqual(complete_view["stages"]["publication"], "unknown")
        self.assertEqual(complete_view["work_units"], ["wu-1"])
        self.assertEqual(complete_view["prs"][0]["url"], "https://github.com/org/repo/pull/12")
        stranded_view = next(task for task in result["tasks"] if task["purpose"] == "expired issue claim")
        self.assertEqual(stranded_view["issueization"]["state"], "reconcile_needed")
        self.assertFalse(result["complete"])
        self.assertEqual(result["diagnostics"]["drift"]["state"], "unknown")
        self.assertTrue(any("acceptance" in item["action"] for item in result["next_actions"]))

    def test_issueization_does_not_imply_publication_or_preempt_planned_work(self):
        with self.store() as store:
            task = store.create_task(purpose="still needs implementation", repository="org/repo")
            claim = store.claim_issueization(task["id"], "batch")
            store.link_issue(task["id"], "org/repo", 21,
                             "https://github.com/org/repo/issues/21",
                             claim_token=claim["claim_token"], verified=True,
                             readback={"repository": "org/repo", "number": 21,
                                       "url": "https://github.com/org/repo/issues/21"})

        task_view = build_status(db_path=self.db, service_db_path=None)["tasks"][0]
        self.assertEqual(task_view["issueization"]["state"], "issued")
        self.assertEqual(task_view["stages"]["issueization"], "issued")
        self.assertEqual(task_view["stages"]["publication"], "unknown")
        self.assertEqual(task_view["next_action"], "start or resume the planned task before issueization")

    def test_malformed_or_naive_claim_expiry_is_unknown(self):
        with self.store() as store:
            malformed = store.create_task(purpose="malformed claim")
            naive = store.create_task(purpose="naive claim")
            store.claim_issueization(malformed["id"], "batch")
            store.claim_issueization(naive["id"], "batch")
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE tasks SET claim_expires_at=? WHERE purpose=?",
                         ("not-a-time", "malformed claim"))
            conn.execute("UPDATE tasks SET claim_expires_at=? WHERE purpose=?",
                         ("2026-01-01T00:00:00", "naive claim"))
            conn.commit()

        result = build_status(db_path=self.db, service_db_path=None)
        views = {task["purpose"]: task for task in result["tasks"]}
        for purpose in ("malformed claim", "naive claim"):
            self.assertEqual(views[purpose]["issueization"]["state"], "unknown")
            self.assertEqual(views[purpose]["issueization"]["timestamp_state"], "unknown")
            self.assertIn("inspect", views[purpose]["issueization_next_action"])

    def test_explicit_publication_receipt_drives_publication_stage(self):
        receipt = self.root / "vault" / "publication-receipt.json"
        commit = "a" * 40
        receipt.write_text(json.dumps({
            "review": {"acceptance": True, "criteria": [{"evidence": "acceptance"}]},
            "publication_readback": {
                "repository": "org/repo", "commit": commit, "main": commit,
                "commit_is_ancestor": True, "merge_base": commit,
            },
        }))
        with self.store() as store:
            task = store.create_task(
                purpose="published with receipt", repository="org/repo",
                execution_status="completed", acceptance_evidence=["acceptance"],
                completion_evidence=[str(receipt)])
            store.add_acceptance_evidence(task["id"], "acceptance", verified=True)
            claim = store.claim_issueization(task["id"], "batch")
            store.link_issue(task["id"], "org/repo", 22,
                             "https://github.com/org/repo/issues/22",
                             claim_token=claim["claim_token"], verified=True,
                             readback={"repository": "org/repo", "number": 22,
                                       "url": "https://github.com/org/repo/issues/22"})

        task_view = build_status(db_path=self.db, service_db_path=None)["tasks"][0]
        self.assertEqual(task_view["stages"]["issueization"], "issued")
        self.assertEqual(task_view["stages"]["publication"], "main_synced")
        self.assertEqual(task_view["publication_evidence"]["receipt"], str(receipt))

    def test_cloud_only_snapshot_is_uncertain_without_download(self):
        with self.store() as store:
            store.create_task(purpose="offline task")
        for offline in (self.db, Path(str(self.db) + "-wal")):
            with self.subTest(file=offline.name):
                if offline != self.db:
                    offline.touch()
                with mock.patch("harness.status.is_dataless",
                                side_effect=lambda path: path == offline), \
                        mock.patch.object(Path, "read_bytes", side_effect=AssertionError("download")):
                    result = build_status(db_path=self.db, service_db_path=None)
                self.assertEqual(result["sources"]["tasks"]["state"], "uncertain")
                self.assertTrue(result["uncertain"])
                self.assertFalse(result["complete"])

    def test_cloud_only_receipt_is_skipped_without_losing_other_evidence(self):
        remote = self.vault / "remote.json"
        remote.write_text("{}")
        local = self.vault / "local.json"
        local.write_text(json.dumps({"repository": "org/repo", "stage": "pushed",
                                     "status": "published", "published_sha": "b" * 40}))
        with self.store() as store:
            store.create_task(purpose="local", repository="org/repo",
                              completion_evidence=[str(remote), str(local)])
            store.create_task(purpose="remote", repository="org/repo",
                              completion_evidence=[str(remote)])
        reads = []
        original = Path.read_text

        def read_once(path, *args, **kwargs):
            self.assertNotEqual(path, remote)
            reads.append(path)
            return original(path, *args, **kwargs)

        with mock.patch("harness.status.is_dataless", side_effect=lambda p: p == remote), \
                mock.patch.object(Path, "read_text", read_once):
            views = build_status(db_path=self.db, service_db_path=None)["tasks"]
        by_name = {v["purpose"]: v["publication_evidence"] for v in views}
        self.assertEqual(by_name["local"]["state"], "published")
        self.assertEqual(by_name["remote"]["state"], "unknown")
        self.assertIn("locally", by_name["remote"]["reason"])
        self.assertEqual(reads.count(local), 1)

    def test_non_path_evidence_does_not_hide_a_readable_receipt(self):
        local = self.vault / "publication.json"
        local.write_text(json.dumps({"publication_readback": {"repository": "org/repo",
                                                               "commit": "b" * 40, "merged": True}}))
        with self.store() as store:
            store.create_task(purpose="mixed", repository="org/repo",
                              completion_evidence=["detailed result " * 45, str(local)])
        view = build_status(db_path=self.db, service_db_path=None)["tasks"][0]
        self.assertEqual(view["stages"]["publication"], "merged")

    def test_publication_receipt_states_distinguish_merged_and_pushed(self):
        merged_receipt = self.root / "vault" / "merged-receipt.json"
        commit = "b" * 40
        merged_receipt.write_text(json.dumps({
            "publication_readback": {
                "repository": "org/repo", "commit": commit, "merged": True,
            },
        }))
        pushed_receipt = self.root / "vault" / "pushed-receipt.json"
        pushed_receipt.write_text(json.dumps({
            "repository": "org/repo", "stage": "pushed", "status": "published",
            "published_sha": "d" * 40,
        }))
        foreign_receipt = self.root / "vault" / "foreign-pushed-receipt.json"
        foreign_receipt.write_text(json.dumps({
            "repository": "other/repo", "stage": "pushed", "status": "published",
            "published_sha": "e" * 40,
        }))
        with self.store() as store:
            merged = store.create_task(
                purpose="merged with receipt", repository="org/repo", execution_status="completed",
                acceptance_evidence=["acceptance"], completion_evidence=[str(merged_receipt)])
            pushed = store.create_task(
                purpose="pushed with receipt", repository="org/repo", execution_status="completed",
                acceptance_evidence=["acceptance"], completion_evidence=[str(pushed_receipt)])
            foreign = store.create_task(
                purpose="foreign receipt", repository="org/repo", execution_status="completed",
                acceptance_evidence=["acceptance"], completion_evidence=[str(foreign_receipt)])
            for task in (merged, pushed, foreign):
                store.add_acceptance_evidence(task["id"], "acceptance", verified=True)

        views = {task["purpose"]: task for task in build_status(
            db_path=self.db, service_db_path=None)["tasks"]}
        self.assertEqual(views["merged with receipt"]["stages"]["publication"], "merged")
        self.assertEqual(views["pushed with receipt"]["stages"]["publication"], "published")
        self.assertEqual(views["foreign receipt"]["stages"]["publication"], "unknown")

    def test_expired_issueization_does_not_hide_running_work(self):
        with self.store() as store:
            task = store.create_task(purpose="running with expired claim", execution_status="running")
            claim = store.claim_issueization(task["id"], "batch", lease_seconds=-1)
            # Keep the claim expired and otherwise unrelated to the worker's state.
            self.assertTrue(claim["claim_expires_at"])
        view = build_status(db_path=self.db, service_db_path=None)["tasks"][0]
        self.assertIn("wait for the worker", view["next_action"])
        self.assertIn("reconcile", view["issueization_next_action"])

    def test_service_auth_failure_overrides_running_task_state(self):
        with self.store() as store:
            task = store.create_task(purpose="runtime auth failure", execution_status="running")
        service_db = self.root / ".local" / "service-auth.sqlite3"
        service_db.parent.mkdir()
        with sqlite3.connect(service_db) as conn:
            conn.executescript(SCHEMA)
            conn.execute("INSERT INTO service_jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         ("job-auth", task["id"], str(self.root / "work"), str(self.root / "run"),
                          "default", "prompt", "context", "gpt-5.6-luna", "low", 10, 1, 60,
                          "failed", 1, None, "codex login is not authenticated", "2026-01-01", "2026-01-01"))
            conn.commit()
        view = build_status(db_path=self.db, service_db_path=service_db)["tasks"][0]
        self.assertEqual(view["lifecycle"], "auth_failed")
        self.assertIn("restore the subscription", view["next_action"])

    def test_reads_current_service_schema_read_only(self):
        service_db = self.root / ".local" / "service-current.sqlite3"
        service_db.parent.mkdir()
        with sqlite3.connect(service_db) as conn:
            conn.executescript(SCHEMA)
            conn.execute("INSERT INTO service_jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         ("job-current", "task-x", str(self.root / "work"), str(self.root / "run"),
                          "default", "prompt", "context", "gpt-5.6-luna", "low", 10, 1, 60,
                          "pending", 0, None, None, "2026-01-01", "2026-01-01"))
            conn.commit()
        before = service_db.read_bytes()
        report = build_status(db_path=None, service_db_path=service_db)
        self.assertEqual(report["service"]["state"], "available")
        self.assertEqual(report["service"]["jobs"][0]["id"], "job-current")
        self.assertEqual(service_db.read_bytes(), before)

    def test_service_jobs_show_retry_hold_usage_and_errors_without_writes(self):
        service_db = self.root / ".local" / "service.sqlite3"
        service_db.parent.mkdir()
        conn = sqlite3.connect(service_db)
        conn.executescript("""
        CREATE TABLE service_jobs (
          id TEXT PRIMARY KEY, task_id TEXT, workspace TEXT, run_dir TEXT,
          resource TEXT, prompt TEXT, context TEXT, model TEXT, effort TEXT,
          timeout REAL, retry_base REAL, retry_max REAL, state TEXT,
          attempts_count INTEGER, next_attempt_at TEXT, last_error TEXT,
          created_at TEXT, updated_at TEXT);
        CREATE TABLE service_updates (
          job_id TEXT, sequence INTEGER, message TEXT, evidence_links TEXT,
          created_at TEXT, PRIMARY KEY(job_id, sequence));
        CREATE TABLE service_attempts (
          id TEXT PRIMARY KEY, job_id TEXT, attempt_number INTEGER, pid INTEGER,
          identity TEXT, run_dir TEXT, status TEXT, started_at TEXT,
          ended_at TEXT, result_json TEXT, error TEXT);
        """)
        conn.execute("INSERT INTO service_jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     ("job-retry", "task-x", str(self.root / "work"), str(self.root / "run"),
                      "resource-a", "prompt", "context", "gpt-5.6-luna", "low", 10, 1, 60,
                      "retry", 2, "2099-01-01T00:00:00+00:00", "provider timeout",
                      "2026-01-01", "2026-01-01"))
        conn.execute("INSERT INTO service_jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     ("job-hold", "task-y", str(self.root / "work"), str(self.root / "run2"),
                      "resource-b", "prompt", "context", "gpt-5.6-luna", "low", 10, 1, 60,
                      "held", 1, None, "extra-billing security hold", "2026-01-01", "2026-01-01"))
        conn.execute("INSERT INTO service_updates VALUES (?,?,?,?,?)",
                     ("job-retry", 1, "retrying", json.dumps(["vault://retry"]), "2026-01-01"))
        conn.execute("INSERT INTO service_attempts VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     ("attempt-1", "job-retry", 1, None, None, str(self.root / "run"), "failed",
                      "2026-01-01", "2026-01-01", json.dumps({"usage": {"input_tokens": 7, "output_tokens": 3}}),
                      "provider timeout"))
        conn.commit()
        before = service_db.read_bytes()
        conn.close()

        result = build_status(db_path=None, service_db_path=service_db)

        self.assertEqual(result["service"]["state"], "available")
        self.assertEqual(len(result["service"]["retries"]), 1)
        self.assertEqual(len(result["service"]["holds"]), 1)
        self.assertEqual(result["service"]["usage"]["input_tokens"], 7)
        retry_job = next(item for item in result["service"]["jobs"] if item["id"] == "job-retry")
        self.assertEqual(retry_job["updates"][0]["evidence_links"], ["vault://retry"])
        self.assertEqual(service_db.read_bytes(), before)

    def service_jobs(self, *jobs):
        db = self.root / "service-waits.sqlite3"
        with sqlite3.connect(db) as conn:
            conn.executescript(SCHEMA)
            for job_id, task_id, state, error, retry in jobs:
                conn.execute("INSERT INTO service_jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                             (job_id, task_id, str(self.root / job_id), str(self.root / "run"),
                              "default", "prompt", "context", "gpt-5.6-luna", "low", 300,
                              30, 3600, state, 1, retry, error, "2026-01-01", "2026-01-01"))
        return db

    def test_auth_blocker_is_separate_from_technical_retries_and_keeps_schedule(self):
        retry = "2099-01-01T00:00:00+00:00"
        db = self.service_jobs(("job", "task", "needs_verification",
                                "subscription login is not authenticated", retry))
        result = build_status(db_path=None, service_db_path=db)
        self.assertEqual(result["service"]["retries"], [])
        self.assertEqual(result["service"]["auth_required"][0]["next_attempt_at"], retry)
        self.assertIn("restore the subscription", result["next_actions"][0]["action"])
        self.assertIn(retry, result["next_actions"][0]["action"])

    def test_verification_auth_error_preserves_history_and_avoids_duplicate_actions(self):
        with self.store() as store:
            task = store.create_task(purpose="auth verification", execution_status="needs_verification",
                                     acceptance_evidence=["acceptance"])
        db = self.service_jobs(("job", task["id"], "needs_verification",
                                "subscription login is not authenticated", "2099-01-01T00:00:00+00:00"))
        result = build_status(db_path=self.db, service_db_path=db)
        view = result["tasks"][0]
        self.assertEqual(view["lifecycle"], "auth_failed")
        self.assertIn("2099-01-01", view["next_action"])
        self.assertFalse(view["stages"]["usable"])
        self.assertEqual(len(result["next_actions"]), 1)
        with sqlite3.connect(db) as conn:
            conn.execute("UPDATE service_jobs SET state='verifying', updated_at=?",
                         (datetime.now(timezone.utc).isoformat(),))
        refreshed = build_status(db_path=self.db, service_db_path=db)
        self.assertEqual(refreshed["service"]["auth_required"], [])
        self.assertEqual(refreshed["tasks"][0]["lifecycle"], "running")

    def test_waits_respect_holds_terminal_states_and_unrelated_diagnostics(self):
        db = self.service_jobs(
            ("hold", "held", "held", "login refused by security policy", None),
            ("perm", "denied", "blocked", "unauthorized", None),
            ("done", "done", "completed", "subscription login is not authenticated", None),
            ("gone", "gone", "cancelled", "auth_error", None),
            ("review", "review", "retry", "author feedback unavailable", None),
            ("policy", "policy", "retry", "authorization denied", None),
            ("signin", "active", "retry", "auth_error", None))
        result = build_status(db_path=None, service_db_path=db)
        for name, ids in (("holds", {"hold", "perm"}), ("retries", {"review", "policy"}),
                          ("auth_required", {"signin"})):
            with self.subTest(name=name):
                self.assertEqual({j["id"] for j in result["service"][name]}, ids)

    def test_active_hold_is_not_reported_as_a_login_or_retry(self):
        with self.store() as store:
            task = store.create_task(purpose="blocked", execution_status="running")
        db = self.service_jobs(("job", task["id"], "held", "login blocked by security", None))
        result = build_status(db_path=self.db, service_db_path=db)
        self.assertEqual(result["tasks"][0]["lifecycle"], "held")
        self.assertEqual(len(result["next_actions"]), 1)
        self.assertIn("cost", result["next_actions"][0]["action"])

    def test_permission_denied_does_not_demand_a_new_login(self):
        with self.store() as store:
            store.create_task(purpose="permission", execution_status="permission_denied")
        view = build_status(db_path=self.db, service_db_path=None)["tasks"][0]
        self.assertEqual(view["lifecycle"], "permission_denied")
        self.assertIn("permission", view["next_action"])

    def test_verified_task_keeps_next_action_when_service_has_stale_error(self):
        receipt = self.vault / "receipt.json"
        receipt.write_text(json.dumps({"publication_readback": {
            "repository": "org/repo", "commit": "a" * 40, "main": "a" * 40}}))
        with self.store() as store:
            for value in ("missing", str(receipt)):
                task = store.create_task(purpose=value, repository="org/repo",
                                         execution_status="verified", acceptance_evidence=["acceptance"],
                                         completion_evidence=[value])
                store.add_acceptance_evidence(task["id"], "acceptance", verified=True)
        original = build_status(db_path=self.db, service_db_path=None)["tasks"]
        jobs = [(str(n), task["task_id"], "completed", "not authenticated", None)
                for n, task in enumerate(original)]
        result = build_status(db_path=self.db, service_db_path=self.service_jobs(*jobs))
        self.assertEqual(result["service"]["auth_required"], [])
        for task in result["tasks"]:
            if task["purpose"] == "missing":
                self.assertEqual(task["lifecycle"], "awaiting_verification")
                self.assertNotIn("restore the subscription", task["next_action"])
            else:
                self.assertEqual(task["lifecycle"], "verified")
                self.assertEqual(task["next_action"], task["issueization_next_action"])
            self.assertIsNone(task["last_error"])

    def task_with_registry(self):
        proof = self.vault / "receipt.json"
        proof.write_text(json.dumps({"publication_readback": {
            "repository": "org/repo", "commit": "a" * 40, "main": "a" * 40}}))
        with self.store() as store:
            task = store.create_task(purpose="linked", repository="org/repo", work_unit="unit",
                                     execution_status="verified", acceptance_evidence=["ok"],
                                     completion_evidence=[str(proof)])
            store.add_acceptance_evidence(task["id"], "ok", verified=True)
        registry = LifecycleStore(self.vault / "lifecycle.json", vault_root=self.vault)
        (self.root / "work").mkdir()
        registry.register("unit", purpose="test", repository="org/repo", project_id="p",
                          host_id="local", worktree=self.root / "work", base_oid="a" * 40,
                          task_ids=[task["id"]])
        return registry

    def test_unlinked_pending_chat_blocks_only_overall_completion(self):
        registry = self.task_with_registry()
        registry.claim_chat_create("unit", "private")
        registry.update("unit", lambda unit: unit.update(task_ids=[]))
        result = build_status(db_path=self.db, lifecycle_path=registry.path)
        self.assertTrue(result["delivery_verified"])
        self.assertFalse(result["complete"])
        self.assertIn("reconcile chat create for unit", emit_status(result))

    def test_pending_chat_keeps_verified_product_separate_from_delivery(self):
        registry = self.task_with_registry()
        registry.claim_chat_create("unit", "private prompt")
        first = build_status(db_path=self.db, lifecycle_path=registry.path)
        self.assertEqual(first["tasks"][0]["chat_reconciliation"][0]["state"], "creating")
        registry.update("unit", lambda u: u["chat"].update(
            state="pending", client_thread_id="client-only", requested_prompt="private prompt"))
        before = {f.name: f.read_bytes() for f in self.vault.iterdir() if f.is_file()}
        view = build_status(db_path=self.db, lifecycle_path=registry.path)
        self.assertFalse(view["complete"])
        self.assertTrue(view["delivery_verified"])
        self.assertEqual(view["tasks"][0]["verification_gaps"], [])
        self.assertEqual(view["tasks"][0]["lifecycle"], "verified")
        self.assertEqual(view["tasks"][0]["chat_reconciliation"], [
            {"work_unit": "unit", "operation": "create", "state": "pending"}])
        self.assertNotIn("client-only", emit_status(view, as_json=True))
        self.assertNotIn("private prompt", emit_status(view, as_json=True))
        self.assertIn("reconcile chat create", emit_status(view))
        self.assertEqual(before, {f.name: f.read_bytes() for f in self.vault.iterdir() if f.is_file()})
        registry.update("unit", lambda u: u["chat"].update(state="ready", ready_thread_id="ready"))
        self.assertTrue(build_status(db_path=self.db, lifecycle_path=registry.path)["complete"])

    def test_chat_actions_recover_on_the_same_task_and_cli(self):
        from harness.runner import main
        registry = self.task_with_registry()
        registry.update("unit", lambda u: u["chat"].update(state="ready", ready_thread_id="ready"))
        for key, operation in (("handoff", "handoff"), ("archive_receipt", "archive"),
                               ("unarchive_receipt", "restore")):
            with self.subTest(key=key):
                registry.update("unit", lambda u: u["chat"].update({key: {"state": "ambiguous"}}))
                with mock.patch("sys.stdout", new_callable=io.StringIO) as output:
                    self.assertEqual(main(["status", "--db", str(self.db), "--lifecycle",
                                           str(registry.path), "--json"]), 0)
                view = json.loads(output.getvalue())
                self.assertEqual(view["sources"]["lifecycle"]["state"], "available")
                self.assertEqual(view["tasks"][0]["chat_reconciliation"][0]["operation"], operation)
                self.assertFalse(view["complete"])
                registry.update("unit", lambda u: u["chat"].update({key: None}))

    def test_requested_lifecycle_source_is_read_only_and_uncertain_on_bad_data(self):
        registry = self.task_with_registry()
        path = self.vault / "other.json"
        for content in (None, "{", '{"version":1,"work_units":{"unit":[]}}'):
            with self.subTest(content=content):
                if content is not None:
                    path.write_text(content)
                result = build_status(db_path=self.db, lifecycle_path=path)
                self.assertTrue(result["uncertain"])
                self.assertFalse(result["complete"])
                self.assertTrue(result["delivery_verified"])
                self.assertEqual(path.exists(), content is not None)
                self.assertFalse(path.with_suffix(".json.lock").exists())
        registry.update("unit", lambda u: u.update(repository="another/repo"))
        other = build_status(db_path=self.db, lifecycle_path=registry.path)
        self.assertTrue(other["uncertain"])
        self.assertFalse(other["tasks"][0]["chat_reconciliation"])
        self.assertTrue(build_status(db_path=self.db)["complete"])

    def test_missing_and_corrupt_sources_are_uncertain_without_initialization(self):
        missing = self.root / "missing.sqlite3"
        corrupt = self.root / "corrupt.sqlite3"
        corrupt.write_bytes(b"not sqlite")
        before = corrupt.read_bytes()

        result = build_status(db_path=missing, service_db_path=corrupt)

        self.assertEqual(result["sources"]["tasks"]["state"], "missing")
        self.assertEqual(result["sources"]["service"]["state"], "corrupt")
        self.assertTrue(result["uncertain"])
        self.assertFalse(missing.exists())
        self.assertEqual(corrupt.read_bytes(), before)

    def test_cli_status_uses_current_environment_without_login_shell(self):
        from harness import runner
        env_file = self.root / ".env"
        env_file.write_text("AGENTS_ROOT=%s\nAGENTS_VAULT_ROOT=%s\n" % (self.agents, self.vault))
        with mock.patch.object(runner, "terminal_environment", side_effect=AssertionError("login shell")):
            with mock.patch("sys.stdout") as output:
                self.assertEqual(runner.main([
                    "--env-file", str(env_file), "status", "--db", str(self.db), "--json",
                ]), 0)
        rendered = "".join(call.args[0] for call in output.write.call_args_list if call.args)
        self.assertIn('"read_only": true', rendered)
