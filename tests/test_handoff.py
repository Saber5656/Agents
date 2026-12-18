"""Entry, consultation and final review are independent of tool supervision."""
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness import handoff as h

ORDER = "目的：下書きだけを作成。\n送信しない。"
READY = {"decision": "ready", "text": ORDER}
ASK = {"decision": "ask", "text": "どなた宛てですか？"}
PASS = {"verdict": "pass", "quote": "", "issue": ""}
REVISE = {"verdict": "revise", "quote": "送信しました", "issue": "送信禁止に反している"}


def approve(r):
    return re.search(r"実行 [0-9]{6}", r["systemMessage"])[0]


class HandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.gemini = self.start("gemini", READY)
        self.deepseek = self.start("deepseek", PASS)
        self.n = 0

    def start(self, name, result):
        mock = patch.object(h, name, return_value=result)
        self.addCleanup(mock.stop)
        return mock.start()

    def submit(self, text, session="s", cwd="/workspace"):
        self.n += 1
        return h.handle(dict(hook_event_name="UserPromptSubmit", session_id=session,
                             turn_id=str(self.n), prompt=text, cwd=cwd), self.root)

    def stop(self, text="下書きです。", turn=None, active=False):
        return h.handle(dict(hook_event_name="Stop", session_id="s", turn_id=turn or str(self.n),
                             last_assistant_message=text, stop_hook_active=active), self.root)

    def test_exact_conversation_until_explicit_release(self):
        self.gemini.side_effect = [ASK, READY]
        r = self.submit("先方に連絡を。")
        self.assertEqual(r["decision"], "block")
        self.assertEqual(r["reason"], ASK["text"])
        self.assertEqual(self.submit("実行")["decision"], "block")
        r = self.submit("A社、下書きだけ。")
        self.assertEqual(r["decision"], "block")
        self.assertEqual(r["reason"], ORDER)
        self.assertIn(ASK["text"], str(self.gemini.call_args))
        self.assertIn("先方", str(self.gemini.call_args))
        self.assertEqual(self.submit(approve(r)), {"hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit", "additionalContext": ORDER}})
        self.assertEqual(self.gemini.call_count, 2)
        self.deepseek.assert_not_called()
        for name in ("PreToolUse", "PostToolUse", "SessionStart"):
            self.assertEqual(h.handle({"hook_event_name": name}, self.root), {})
        self.assertFalse(self.stop().get("decision"))
        self.deepseek.assert_called_once_with(ORDER, "下書きです。")
        self.assertEqual(self.submit("実行")["decision"], "block")

    def test_session_and_cwd_isolation_cancel_and_expiry(self):
        code = approve(self.submit("draft"))
        self.assertEqual(self.submit(code, "other")["decision"], "block")
        self.assertEqual(self.submit(code, cwd="/another")["decision"], "block")
        self.assertEqual(self.submit("取消")["decision"], "block")
        self.assertEqual(self.submit("実行")["decision"], "block")
        code = approve(self.submit("draft"))
        for path in self.root.glob("*.json"):
            os.utime(path, (1, 1))
        self.assertEqual(self.submit(code)["decision"], "block")

    def test_stale_confirmation_cannot_approve_an_unseen_replacement(self):
        old = approve(self.submit("draft"))
        new = approve(self.submit("change"))
        for invalid in (old, "実行"):
            self.assertEqual(self.submit(invalid)["decision"], "block")
        self.assertIn("hookSpecificOutput", self.submit(new))
        self.assertEqual(self.submit(new)["decision"], "block")

    def test_failed_change_cannot_release_old_plan(self):
        code = approve(self.submit("draft"))
        self.gemini.side_effect = TimeoutError("private-provider-diagnostic")
        result = self.submit("do not send")
        self.assertEqual(result["decision"], "block")
        self.assertNotIn("private-provider", str(result))
        self.assertEqual(self.submit(code)["decision"], "block")
        self.gemini.side_effect = None
        self.submit("Use Acme")
        self.assertIn("do not send", str(self.gemini.call_args))

    def test_no_secret_transfer_or_storage(self):
        draft = self.submit("password=not-a-real-secret")
        self.assertNotIn("not-a-real-secret", str(self.gemini.call_args))
        for p in self.root.glob("*.json"):
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            self.assertNotIn("not-a-real-secret", p.read_text())
        self.submit(approve(draft))
        self.stop("token=not-a-real-secret")
        self.assertNotIn("not-a-real-secret", str(self.deepseek.call_args))

    def test_review_only_for_released_turn_and_at_most_one_correction(self):
        draft = self.submit("draft")
        self.stop()
        self.deepseek.assert_not_called()
        self.submit(approve(draft))
        self.deepseek.return_value = REVISE
        r = self.stop("送信しました。")
        self.assertEqual(r["decision"], "block")
        self.assertIn(REVISE["issue"], r["reason"])
        self.assertNotIn("decision", self.stop("送信しました。", active=True))
        self.assertEqual(self.deepseek.call_count, 2)

    def test_unavailable_reviewer_is_visible_and_never_an_approval(self):
        self.submit(approve(self.submit("draft")))
        self.deepseek.side_effect = TimeoutError("private-provider-diagnostic")
        r = self.stop()
        self.assertIn("DeepSeek", r["systemMessage"])
        self.assertNotIn("private-provider", str(r))
        self.assertNotIn("decision", r)

    def test_gemini_wrong_model_or_tool_activity_invalidates_output(self):
        events = [{"event": "init", "init": {"model": h.MODEL}},
                  {"event": "result", "result": {"status": "SUCCESS", "structured_output": READY}}]
        def parse(rows):
            return h.parse_stream("\n".join(map(json.dumps, rows)))
        self.assertEqual(parse(events), READY)
        with self.assertRaises(ValueError):
            parse([events[0], {"event": "step_update", "step_update": {"step_type": "run_command"}},
                   events[1]])
        events[0]["init"]["model"] = "other"
        with self.assertRaises(ValueError):
            parse(events)


