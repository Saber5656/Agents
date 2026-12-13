"""Local bare-Git acceptance fixtures for scoped publication."""
import errno
import json
from pathlib import Path
import subprocess
from unittest import mock

import pytest

from harness.publication import (
    PublicationError,
    selected_diff_digest,
    selected_tree_digest,
    publish_scoped,
)
import harness.publication as publication


def test_receipt_read_error_preserves_os_cause_and_errno(tmp_path):
    receipt = tmp_path / "publication.json"
    with mock.patch.object(publication.os, "open", side_effect=OSError(errno.EACCES, "Permission denied")):
        with pytest.raises(PublicationError, match=r"EACCES") as raised:
            publication._read_json(receipt)
    assert raised.value.__cause__.errno == errno.EACCES
    assert "Permission denied" in str(raised.value)


def test_receipt_read_error_distinguishes_malformed_json(tmp_path):
    receipt = tmp_path / "publication.json"
    receipt.write_text("{not-json")
    with pytest.raises(PublicationError, match="malformed JSON") as raised:
        publication._read_json(receipt)
    assert raised.value.__cause__.__class__.__name__ == "JSONDecodeError"


def test_missing_receipt_reports_enoent_for_restart_diagnosis(tmp_path):
    with pytest.raises(PublicationError, match=r"ENOENT"):
        publication._read_json(tmp_path / "missing-publication.json")


def git(cwd, *args):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.fixture
def fixture(tmp_path):
    canonical = tmp_path / "canonical"
    canonical.mkdir()
    git(canonical, "init", "-b", "main")
    git(canonical, "config", "user.name", "Fixture")
    git(canonical, "config", "user.email", "fixture@example.invalid")
    (canonical / "src").mkdir()
    (canonical / "src" / "selected.txt").write_text("before\n")
    (canonical / "src" / "unrelated.txt").write_text("untouched\n")
    git(canonical, "add", ".")
    git(canonical, "commit", "-m", "base")
    remote = tmp_path / "origin.git"
    git(tmp_path, "init", "--bare", str(remote))
    git(canonical, "remote", "add", "origin", str(remote))
    git(canonical, "push", "origin", "main")
    base = git(canonical, "rev-parse", "HEAD")
    worktree = tmp_path / "task"
    git(canonical, "worktree", "add", "-b", "task/selected", str(worktree), base)
    vault = tmp_path / "vault"
    vault.mkdir()
    return canonical, worktree, remote, vault, base


def review(*, diff_digest=None, reviewed_head=None, applied=True):
    return {
        "status": "complete",
        "reviewed": True,
        "reviewed_diff_digest": diff_digest,
        "reviewed_head": reviewed_head,
        "findings_complete": True,
        "decisions": [{
            "finding_id": "finding-1",
            "decision": "adopt",
            "reason": "The selected change is required by the task.",
            "evidence": ["vault://review/receipt.json"],
            "applied": applied,
            "applied_evidence": ["vault://review/applied.json"] if applied else [],
        }],
    }


def make_spec(canonical, worktree, remote, vault, base, *, ci=None):
    files = ["src/selected.txt"]
    diff_digest = selected_diff_digest(worktree, base, files)
    return {
        "repository": "Saber5656/Agents",
        "canonical_repo": str(canonical),
        "task_worktree": str(worktree),
        "files": files,
        "preimage_digest": selected_tree_digest(canonical, files),
        "diff_digest": diff_digest,
        "review": review(diff_digest=diff_digest, reviewed_head=git(worktree, "rev-parse", "HEAD")),
        "commit_message": "Publish selected task change",
        "immutable_base": base,
        "vault_receipt": str(vault / "publication.json"),
        "remote": str(remote),
        "ci": ci,
    }


def resume_via_service(spec):
    from harness.service import ServiceStore
    store = mock.Mock()
    store.tasks.agents_root = spec["canonical_repo"]
    store._publication_receipt_path.return_value = Path(spec["vault_receipt"])
    with mock.patch.object(publication, "_authorized_github_remote", return_value=True):
        return ServiceStore._resume_pending_publication(
            store, {"workspace": spec["task_worktree"]}, {"repository": spec["repository"]}, spec)


