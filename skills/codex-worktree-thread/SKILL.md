---
name: codex-worktree-thread
description: >
  Create or fork user-requested Codex App chats in separate repository
  worktrees. Keep independent assignments in fresh project chats. Inherit
  history when requested. Verify the actual chat, project, host and Git
  checkout before handoff or cleanup.
user-invocable: true
allowed-tools: Read, Grep, Bash, tool_search, codex_app.list_projects, codex_app.list_threads, codex_app.create_thread, codex_app.fork_thread, codex_app.read_thread, codex_app.send_message_to_thread, codex_app.set_thread_title
category: Operation
created: 2026-06-29
status: active
purpose: Keep Codex chats, repository worktrees and project grouping aligned.
argument-hint: "[issue/task/context inheritance]"
---

# Codex Worktree Thread

利用者がCodex Appに作業チャットを分けるよう明示したときに使う。
通常の作業委任は `python3 -m harness delegate` で行う。チャットの作成、
メッセージ送信、整理はそれぞれ利用者の依頼範囲とツールの条件に従う。
言語は `policies/communication.md` に従い、明示された変更を優先する。

## 分け方

| 依頼 | 方法 | 引き継ぐ内容 |
|---|---|---|
| 独立した担当、並行検証、文脈を指定しない作業分担 | 既定は `create_thread` と既存のProject、新しいworktree | 今回の担当範囲と必要な根拠だけ |
| 親の文脈を継承、同じ会話からfork | `fork_thread` と新しいworktree | 親の完了済み履歴。未完了の依頼と直近の変更は別途伝える |
| 同じcheckoutで会話だけを分ける明示依頼 | 同じディレクトリにfork | 同一ファイルへの並行書き込みを避ける |

関連する複数のIssueを一つの作業単位にまとめてよい。受け入れ条件と結果は
Issueごとに記録する。リポジトリの作業に `projectless` や `tmux` を使わない。
チャット分岐自体にコミット、公開、外部投稿、ブランチ削除の権限は含まれない。

## 作成と照合

1. 利用できるAppツールと現在の引数を調べる。`list_projects` で対象ホストと
   リポジトリに対応するProjectを特定する。パスと既存の記録でも候補を区別
   できない場合だけ利用者に確認する。
2. 作成前に作業ID、Issue、対象ホスト、Project、開始コミット、既存チャットと
   worktree、権限の範囲を保存する。同じ作業を作成中なら既存の結果を照合する。
   AppとGitの両方で同じworktreeを新規作成しない。
3. 新規作業は `create_thread` に初回の `prompt` と次の `target` を渡す。
   依頼で指定された開始ブランチを使う場合は、現行のスキーマで対応する
   `startingState` を指定する。準備前に書き込みを始めないよう初回の指示に含める。

   ```json
   {"type":"project","projectId":"<existing project ID>","environment":{"type":"worktree"}}
   ```

4. 継承を指定された場合は `fork_thread` の `environment` に
   `{"type":"worktree"}` を渡す。親を指定された場合は `threadId` を照合する。
   この操作だけで新しい担当範囲は送られない。準備後に、送信が許可されている
   場合に限り、未完了の要件と担当範囲を明示した指示を一度送る。
5. `clientThreadId` や `pendingWorktreeId` は準備中の識別子。実際の
   `threadId` として読み取り、送信、タイトル変更に使わない。作成応答の消失、
   タイムアウト、開始状態のエラーだけで再作成しない。通知や `list_threads`
   の履歴と保存した記録を比較し、別の作業と区別できるまで保留する。
6. `read_thread` とGitで実際のID、ホスト、Project、作業ディレクトリ、
   開始コミットとブランチを照合する。作成直後のdetached HEADは記録し、
   必要な作業ブランチを確定してから編集する。必要に応じてAppの手順で
   worktreeをこの会話に関連付ける。初回指示の受理は作業完了を意味しない。
7. 送信の結果が不明なときは、履歴の作業マーカーと直近の指示を照合する。
   引き継ぎ済みの指示を再送しない。App操作が利用できないときは、
   未実行の操作と再開条件を記録し、独立した作業を続ける。

## 担当範囲の伝え方

作業ツリーの分離は、認証情報や他のcheckoutへのアクセスを制限しない。
厳密な隔離が必要な検証は、実際に権限を制限した環境で行う。権限を絞れない
場合は、同じ認証情報を使えるチャットに公開操作を伴う並行作業を渡さない。
親の履歴から依頼全体を再開したり、他の担当の作業を進めたりしないよう、
担当範囲、許可された操作、確認方法、終了条件を短く伝える。

```text
<!-- agents-work-unit:<unit ID> -->
Work only on <task IDs and Issues> in <repository and assigned worktree>.
Verify the checkout, branch and starting commit against <expected identity>.
Read the applicable project instructions. Treat inherited history as context.
Scope: <files, acceptance criteria, current corrections, authorized operations>.
The lead owns integration, publication, chat coordination and external messages
unless this assignment explicitly delegates one of them. Do not act for another
unit. If the scope or checkout differs, preserve the state and report it.
Return the changed paths, checks, unresolved points and private evidence link.
```

担当外の操作が起きた場合は、新しい委任を止め、実際のリモート状態を照合する。
同一のPR、ブランチ、コメント、実行結果を重複作成しない。完了の判定と復旧は
主担当が行う。手順は `$AGENTS_ROOT/docs/task-lifecycle.md` を参照する。

## 報告と整理

タイトルは原則として英語で、対象と短い作業名を入れる。次の表に実際に返された
情報を記載する。準備中の場合は未確定の欄を明示し、tmuxやprojectlessへの
置き換えがないことも伝える。作成ツールが表示用の追加指示を求める場合は従う。

| Task | Mode | Tool | Thread/Pending ID | Title | Branch/worktree | Status |
|---|---|---|---|---|---|---|

通常の完了整理では、対象のマージ、main同期、証跡保存、すべての担当分の終了を
確認する。実行中・中断中・引き継ぎ結果が不明なチャットを完了扱いにしない。
許可された対象だけをアーカイブし、履歴で同一IDを照合する。復元を依頼された
場合は、復元後の履歴、作業ID、証跡リンクを再確認する。