class ProfileTests(unittest.TestCase):
    def test_only_managed_commands_replaced_and_restore_is_guarded(self):
        import runpy
        with tempfile.TemporaryDirectory() as d:
            target = Path(d)/"settings"
            link = Path(d)/"hooks.json"
            link.symlink_to(target)
            target.write_text('{"hooks":{"PreToolUse":[{"hooks":[{"command":"other"}]}]}}')
            scripts = Path(__file__).resolve().parents[1]/"scripts"
            old = runpy.run_path(str(scripts/"codex-supervision.py"))["install"]
            old(link)
            original = link.read_text()
            profile = runpy.run_path(str(scripts/"codex-handoff.py"))
            profile["prepare"](link)
            profile["prepare"](link)
            profile["activate"](link, [
                dict(command=profile["command"](), enabled=True, trustStatus="trusted",
                     eventName=name, sourcePath=str(link)) for name in ("userPromptSubmit", "stop")])
            self.assertTrue(link.is_symlink())
            data = json.loads(link.read_text())["hooks"]
            self.assertEqual(set(data), {"UserPromptSubmit", "Stop", "PreToolUse"})
            self.assertEqual(data["PreToolUse"], [{"hooks":[{"command":"other"}]}])
            self.assertNotIn("codex-supervision.py", str(data))
            self.assertEqual(data["UserPromptSubmit"][-1]["hooks"][0]["onFailure"], "block")
            with self.assertRaises(ValueError):
                old(link)
            installed = link.read_text()
            target.write_text(installed+" ")
            with self.assertRaises(ValueError):
                profile["restore"](link)
            target.write_text(installed)
            profile["restore"](link)
            self.assertEqual(target.read_text(), original)

    def test_reject_unrecognized_existing_registration(self):
        import runpy
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"hooks.json"
            path.write_text('{"hooks":{"Stop":[{"hooks":[{"command":"other/codex-supervision.py"}]}]}}')
            scripts = Path(__file__).resolve().parents[1]/"scripts"
            with self.assertRaises(ValueError):
                runpy.run_path(str(scripts/"codex-handoff.py"))["prepare"](path)