def test_publish_selected_files_and_read_back_remote(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    (worktree / "keep-untracked.txt").write_text("preserve\n")
    result = publish_scoped(make_spec(canonical, worktree, remote, vault, base))
    assert result["status"] == "published"
    published = result["published_sha"]
    assert git(canonical, "rev-parse", "HEAD") == published
    assert git(tmp_path := remote, "rev-parse", "refs/heads/main") == published
    assert (worktree / "keep-untracked.txt").read_text() == "preserve\n"
    assert json.loads((vault / "publication.json").read_text())["status"] == "published"


def test_privacy_rejection_leaves_worktree_and_main_unchanged(fixture):
    canonical, worktree, remote, vault, base = fixture
    before = git(canonical, "rev-parse", "HEAD")
    (worktree / "src" / "selected.txt").write_text("github_pat_" + "x" * 30 + "\n")
    with pytest.raises(PublicationError, match="privacy"):
        publish_scoped(make_spec(canonical, worktree, remote, vault, base))
    assert git(canonical, "rev-parse", "HEAD") == before
    assert git(worktree, "diff", "--cached") == ""


def test_publish_allows_ordinary_hyphenated_words_with_key_prefix_suffix(fixture):
    canonical, worktree, remote, vault, base = fixture
    content = "Reviewed task-owned notes use disk-backed storage and mask-like labels.\n"
    (worktree / "src" / "selected.txt").write_text(content)
    result = publish_scoped(make_spec(canonical, worktree, remote, vault, base))
    assert result["status"] == "published"
    assert (canonical / "src" / "selected.txt").read_text() == content
    assert git(remote, "rev-parse", "refs/heads/main") == result["published_sha"]


def test_privacy_still_rejects_a_standalone_provider_key(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("Credential: " + "sk" + "-" + "x" * 32)
    with pytest.raises(PublicationError, match="privacy"):
        publish_scoped(make_spec(canonical, worktree, remote, vault, base))
    assert git(remote, "rev-parse", "refs/heads/main") == base
    assert git(canonical, "rev-parse", "HEAD") == base


def test_privacy_rejects_private_key_and_generic_secret_assignments(fixture):
    canonical, worktree, remote, vault, base = fixture
    selected = worktree / "src" / "selected.txt"
    for index, value in enumerate(("-----BEGIN OPENSSH PRIVATE KEY-----\n", "api_key=secret-value-1234\n")):
        selected.write_text(value)
        spec = make_spec(canonical, worktree, remote, vault, base)
        spec["vault_receipt"] = str(vault / f"privacy-{index}.json")
        with pytest.raises(PublicationError, match="privacy"):
            publish_scoped(spec)


def test_unrelated_dirty_canonical_is_preserved_and_published(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    (canonical / "src" / "unrelated.txt").write_text("local edit\n")
    git(canonical, "add", "src/unrelated.txt")
    (canonical / "local.txt").write_text("keep local\n")
    before_status = git(canonical, "status", "--porcelain")
    result = publish_scoped(make_spec(canonical, worktree, remote, vault, base))
    assert result["status"] == "published"
    assert (canonical / "src" / "unrelated.txt").read_text() == "local edit\n"
    assert (canonical / "local.txt").read_text() == "keep local\n"
    assert git(canonical, "status", "--porcelain") == before_status


def test_review_evidence_is_invalidated_when_affected_file_changes_after_review(fixture):
    canonical, worktree, remote, vault, base = fixture
    selected = worktree / "src" / "selected.txt"
    selected.write_text("reviewed change\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    reviewed_digest = spec["review"]["reviewed_diff_digest"]
    # The source changed after the review/test evidence was captured.  The
    # stale review must not authorize a publication of the new selected bytes.
    selected.write_text("changed after review\n")
    with pytest.raises(PublicationError, match="selected-file diff changed"):
        publish_scoped(spec)
    assert spec["review"]["reviewed_diff_digest"] == reviewed_digest
    assert git(canonical, "rev-parse", "HEAD") == base
    assert git(worktree, "diff", "--cached") == ""


def test_unrelated_document_change_reuses_selected_review_evidence(fixture):
    canonical, worktree, remote, vault, base = fixture
    selected = worktree / "src" / "selected.txt"
    selected.write_text("reviewed change\n")
    spec = make_spec(canonical, worktree, remote, vault, base,
                     ci={"expected_sha": "not-observed", "status": "pending"})
    unrelated = canonical / "docs" / "local-note.md"
    unrelated.parent.mkdir()
    unrelated.write_text("local documentation edit\n")
    before_digest = spec["review"]["reviewed_diff_digest"]
    result = publish_scoped(spec)
    assert result["status"] == "pending"
    assert result["review"]["reviewed_diff_digest"] == before_digest
    assert unrelated.read_text() == "local documentation edit\n"
    assert git(canonical, "rev-parse", "HEAD") == result["published_sha"]


def test_skipped_ci_observation_is_not_success(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("reviewed change\n")
    result = publish_scoped(make_spec(canonical, worktree, remote, vault, base,
                                      ci={"provider": "fixture"}) | {
                                          "ci_observer": lambda sha: {
                                              "head_sha": sha, "status": "skipped"
                                          }
                                      })
    assert result["status"] == "pending"


def test_selected_dirty_canonical_is_rejected_before_publication(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    (canonical / "src" / "selected.txt").write_text("local collision\n")
    with pytest.raises(PublicationError, match="selected"):
        publish_scoped(spec)
    assert git(canonical, "rev-parse", "HEAD") == base
    assert (canonical / "src" / "selected.txt").read_text() == "local collision\n"


def test_incomplete_review_blocks_before_git_mutation(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    spec["review"] = {"status": "incomplete", "decisions": []}
    with pytest.raises(PublicationError, match="review"):
        publish_scoped(spec)
    assert git(canonical, "rev-parse", "HEAD") == base


def test_zero_finding_review_can_publish_when_review_is_bound(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    diff_digest = spec["diff_digest"]
    spec["review"] = {
        "status": "complete",
        "reviewed": True,
        "reviewed_diff_digest": diff_digest,
        "reviewed_head": git(worktree, "rev-parse", "HEAD"),
        "findings_complete": True,
        "findings": [],
        "decisions": [],
    }
    result = publish_scoped(spec)
    assert result["status"] == "published"
    assert git(canonical, "rev-parse", "HEAD") == result["published_sha"]


def test_empty_decisions_without_explicit_zero_findings_remain_blocked(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    spec["review"].update({"decisions": [], "findings_complete": True})
    with pytest.raises(PublicationError, match="empty review decisions"):
        publish_scoped(spec)
    assert git(canonical, "rev-parse", "HEAD") == base


def test_pending_ci_does_not_claim_published(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    result = publish_scoped(make_spec(canonical, worktree, remote, vault, base,
                                      ci={"expected_sha": "wrong", "status": "pending"}))
    assert result["status"] == "pending"
    assert result["published_sha"] == git(canonical, "rev-parse", "HEAD")
    resumed = publish_scoped(make_spec(canonical, worktree, remote, vault, base,
                                       ci={"expected_sha": "wrong", "status": "pending"}))
    assert resumed["status"] == "pending"
    assert resumed["published_sha"] == result["published_sha"]


def test_repository_workflow_without_observed_checks_remains_pending():
    github = mock.Mock()
    github.api.return_value = {"total_count": 1}
    github.check_runs.return_value = []
    with mock.patch("harness.delivery.GitHub", return_value=github):
        assert publication._github_ci_status("Saber5656/Agents", "https://github.com/Saber5656/Agents.git", "a" * 40) == "pending"


def test_scp_github_remote_is_observed_as_production_not_local():
    github = mock.Mock()
    github.api.side_effect = [{"total_count": 1}, {"total_count": 0}]
    github.check_runs.return_value = [{"name": "test", "conclusion": "SUCCESS"}]
    github.required_checks.return_value = [{"context": "test", "app_id": None}]
    with mock.patch("harness.delivery.GitHub", return_value=github):
        assert publication._github_ci_status(
            "Saber5656/Agents", "git@github.com:Saber5656/Agents.git", "a" * 40
        ) == "success"
    github.assert_not_called()


def test_unauthorized_github_remote_cannot_be_treated_as_local(fixture):
    canonical, worktree, remote, vault, base = fixture
    spec = make_spec(canonical, worktree, remote, vault, base)
    spec["remote"] = "git@github.com:attacker/Agents.git"
    with pytest.raises(PublicationError, match="authorized GitHub"):
        publication.publish_scoped(spec)


def test_required_check_must_be_present_and_successful():
    github = mock.Mock()
    github.api.return_value = {"total_count": 1}
    github.required_checks.return_value = [{"context": "test", "app_id": None}]
    github.check_runs.return_value = [{"name": "lint", "conclusion": "SUCCESS"}]
    with mock.patch("harness.delivery.GitHub", return_value=github):
        assert publication._github_ci_status("Saber5656/Agents", "https://github.com/Saber5656/Agents.git", "a" * 40) == "pending"
    github.check_runs.return_value = [{"name": "test", "conclusion": "FAILURE"}]
    with mock.patch("harness.delivery.GitHub", return_value=github):
        assert publication._github_ci_status("Saber5656/Agents", "https://github.com/Saber5656/Agents.git", "a" * 40) == "failed"


def test_in_progress_check_with_null_conclusion_is_pending():
    github = mock.Mock()
    github.api.return_value = {"total_count": 1}
    github.required_checks.return_value = [{"context": "test", "app_id": None}]
    github.check_runs.return_value = [{"name": "test", "status": "in_progress", "conclusion": None}]
    with mock.patch("harness.delivery.GitHub", return_value=github):
        assert publication._github_ci_status(
            "Saber5656/Agents", "git@github.com:Saber5656/Agents.git", "a" * 40
        ) == "pending"


def test_required_neutral_or_skipped_check_does_not_satisfy_protection():
    github = mock.Mock()
    github.api.return_value = {"total_count": 1}
    github.required_checks.return_value = [{"context": "test", "app_id": 7}]
    for conclusion in ("NEUTRAL", "SKIPPED"):
        github.check_runs.return_value = [{"name": "test", "conclusion": conclusion,
                                           "app": {"id": 7}}]
        with mock.patch("harness.delivery.GitHub", return_value=github):
            assert publication._github_ci_status(
                "Saber5656/Agents", "git@github.com:Saber5656/Agents.git", "a" * 40
            ) == "failed"


def test_selected_new_file_is_published_and_receipt_is_idempotent(fixture):
    canonical, worktree, remote, vault, base = fixture
    new_file = worktree / "src" / "new.txt"
    new_file.write_text("new source\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    spec["files"] = ["src/selected.txt", "src/new.txt"]
    spec["preimage_digest"] = selected_tree_digest(canonical, spec["files"])
    spec["diff_digest"] = selected_diff_digest(worktree, base, spec["files"])
    spec["review"]["reviewed_diff_digest"] = spec["diff_digest"]
    first = publish_scoped(spec)
    second = publish_scoped(spec)
    assert first["published_sha"] == second["published_sha"]
    assert git(canonical, "show", "--format=", "--name-only", first["published_sha"]) .splitlines() == ["src/new.txt"]


def test_explicit_remote_mismatch_is_rejected_before_commit(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    spec["remote"] = str(vault / "wrong.git")
    with pytest.raises(PublicationError, match="remote"):
        publish_scoped(spec)
    assert git(worktree, "diff", "--cached") == ""


def test_preimage_digest_distinguishes_missing_mode_and_symlink(fixture):
    canonical, worktree, remote, vault, base = fixture
    missing = selected_tree_digest(canonical, ["src/absent.txt"])
    (canonical / "src" / "absent.txt").write_text("<missing>")
    assert selected_tree_digest(canonical, ["src/absent.txt"]) != missing
    link = canonical / "src" / "link.txt"
    link.symlink_to("selected.txt")
    with pytest.raises(PublicationError, match="symlink"):
        selected_tree_digest(canonical, ["src/link.txt"])


def test_plain_ci_claim_is_not_accepted_as_observed_success(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base,
                     ci={"expected_sha": "will-match", "status": "success"})
    result = publish_scoped(spec)
    assert result["status"] == "pending"


def test_intermediate_secret_is_rejected_even_when_removed_before_publish(fixture):
    canonical, worktree, remote, vault, base = fixture
    selected = worktree / "src" / "selected.txt"
    selected.write_text("github_pat_" + "x" * 30 + "\n")
    git(worktree, "add", "src/selected.txt")
    git(worktree, "commit", "-m", "temporary secret")
    selected.write_text("after\n")
    git(worktree, "add", "src/selected.txt")
    git(worktree, "commit", "-m", "remove temporary secret")
    spec = make_spec(canonical, worktree, remote, vault, base)
    spec["review"]["reviewed_head"] = git(worktree, "rev-parse", "HEAD")
    with pytest.raises(PublicationError, match="privacy"):
        publish_scoped(spec)


def test_ci_observer_must_match_published_sha(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    observed = []
    def observe(sha):
        observed.append(sha)
        return {"head_sha": sha, "status": "success"}
    result = publish_scoped(make_spec(canonical, worktree, remote, vault, base,
                                      ci={"provider": "github"}) | {"ci_observer": observe})
    assert result["status"] == "published"
    assert observed == [result["published_sha"]]


def test_review_must_record_applied_evidence_for_adopted_finding(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    spec["review"]["decisions"][0]["applied"] = False
    spec["review"]["decisions"][0]["applied_evidence"] = []
    with pytest.raises(PublicationError, match="applied-fix"):
        publish_scoped(spec)


def test_merge_then_receipt_failure_resumes_without_duplicate_commit(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    import harness.publication as publication
    original = publication._save
    interrupted = {"value": False}
    def fail_after_merge(path, payload):
        if payload.get("stage") == "main_synced" and not interrupted["value"]:
            interrupted["value"] = True
            raise RuntimeError("simulated interruption")
        return original(path, payload)
    with mock.patch.object(publication, "_save", side_effect=fail_after_merge):
        with pytest.raises(RuntimeError):
            publish_scoped(spec)
    assert git(canonical, "rev-parse", "HEAD") != base
    resumed = publish_scoped(spec)
    assert resumed["status"] == "published"
    assert git(remote, "rev-parse", "refs/heads/main") == resumed["published_sha"]


def test_commit_then_receipt_failure_reconciles_existing_task_commit(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    import harness.publication as publication
    original = publication._save
    interrupted = {"value": False}
    def fail_after_commit(path, payload):
        if payload.get("stage") == "committed" and not interrupted["value"]:
            interrupted["value"] = True
            raise RuntimeError("simulated interruption")
        return original(path, payload)
    with mock.patch.object(publication, "_save", side_effect=fail_after_commit):
        with pytest.raises(RuntimeError):
            publish_scoped(spec)
    task_head = git(worktree, "rev-parse", "HEAD")
    resumed = publish_scoped(spec)
    assert resumed["status"] == "published"
    assert resumed["published_sha"] == task_head


def test_resume_rechecks_origin_binding_before_push(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base,
                     ci={"expected_sha": "wrong", "status": "pending"})
    first = publish_scoped(spec)
    wrong = vault / "wrong-origin.git"
    git(tmp_path := vault, "init", "--bare", str(wrong))
    git(canonical, "remote", "set-url", "origin", str(wrong))
    with pytest.raises(PublicationError, match="origin"):
        publish_scoped(spec)
    assert first["status"] == "pending"


def test_staged_file_change_is_detected_before_commit(fixture):
    canonical, worktree, remote, vault, base = fixture
    selected = worktree / "src" / "selected.txt"
    selected.write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    import harness.publication as publication
    original = publication._run
    def race(cwd, *args, **kwargs):
        result = original(cwd, *args, **kwargs)
        if args[:2] == ("add", "--"):
            selected.write_text("changed after staging\n")
        return result
    with mock.patch.object(publication, "_run", side_effect=race):
        with pytest.raises(PublicationError, match="after staging"):
            publish_scoped(spec)
    assert git(canonical, "rev-parse", "HEAD") == base


def test_published_receipt_rechecks_current_checkout(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    first = publish_scoped(spec)
    (canonical / "post.txt").write_text("changed\n")
    git(canonical, "add", "post.txt")
    git(canonical, "commit", "-m", "unrelated local change")
    with pytest.raises(PublicationError):
        publish_scoped(spec)


def test_published_receipt_does_not_hide_new_pending_ci(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    first = publish_scoped(spec)
    assert first["status"] == "published"
    resumed = publish_scoped(spec | {"ci": {"provider": "github"}})
    assert resumed["status"] == "pending"
    assert json.loads((vault / "publication.json").read_text())["status"] == "pending"


def test_pending_receipt_reconciles_when_main_has_an_unrelated_advance(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base,
                     ci={"provider": "github"})
    first = publish_scoped(spec)
    assert first["status"] == "pending"
    (canonical / "src" / "unrelated.txt").write_text("parallel\n")
    git(canonical, "add", "src/unrelated.txt")
    git(canonical, "commit", "-m", "parallel publication")
    git(canonical, "push", "origin", "main")
    resumed = publish_scoped(spec)
    assert resumed["status"] == "pending"
    assert resumed["published_sha"] == first["published_sha"]
    assert git(canonical, "rev-parse", "HEAD") != resumed["published_sha"]


def test_ci_resume_allows_refreshed_review_evidence_for_same_binding(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base,
                     ci={"provider": "github"})
    first = publish_scoped(spec)
    refreshed = dict(spec)
    refreshed["review"] = json.loads(json.dumps(spec["review"]))
    refreshed["review"]["decisions"][0]["reason"] = "same decision, new host observation wording"
    refreshed["review"]["decisions"][0]["evidence"] = ["vault://review/refreshed"]
    resumed = publish_scoped(refreshed)
    assert first["status"] == resumed["status"] == "pending"


def test_ci_resume_rejects_changed_review_decision(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base,
                     ci={"provider": "github"})
    publish_scoped(spec)
    changed = dict(spec)
    changed["review"] = json.loads(json.dumps(spec["review"]))
    changed["review"]["decisions"][0]["decision"] = "reject"
    with pytest.raises(PublicationError, match="different publication unit"):
        publish_scoped(changed)


def test_push_uses_reviewed_sha_from_task_before_sync_and_omits_tags(fixture):
    canonical, worktree, remote, vault, base = fixture
    git(canonical, "config", "push.followTags", "true")
    git(canonical, "tag", "-am", "local only", "local-only", base)
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    original = publication._run
    pushes = []

    def observe(cwd, *args, **kwargs):
        if "push" in args:
            pushes.append((cwd, args[-1], git(canonical, "rev-parse", "HEAD")))
        return original(cwd, *args, **kwargs)

    with mock.patch.object(publication, "_run", side_effect=observe):
        result = publish_scoped(spec)
    assert pushes == [(worktree, f"{result['published_sha']}:refs/heads/main", base)]
    assert git(remote, "for-each-ref", "--format=%(refname)") == "refs/heads/main"
    assert git(worktree, "branch", "--show-current") == "task/selected"


@pytest.mark.parametrize("accepted", [False, True])
def test_retry_reconciles_interrupted_push_before_canonical_sync(fixture, accepted):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    original = publication._run

    def interrupt(cwd, *args, **kwargs):
        if "push" in args:
            if accepted:
                original(cwd, *args, **kwargs)
            raise KeyboardInterrupt
        return original(cwd, *args, **kwargs)

    with mock.patch.object(publication, "_run", side_effect=interrupt):
        with pytest.raises(KeyboardInterrupt):
            publish_scoped(spec)
    task_head = git(worktree, "rev-parse", "HEAD")
    assert git(canonical, "rev-parse", "HEAD") == base
    assert git(remote, "rev-parse", "refs/heads/main") == (task_head if accepted else base)
    with mock.patch.object(publication, "_run", wraps=original) as run:
        resumed = resume_via_service(spec)
        assert resumed and resumed["published_sha"] == task_head
    pushes = [call.args for call in run.call_args_list if "push" in call.args]
    assert len(pushes) == (0 if accepted else 1)
    if pushes:
        assert pushes[0][0] == worktree
        assert pushes[0][-1] == f"{task_head}:refs/heads/main"
    assert git(canonical, "rev-parse", "HEAD") == task_head


@pytest.mark.parametrize("stale", [False, True])
def test_failed_or_stale_push_keeps_canonical_at_base(fixture, stale):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    if stale:
        # A rollback remains an ancestor of the task, so a plain push would
        # succeed even though the advertised main is no longer the base.
        git(remote, "update-ref", "-d", "refs/heads/main")
    else:
        hook = remote / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
    result = publish_scoped(spec)
    assert result["status"] == "incomplete"
    assert result["stage"] == "push_unknown"
    assert git(canonical, "rev-parse", "HEAD") == base
    assert git(remote, "for-each-ref", "--format=%(objectname)", "refs/heads/main") == ("" if stale else base)


@pytest.mark.parametrize("invalid", ["release", "push_urls", "foreign_task"])
def test_invalid_publication_ownership_or_origin_is_rejected(fixture, invalid):
    canonical, worktree, remote, vault, base = fixture
    if invalid == "release":
        git(worktree, "branch", "-m", "release")
    elif invalid == "push_urls":
        for path in (remote, vault / "other.git"):
            git(canonical, "config", "--add", "remote.origin.pushurl", str(path))
    else:
        worktree = vault / "foreign"
        git(vault, "clone", "--branch", "main", str(remote), str(worktree))
        git(worktree, "checkout", "-b", "task/foreign")
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    with pytest.raises(PublicationError, match="task branch|origin|worktree"):
        publish_scoped(spec)
    assert git(worktree, "rev-parse", "HEAD") == base
    assert git(canonical, "rev-parse", "HEAD") == base
    assert git(remote, "rev-parse", "refs/heads/main") == base


def test_confirmed_remote_survives_canonical_sync_failure(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    original = publication._run

    def fail_sync(cwd, *args, **kwargs):
        if cwd == canonical and args[0] == "merge":
            raise PublicationError("simulated local sync failure")
        return original(cwd, *args, **kwargs)

    with mock.patch.object(publication, "_run", side_effect=fail_sync):
        with pytest.raises(PublicationError, match="local sync failure"):
            publish_scoped(spec)
    task_head = git(worktree, "rev-parse", "HEAD")
    receipt = json.loads((vault / "publication.json").read_text())
    assert receipt["status"] == "incomplete"
    assert receipt["stage"] == "remote_published"
    assert receipt["published_sha"] == git(remote, "rev-parse", "refs/heads/main") == task_head
    assert git(canonical, "rev-parse", "HEAD") == base
    git(worktree, "branch", "-m", "task/replacement")
    with pytest.raises(PublicationError, match="owns the receipt commit"):
        publish_scoped(spec)
    assert git(canonical, "rev-parse", "HEAD") == base
    git(worktree, "branch", "-m", "task/selected")
    with mock.patch.object(publication, "_run", wraps=original) as run:
        resumed = resume_via_service(spec)
        assert resumed and resumed["published_sha"] == task_head
    assert all("push" not in call.args for call in run.call_args_list)


def test_legacy_main_synced_receipt_retries_via_task_sha(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("after\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    original = publication._run

    def reject(cwd, *args, **kwargs):
        if "push" in args:
            raise PublicationError("simulated push failure")
        return original(cwd, *args, **kwargs)

    with mock.patch.object(publication, "_run", side_effect=reject):
        result = publish_scoped(spec)
    task_head = result["task_head"]
    git(canonical, "merge", "--ff-only", task_head)
    result.update(stage="main_synced", main_sha=task_head)
    result.pop("task_branch", None)
    (vault / "publication.json").write_text(json.dumps(result))
    with mock.patch.object(publication, "_run", wraps=original) as run:
        resumed = resume_via_service(spec)
        assert resumed and resumed["published_sha"] == task_head
    pushes = [call.args for call in run.call_args_list if "push" in call.args]
    assert len(pushes) == 1
    assert pushes[0][0] == worktree
    assert pushes[0][-1] == f"{task_head}:refs/heads/main"


def test_publication_runs_static_checks_before_pushing_or_syncing(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / 'src' / 'selected.txt').write_text('whitespace defect   \n')
    with pytest.raises(PublicationError, match='static'):
        publish_scoped(make_spec(canonical, worktree, remote, vault, base))
    assert git(canonical, 'rev-parse', 'HEAD') == git(remote, 'rev-parse', 'main') == base


def test_readback_requires_the_exact_branch_even_with_suffix_collisions(fixture):
    canonical, _, remote, _, base = fixture
    git(remote, "update-ref", "refs/tags/v1/refs/heads/main", base)
    git(remote, "update-ref", "-d", "refs/heads/main")
    assert publication._remote_sha(canonical) is None


def test_remote_match_does_not_skip_static_checks_on_a_fresh_receipt(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("bad trailing whitespace  \n")
    git(worktree, "commit", "-am", "Publish selected task change")
    git(worktree, "push", "origin", "HEAD:refs/heads/main")
    spec = make_spec(canonical, worktree, remote, vault, base)
    with pytest.raises(PublicationError, match="static checks failed"):
        publish_scoped(spec)
    assert git(canonical, "rev-parse", "HEAD") == base


def test_exact_base_checked_even_if_main_is_removed_during_push(fixture):
    canonical, worktree, remote, vault, base = fixture
    (worktree / "src" / "selected.txt").write_text("approved\n")
    spec = make_spec(canonical, worktree, remote, vault, base)
    original = publication._run

    def remove_before_push(cwd, *args, **kwargs):
        if "push" in args:
            git(remote, "update-ref", "-d", "refs/heads/main", base)
        return original(cwd, *args, **kwargs)

    with mock.patch.object(publication, "_run", side_effect=remove_before_push):
        result = publish_scoped(spec)
    assert result["status"] == "incomplete" and result["stage"] == "push_unknown"
    assert git(remote, "for-each-ref", "--format=%(objectname)", "refs/heads/main") == ""
    assert git(canonical, "rev-parse", "HEAD") == base


def test_history_rechecks_a_merge_even_if_its_side_parent_was_already_public(fixture):
    _, worktree, _, _, _ = fixture
    path = worktree / "src" / "selected.txt"
    path.write_text("/" + "home" + "/fixture/previous\n")
    git(worktree, "commit", "-am", "earlier version")
    side = git(worktree, "rev-parse", "HEAD")
    path.write_text("safe\n")
    git(worktree, "commit", "-am", "clean base")
    base = git(worktree, "rev-parse", "HEAD")
    merge = git(worktree, "commit-tree", side + "^{tree}", "-p", base, "-p", side, "-m", "bring back file")
    head = git(worktree, "commit-tree", base + "^{tree}", "-p", merge, "-p", base, "-m", "restore clean tree")
    with pytest.raises(PublicationError, match="privacy"):
        publication._privacy_history(worktree, base, head, ["src/selected.txt"])


def test_history_can_remove_an_existing_path(fixture):
    _, worktree, _, _, _ = fixture
    path = worktree / "src" / "selected.txt"
    path.write_text("/" + "home" + "/fixture/previous\n")
    git(worktree, "commit", "-am", "old version")
    base = git(worktree, "rev-parse", "HEAD")
    path.write_text("clean\n")
    git(worktree, "commit", "-am", "remove historical example")
    publication._privacy_history(worktree, base, git(worktree, "rev-parse", "HEAD"), ["src/selected.txt"])


def test_history_ignores_retired_filenames_but_checks_new_names(fixture):
    _, worktree, _, _, _ = fixture
    name = "gh" + "p_" + "example"
    (worktree / name).write_text("old")
    git(worktree, "add", name)
    git(worktree, "commit", "-m", "previous example")
    base = git(worktree, "rev-parse", "HEAD")
    git(worktree, "rm", name)
    git(worktree, "commit", "-m", "remove example")
    cleaned = git(worktree, "rev-parse", "HEAD")
    publication._privacy_history(worktree, base, cleaned, [name])
    git(worktree, "mv", "src/selected.txt", name)
    git(worktree, "commit", "-m", "rename another file")
    with pytest.raises(PublicationError, match="privacy"):
        publication._privacy_history(worktree, cleaned, git(worktree, "rev-parse", "HEAD"), [name])
