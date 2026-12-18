# Gemini handoff for Astra

This profile is for **local Codex threads** in the ChatGPT desktop app with an
Astra model. It also affects local CLI sessions using the same user hooks.
Ordinary ChatGPT chats and remote cloud tasks cannot use this local command
path. Install it only if the text of those requests can go to Google.
The [Codex hook contract](https://learn.chatgpt.com/docs/hooks#userpromptsubmit)
supports blocking and additional context. It does not provide a custom chat
bubble, a replacement user message, or control over when streamed text appears.

## Use

1. Send a text request. Gemini Helium Medium asks questions or drafts a
   self-contained brief. Read the hook message, which may be shown as a
   blocked submission. A separate status message tells you which step is next.
2. Reply in the same thread and workspace. The gate sends the conversation to
   Gemini again. A question, a proposed brief or a provider failure returns
   `decision: block`. No ChatGPT model is used by the gate.
3. Send the displayed **実行 123456** (use the current six digits) to confirm.
   Sending **実行** alone shows the current code. Send **取消** alone
   to discard the consultation. A new request after release starts a fresh
   consultation. Pending text is scoped to the session and working directory.
4. Codex receives the confirmation and the exact Gemini text in
   `additionalContext`. Astra keeps its existing instructions, permissions
   and thread history. It chooses how to work. The gate does not grant new
   privileges. Only text in this consultation goes to Gemini. Restate
   necessary earlier context and reattach any needed files when confirming.
5. [Stop](https://learn.chatgpt.com/docs/hooks#stop) checks the approved
   brief against the latest answer using local DeepSeek on Windows.
   It asks about coverage, scope, accuracy, verification, side effects,
   privacy and clarity. A supported concern with a real excerpt can prompt
   one correction. Astra must check the concern, then Stop reviews again.
   Further problems or review failures produce warnings. This cannot hide
   already streamed text, undo an action, or independently test an artifact.

There is no SessionStart, PreToolUse or PostToolUse in this profile. Keep
the shared instructions installed in the usual native entrypoint. Other
hooks and platform safeguards remain independent. Other named models, including
Sol and Luna, skip this profile. If the host omits the model, the gate applies.
Any noninteractive Astra client using these hooks must also confirm.

## Registration and verification

Use a stable checkout, Python 3.11+, a signed-in `agy` on the system PATH,
and the existing SSH alias `windows-llm` with verified host key and key-based
login. The Windows account needs the MiniAI worker and Python layout in
`harness/handoff.py`, a local `deepseek-r1:7b` and the worker's Ollama binary.
The helper shares the MiniAI GPU lock, binds loopback only and stops its
own server after each call. No cloud reviewer or Gemini API key is used.

From the checkout, inspect and deploy the helper under its versioned name.
Verify the local and remote SHA-256 values match before registering.

```sh
name=$(python3 -c 'from harness.handoff import remote_name; print(remote_name())')
scp -o BatchMode=yes -o StrictHostKeyChecking=yes scripts/windows-review.py "windows-llm:$name"
shasum -a 256 scripts/windows-review.py
ssh -T -o BatchMode=yes -o StrictHostKeyChecking=yes windows-llm "powershell.exe -NoProfile -Command \"(Get-FileHash -Algorithm SHA256 $name).Hash\""
agy login --status
agy models
python3 -I scripts/codex-handoff.py --prepare
```

Preparation appends two commands to the existing user hooks. It follows the
file symlink and saves the prior settings in `.hooks.json.before-handoff`
beside the link. With the five existing supervisor hooks, those five keep
running. The new commands return immediately without calling a provider until
the switch. Independent hooks stay in place. No trust setting is written.

1. Inspect the **Gemini** UserPromptSubmit and **Windows** Stop commands
   in [Codex `/hooks`](https://learn.chatgpt.com/docs/hooks#review-and-trust-hooks)
   and trust both if correct. Use the same local Codex home and user account.
2. Run `python3 -I scripts/codex-handoff.py --activate`. It checks both commands
   with the ChatGPT macOS app's bundled Codex app server before removing
   the five known supervisor commands. Empty groups keep the two new command
   positions stable. Do not change the hooks file between these steps.
3. Restart Codex. Check both entries in `/hooks` again. **Untrusted hooks
   are skipped.** Test in a disposable local Astra thread. Send
   `あの件を先方に送って` and check that a question appears without starting
   Astra. Answer `送らずに、納期を1週間延ばす相談の文案だけ、ここに書いて`.
   Check the proposed brief and send the displayed confirmation including
   the code. Check Stop and ensure nothing was sent.

Hook crashes, host timeouts, unsupported surfaces and missing trust can break
the gate. Reuse the stable interpreter for upgrades and deploy a changed
worker first. To cancel preparation or restore the prior hooks, run
`python3 -I scripts/codex-handoff.py --restore`. Restoration refuses to
overwrite subsequent edits. Recheck trust after rollback.

## Data and limits

The gate requests `gemini-helium-medium` through the subscription CLI with
strict permissions, deny rules, no slash expansion and AI credit overages
disabled. It checks the actual model and structured result from the
[headless stream](https://antigravity.google/docs/cli/headless/).
Prompts travel over stdin. Credential redaction is best effort. Avoid
secrets and material unsuitable for the provider. Google and CLI retention
policies apply. The gate keeps private consultation and review files under
`~/.local/state/agents/handoff`. A completed review clears its file. Input
prunes abandoned states older than 24 hours. Cancellation clears the draft.

The gate allows 24,000 characters per submission and 48,000 characters
of serialized consultation history. The brief is limited to 3,200 characters.
Review input is capped at 32,768 UTF-8 bytes including instructions and
checked against the worker's context window. Review outages, insufficient
context, incomplete output and malformed responses are never approval.
The reviewer receives no automatic tool trace, diff, full conversation or
attachment. Include evidence in the response. The reviewer is fallible.