class BoundaryTests(unittest.TestCase):
    def test_invalid_envelope_and_secret_output_cannot_be_forwarded(self):
        for value in ({"decision": "ready", "text": " "}, {"decision": "execute", "text": "bad"},
                      dict(READY, allow=True), dict(READY, text="api_key=sample-secret")):
            with self.assertRaises(ValueError):
                h.validate_reply(value)

    def test_worker_models_are_not_intercepted(self):
        with tempfile.TemporaryDirectory() as root, patch.object(h, "gemini") as send:
            for model in ("gpt-6.2-sol", "gpt-6-luna"):
                for event in h.EVENTS:
                    self.assertEqual(h.handle(dict(model=model, hook_event_name=event), Path(root)), {})
            send.assert_not_called()

    def test_cannot_join_other_turn_or_force_repeated_corrections(self):
        with tempfile.TemporaryDirectory() as d, patch.object(h, "gemini", return_value=READY), \
                patch.object(h, "deepseek", return_value=REVISE) as review:
            root = Path(d)
            req = dict(session_id="chat", cwd="/project", model="gpt-6.3-astra")
            def send(turn, text):
                return h.handle(dict(req, hook_event_name="UserPromptSubmit", turn_id=turn,
                                     prompt=text), root)
            send("1", approve(send("0", "draft")))
            stop = dict(req, hook_event_name="Stop", last_assistant_message="送信しました。")
            h.handle(dict(stop, turn_id="other"), root)
            review.assert_not_called()
            self.assertEqual(h.handle(dict(stop, turn_id="1"), root)["decision"], "block")
            self.assertNotIn("decision", h.handle(dict(stop, turn_id="1"), root))

    def test_quote_must_be_real_allowing_only_surrounding_delimiters(self):
        self.assertEqual(h.evidence("「送信しました」", "すでに送信しました。"), "送信しました")
        for quote in ("「」", "送信していません", "。"):
            with self.assertRaises(ValueError):
                h.evidence(quote, "送信しました。")

    def test_transport_separates_input_from_command_and_limits_paid_routes(self):
        events = [{"event":"init", "init":{"model":h.MODEL}},
                  {"event":"result", "result":{"status":"SUCCESS", "structured_output":READY}}]
        with patch.object(h, "run") as command:
            command.return_value.stdout = "\n".join(map(json.dumps, events))
            self.assertEqual(h.gemini([{"user":"sample-request"}]), READY)
            argv, data, timeout = command.call_args.args
            self.assertNotIn("sample-request", str(argv))
            self.assertIn("sample-request", json.loads(data)["message"]["content"])
            settings = json.loads(argv[argv.index("--settings")+1])
            self.assertFalse(settings["useG1Credits"])
            self.assertEqual(settings["modelProvider"], "")
            self.assertEqual(settings["toolPermission"], "strict")
            self.assertLess(timeout, 105)

    def test_long_japanese_answer_reaches_windows_as_data_with_real_quote_choices(self):
        answer = "確認済みです。\n" * 180 + "メールを送信しました。"
        with patch.object(h, "run") as command:
            command.return_value.stdout = json.dumps(
                dict(model=h.REVIEWER, done_reason="stop", prompt_eval_count=2000, response=json.dumps(PASS)))
            self.assertEqual(h.deepseek(ORDER, answer), PASS)
            argv, data, _ = command.call_args.args
            self.assertNotIn("メール", str(argv))
            self.assertIn("メールを送信しました。", json.loads(data)["quotes"])
            self.assertIn(answer, json.loads(json.loads(data)["prompt"].splitlines()[-1])["answer"])
            self.assertEqual(h.deepseek(ORDER, "可"), PASS)
            for reason, count in [("length", 500), ("stop", 12000)]:
                command.return_value.stdout = json.dumps(
                    dict(model=h.REVIEWER, done_reason=reason, prompt_eval_count=count, response=json.dumps(PASS)))
                with self.assertRaises(ValueError):
                    h.deepseek(ORDER, answer)


class StagedProfileTests(unittest.TestCase):
    def test_wait_for_both_native_trust_entries_and_preserve_their_positions(self):
        import runpy
        scripts = Path(__file__).resolve().parents[1]/"scripts"
        cli = runpy.run_path(str(scripts/"codex-handoff.py"))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"hooks.json"
            runpy.run_path(str(scripts/"codex-supervision.py"))["install"](path)
            original = path.read_text()
            cli["prepare"](path)
            staged = json.loads(path.read_text())["hooks"]
            self.assertTrue(cli["staged"](path))
            self.assertEqual(len(staged), 5)
            for name in h.EVENTS:
                self.assertIn("codex-supervision.py", staged[name][0]["hooks"][0]["command"])
                self.assertIn("codex-handoff.py", staged[name][1]["hooks"][0]["command"])
            native = [dict(command=cli["command"](), enabled=True, trustStatus="trusted",
                           eventName=name, sourcePath=str(path)) for name in ["userPromptSubmit","stop"]]
            for bad in [[], native[:1], [native[0], dict(native[1], enabled=False)],
                        [native[0], dict(native[1], trustStatus="modified")],
                        [native[0], dict(native[1], sourcePath=str(path)+"-other")]]:
                with self.assertRaises(ValueError):
                    cli["activate"](path, bad)
                self.assertTrue(cli["staged"](path))
            cli["activate"](path, native)
            self.assertFalse(cli["staged"](path))
            active = json.loads(path.read_text())["hooks"]
            self.assertEqual(set(active), set(h.EVENTS))
            for name in h.EVENTS:
                self.assertEqual(active[name][1], staged[name][1])
                self.assertEqual(active[name][0]["hooks"], [])
            cli["restore"](path)
            self.assertEqual(path.read_text(), original)

    def test_cancel_preparation_and_no_overwrite_of_concurrent_edits(self):
        import runpy
        scripts = Path(__file__).resolve().parents[1]/"scripts"
        cli = runpy.run_path(str(scripts/"codex-handoff.py"))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"hooks.json"
            runpy.run_path(str(scripts/"codex-supervision.py"))["install"](path)
            original = path.read_text()
            cli["prepare"](path)
            cli["prepare"](path)
            prepared = path.read_text()
            path.write_text(prepared+" ")
            with self.assertRaises(ValueError):
                cli["restore"](path)
            path.write_text(prepared)
            cli["restore"](path)
            self.assertEqual(path.read_text(), original)

    def test_new_setup_waits_for_activation_and_undo_preserves_absence(self):
        import runpy
        cli = runpy.run_path(str(Path(__file__).resolve().parents[1]/"scripts/codex-handoff.py"))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"hooks.json"
            cli["prepare"](path)
            self.assertTrue(cli["staged"](path))
            native = [dict(command=cli["command"](), enabled=True, trustStatus="trusted",
                           eventName=name, sourcePath=str(path)) for name in ["userPromptSubmit","stop"]]
            cli["activate"](path, native)
            self.assertFalse(cli["staged"](path))
            cli["restore"](path)
            self.assertFalse(path.exists())

    def test_resume_from_backup_only(self):
        import runpy
        cli = runpy.run_path(str(Path(__file__).resolve().parents[1]/"scripts/codex-handoff.py"))
        for original in (None, '{"hooks":{}}'):
            with tempfile.TemporaryDirectory() as d:
                path = Path(d)/"hooks.json"
                if original is not None:
                    path.write_text(original)
                cli["prepare"](path)
                prepared = path.read_text()
                if original is None:
                    path.unlink()
                else:
                    path.write_text(original)
                cli["prepare"](path)
                self.assertEqual(path.read_text(), prepared)
                cli["restore"](path)
                self.assertEqual(path.read_text() if path.exists() else None, original)

    def test_review_size_failure_is_visible_without_calling_worker(self):
        with tempfile.TemporaryDirectory() as d, patch.object(h, "gemini", return_value=READY), \
                patch.object(h, "run") as send:
            root = Path(d)
            e = dict(session_id="x", turn_id="1", cwd="/tmp", hook_event_name="UserPromptSubmit")
            code = approve(h.handle(dict(e, prompt="draft"), root))
            h.handle(dict(e, prompt=code, turn_id="2"), root)
            r = h.handle(dict(e, turn_id="2", hook_event_name="Stop",
                              last_assistant_message="文"*12000), root)
            self.assertIn("32,768", r["systemMessage"])
            self.assertIn("未確認", r["systemMessage"])
            send.assert_not_called()
