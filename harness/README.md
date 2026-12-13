# ローカル CLI ハーネス

既存 CLI の認証を利用し、作業・レビューを一回の実行として扱う。Python 標準ライブラリだけで動作する。role は選んだ一件を文脈として渡し、計画や実装方法はモデルに任せる。

各アプリから直接開始する共通指示の導入は [cross-agent-instructions.md](../docs/cross-agent-instructions.md) を参照する。Devin DesktopやHermesの主担当をこのCLIに置き換える必要はない。

## 準備

リポジトリ直下の `.env.example` を参考に、ローカル `.env` の環境変数を設定する。既存の Vault を指定する。

```sh
set -a
. ./.env
set +a
python3 -m harness doctor
```

`gh`、`claude`、`codex`、`devin` は通常のターミナルでログイン済みのものを利用する。認証情報の生成・複製・置き換えは行わない。

## バックグラウンドサービス

Codex App や会話が終了した後も作業を継続するサービスの背景とレビュー手順は、[background-service.md](../docs/background-service.md) と [service-review.md](../docs/service-review.md) を参照する。既存の `.env` に `AGENTS_ROOT` と `AGENTS_VAULT_ROOT` を設定し、環境ルートを使って明示的に登録する。

```sh
python3 -m harness.service enroll \
  --task TASK_ID \
  --workspace "$AGENTS_ROOT/worktrees/parser" \
  --prompt-file "$AGENTS_VAULT_ROOT/request.txt" \
  --context "vault://runs/request/context.json"
```

macOS の launchd 状態は、登録・起動を変更せずに次で確認できる。`installed`/`running` の状態確認は、App 終了後やホスト再起動後も継続できることの受入確認とは別であり、この README は未観測の結果を保証しない。

```sh
python3 -m harness.service launchd status --label com.agents.service
```

## 認証の差異を調べる

```sh
python3 -m harness doctor --probe
python3 -m harness --environment current doctor
python3 -m harness gh -- auth status --active
```

- 通常は `SHELL` の zsh/bash を対話ログインモードで一度起動し、その環境を CLI に渡す。PATH、HOME、設定先、既存の認証用環境変数を保持する。
- `--environment terminal` は呼び出し元を継承するlogin shellからの環境変数採取であり、Terminal.appでの実行確認ではない。`current` も含めローカル`.env`の値は採取後に適用する。
- 診断は現在の環境と選択した環境の差、CLI の実体・バージョン、認証状態を表示する。秘密値は表示しない。
- `doctor --context-label codex` のように起動元を自己申告で記録できる。`startup.cross_launcher_auth_verification` は単独診断では常に `not_performed`。`claude_context` のHOME・予想設定先とCLI実体の一致も、認証共有成功の証明にはしない。
- `tools.claude.auth_status_parse` で正常な応答と読取不能を区別する。不正なJSONや型では `loggedIn: null` とし、明示的な未ログイン `false` と混同しない。
- `--environment terminal` で login shell から得た root は `terminal_environment` provenance として記録し、呼び出し元の環境と混同しない。
- 診断には `AGENTS_ROOT`、`SKILLS_ROOT`、`AGENTS_VAULT_ROOT` の実効パス、存在確認、`env_file` / current environment の provenance、読み込んだ共通指示の所在を含める。
- `--probe` は Claude Sonnet にツールなしの短い推論を一度依頼する。ログイン状態が存在しても推論が401になる事例を検出するため、少量の利用枠を消費する。
- ログインシェルも呼び出し元の環境を継承する。既に設定された古いトークンは、シェル起動だけでは消えない。alias/function は環境変数とは異なり、実行対象として取り込まない。
- `GH_TOKEN` / `GITHUB_TOKEN` は保存済みの GitHub 認証を上書きし得る。Claude でも API key や OAuth token の環境変数が保存済みログインより優先され得る。診断を基に、意図した認証元をターミナルで確認する。
- 保存済み認証の失効を確認したら、利用するCLIと設定先を揃えて本人認証を行う。Claudeは `claude auth login --claudeai`、GitHubは `gh auth login` を使う。これは利用上限とは別の復旧である。

Terminal.appとCodexの両方からの比較、遠隔ブラウザでのClaude認証、復旧後の確認は
[Claudeの認証を起動元間で確認する](../docs/claude-auth-sharing.md)を参照する。

`.env` は単純な `KEY=value`、引用符、既に定義された `$VAR` / `${VAR}` を扱う。コマンド置換や任意のシェルコードは実行しない。

## 作業とレビュー

起動元の主担当が成果を統合する。`delegate` は調査・執筆を Luna
（`gpt-6-luna`）、実装・独立レビューを Sol（`gpt-6.2-sol`）に分ける。
いずれも低い推論設定を使う。実装とレビューは別の実行にする。
`--provider claude` を選ぶと Sonnet/low を使い、利用枠の上限時だけ
従来の Luna へ引き継ぐ。認証失敗は引き継ぎ条件に含めない。

独立した依頼には `AGENTS_ROOT` で `delegate` を使う。目的と範囲を短く書き、
合格条件を `--accept` に渡す。`--plan` は送信せず経路とバイト数を表示する。

```sh
python3 -m harness delegate --kind research --workspace "$AGENTS_ROOT" \
  --prompt-file "$AGENTS_VAULT_ROOT/request.md" --accept '根拠と該当箇所を示す' --plan
python3 -m harness benchmark --repeat 7
```

`research` と `review` は読み取り専用で、`implement` と `write` は編集用。
同じ資料の調査は `--batch` で 2〜8 問を一度に渡せる。レビュー対象が未追跡なら
`--evidence-file` で明示する。主担当が返答の根拠を実際の成果と照合する。
通常の検証ではオフラインのベンチマークも実行する。実モデルを使う測定は
`benchmark --live claude` または `benchmark --live codex` で明示したときだけ
契約枠を使う。詳しくは [使い分けと測定手順](../docs/harness-quality.md) を参照。

X検索には `$SKILLS_ROOT/hermes-agent-bridge/scripts/hermes_bridge.py x-search`
を使う。これはHermesのnative X toolを保存済みGrok OAuthで直接呼ぶ入口で、
Codexの追加推論を使わない。結果・投稿URL・認証元・失敗区分を記録する。
X検索が上限なら取得制限を保ったまま主担当がCodexで残作業を継続する。
検索CLI単体がCodexを起動したり、CodexにX専用アクセスを付与したりはしない。

従来の `run` / `review` は Claude Sonnet/low が既定で、利用枠の上限時だけ Codex へ引き継ぐ。role を指定する場合などは、依頼と対象ファイル、期待結果を `--prompt-file` に渡す。コマンドは `AGENTS_ROOT` で実行する。

```sh
python3 -m harness run --workspace "$AGENTS_ROOT" \
  --prompt-file "$AGENTS_VAULT_ROOT/request.md" --role tech-backend --timeout 900

python3 -m harness review --workspace "$AGENTS_ROOT" \
  --prompt-file "$AGENTS_VAULT_ROOT/review-request.md" --timeout 300

python3 -m harness review --provider codex --workspace "$AGENTS_ROOT" \
  --prompt-file "$AGENTS_VAULT_ROOT/review-request.md" --role tech-security
```

既存の実行記録を再開する場合は、Vault 内の run directory を明示する。実行中の provider process が生きている間は同じ作業を二重起動せず、終了済みなら保存済み state と途中出力を確認してから再開する。

```sh
python3 -m harness run --workspace "$AGENTS_ROOT" \
  --prompt-file "$AGENTS_VAULT_ROOT/request.md" \
  --run-dir "$AGENTS_VAULT_ROOT/01-Projects/agent-runs/<run-id>" --resume
```

レビュー担当は通常 `tech-reviewer`。指定があればその role を使用する。レビュー対象の実施許可を再質問せず、不足情報は返却する JSON の `limitations` に記録する。

以下は `run` と `review` の設定であり、`delegate` の振り分けやサービスの既定とは別に扱う。

| 項目 | 動作 |
|---|---|
| Claude | 既定は `sonnet` / `low`。`--claude-model` と `--effort` で明示変更 |
| Devin 作業 | `--provider devin`。既定は `swe-2-medium`、`--devin-model` で `swe-2-high` / `swe-2-max` を明示選択 |
| Codex | 既定は `gpt-5.6-luna` / `low`。`--codex-model` で明示変更 |
| Claude レビュー | `dontAsk` と Read/Grep/Glob。編集・Bash・追加エージェント用ツールは提供しない |
| Codex レビュー | read-only sandbox と `approval_policy=never`。追加エージェント機能は無効 |
| Claude 作業 | Read/Grep/Glob/Edit/Write/Bash と auto permissions。実際の権限判定は CLI が行う |
| Codex 作業 | workspace-write sandbox と `approval_policy=never` |
| 待機 | CLI プロセス内で完了を待機。モデルによる短周期の進捗確認なし |
| 実行上限 | `--timeout` は引き継ぎを含む全 provider 合計の時間。タイムアウト時はプロセス群を終了 |
| 記録 | Vault 内 `01-Projects/agent-runs/` に依頼・コマンド・stdout・stderr・state・変更状態・結果・使用量を保存。主要記録は同一ディレクトリ内で atomic/private save |

provider の stdout / stderr は実行中から redaction collector を通して記録するため、親 runner の終了後も既に出力された内容を復元できる。再開時は終了済み provider の terminal output を先に照合し、成功記録があれば再実行せずに結果を確定する。`context-index.json` は利用可能な raw record と実行中・完了状態を列挙し、`result.json` は process identity と reconciliation 結果を保持する。壊れた結果 record は上書きせず `incomplete` として返す。stdin 配信も provider の実行 timeout の範囲で行う。

`sonnet` などのClaude公式aliasと対応する実モデルの違いは `match_type=provider_alias` として記録する。

`requested_model` は設定値、`actual_model` は provider が明示的に返した値だけを記録する。provider が model identity や usage を返さない場合、要求値や推定値で補わず `null` / `provider_did_not_report` とする。usage の集計は provider が報告した有限・非負のトークンカウンターのみを合算する。

Claude は `--safe-mode`、Codex は `--ignore-user-config` で旧カスタマイズを持ち込まず、共通方針と指定 role を明示的に渡す。Claude の `--bare` は保存済み OAuth/Keychain を使わないため採用しない。これらの設定は今回の子プロセスだけに適用し、既存の CLI 設定ファイルは変更しない。Claude の管理者ポリシーは引き続き適用される。

Claudeレビューでは子プロセスだけに `CLAUDE_CODE_DISABLE_GIT_INSTRUCTIONS=1` を設定し、
CLIの初期Git status収集を省く。レビュー依頼には対象の差分や確認すべきファイルを明示する。
Vault内の読み取りレビューではharnessのGit snapshotも省略し、`before.json` / `after.json`
にその理由を記録する。それ以外のsnapshotはworkspace内のpathspecに限定し、各コマンドの
10秒上限を維持する。これにより大きなVault全体の走査を避けるが、iCloudのファイル取得や
モデルの応答時間まで保証するものではない。
設定仕様: [Claude Code environment variables](https://code.claude.com/docs/en/env-vars)。

safe mode ではユーザーの hook・plugin・MCP も使わないため、それらに依存した独自認証 helper やツールがある環境は別途確認する。両 CLI の対応オプションは導入バージョンの help で確認する。

## Devin CLI（SWE-2）で作業する

```sh
python3 -m harness run --provider devin --devin-model swe-2-medium \
  --workspace "$AGENTS_ROOT" --prompt-file "$AGENTS_VAULT_ROOT/request.md" --timeout 900

python3 -m harness.service enroll --provider devin --model swe-2-medium \
  --task TASK_ID --workspace "$AGENTS_ROOT/worktrees/parser" \
  --prompt-file "$AGENTS_VAULT_ROOT/request.md" --context "vault://request"
```

Devinの既存ログインを利用する。モデルの選択はSWE-2の3種類に限定し、他モデルや
API keyへの自動切替は行わない。SWE-2の推論強度はモデル名末尾のmedium/high/maxで
決まり、Claude/Codex向けの `--effort` はDevinには適用しない。
従来の `run` と `review` で Claude を使う場合は、契約枠の上限時だけ Codex に引き継ぐ。
新規のサービス登録と独立した受入検証は Codex Sol/low が既定。

Devinはstdinから依頼を受け取らないため、`harness/devin.py` が一時ファイルと
`--prompt-file` を使って渡す。`--export` のATIF出力から最終応答、実モデル、
報告されたトークン数を読み取る。標準出力の文章や終了コード0だけでは成功にしない。
一時ファイルはprivateに作成し、永続ログはrunnerの秘密値除去を通す。

作業はDevinの `--sandbox` を使い、編集・テストをsandboxの対象となる `exec` で
行う。直接のedit/write、追加エージェント、MCP、browser previewは子設定で禁止する。
Devin固有のルール・skill等の自動読込はClaudeのsafe modeと同等には隔離できない。
既存のユーザー設定は書き換えず、子用の設定だけを生成する。
呼び出し元が `--workspace` で作業先を明示することを実行の承認範囲とし、
非対話CLIで確認画面を開けないため `--respect-workspace-trust false` を子に渡す。
この指定はDevinの信頼確認を省略するもので、OS sandboxの解除ではない。
Devinのレビュー専用read-only境界は未対応なので `review --provider devin` は
明示的にエラーにする。レビューとサービスの受入確認にはClaude/Codexを使う。
対応はDevin 3000.10.23のhelp、実際のATIF-v1.7出力と作業試験で確認した。

参考: [Devin CLI flags](https://docs.devin.ai/cli/reference/commands)、
[Devin sandbox](https://docs.devin.ai/cli/sandbox)。

## 使用量と委譲実績を確認する

```sh
python3 -m harness usage
python3 -m harness usage --since 2026-09-15T00:00:00+09:00 --json
python3 -m harness usage --run-dir "$AGENTS_VAULT_ROOT/01-Projects/agent-runs/<run-id>"
python3 -m harness doctor --probe
```

`usage` はVaultの保存済み実行を読み、provider・実モデルごとの実行件数、結果、
入力・出力・キャッシュのトークン数を表示する。CLIの推論や認証取得は行わない。
同じattemptの重複はまとめ、使用量がない記録は「未観測」として数える。
実モデルが未報告のときは要求モデルごとに区別する。プロンプトのUTF-8バイト数と
実測秒数も観測件数とともに表示し、トークン数とは区別する。サービスの受入確認は
番号付きoutcomeを数え、既定の集計には新しいレビュー調整担当の実行記録も含める。
`--run-dir` は agent-runs 内の指定先だけを対象とし、古い記録にない値は推測しない。
`usage_info.completeness` と集計の件数・内訳で `complete`（成功した終端resultの累計）、
`partial`（途中観測またはエラーresult）、`missing`（未観測）、`unknown`（範囲未記録）
を区別する。今回の完全性判定はClaude用であり、Codex/Devinおよび範囲未保存の旧記録は
値を保持したまま `unknown` とする。`token_totals` / `totals` は観測値の合計であり、部分観測を含む場合は
実行全体の確定総数ではない。範囲別の値は `token_totals_by_completeness` /
`totals_by_completeness` を参照する。

Claudeの途中usageは main loop のメッセージIDで重複除去した入力・キャッシュだけを
保存する。途中の `output_tokens` は応答開始時のplaceholderなので出力総数へ足さず、
stream deltaも重ねて足さない。最終resultを観測したら、その累計で置き換える。
エラーresultがゼロに初期化されていた場合は取得済みの入力・キャッシュを保持する。
途中観測もなければ消費ゼロを確定せず `missing` とする。
IDがない応答、同じIDの矛盾する入力カウンター、子エージェントの応答は推測して合算しない。
timeout・中断でも取得済みusageを保持し、起動だけでレビュー成功とは扱わない。
旧記録の不足はローカルにあるClaude stdoutから読み取りで補い、元のresultは変更しない。
仕様: [Claude Code usage](https://code.claude.com/docs/en/agent-sdk/cost-tracking)。

`--no-session-persistence` の実行はCLIの会話履歴を保存しない。
履歴を元にする統計、harnessの観測トークン、Claude契約枠の残量は別の指標であり、
履歴画面に表示がないことを未実行・消費ゼロの根拠にしない。
不正な記録やiCloudの未取得ファイルは取得できなかった理由を表示する。
`--run-dir` はVaultのagent-runs内に限定し、サービスの入れ子の実行も対象にできる。

Claudeの `rate_limit_event` があれば、枠の種類、許可/拒否、リセット時刻などの
providerの通知をそのまま表示する。これは記録時点の情報で、残量の割合ではない。
使用トークン数から5時間・週間枠の残量を推計しない。未観測や過去の上限通知を
理由に新しいClaudeの依頼を止めることもない。`doctor --probe` は短いClaude推論を
一度実行し、認証だけでなく実モデル・使用量・利用上限通知を保存する。
実行失敗時もCLIが返した使用量を保持する。

## Claude 利用上限からの引き継ぎ

provider のエラーイベントやエラー結果が利用上限を示した場合だけ、同じ workspace と依頼を Codex へ一度渡す。成功した応答、ツールが読んだ文章、stderrだけに含まれる「rate limit」では切り替えない。
引き継ぎ時の追加情報は UTF-8 で最大4,096バイト。HEADと変更ファイル一覧の先頭を渡し、
差分を含む元の観測は秘密値を除いて Vault 内の `handoff.json` に保存する。
元の依頼はこの上限で切り詰めない。出力回収も残り実行時間を共有し、未回収の出力を成功としない。
終了処理と記録の書き込みには別途時間がかかる。

認証失効、権限不足、通信障害、ローカル予算超過、タイムアウトは別の失敗として返す。Codex 側も失敗した場合は、その結果を残して終了する。高コストモデルへの自動昇格は行わない。`--no-fallback` で切り替えを無効にできる。

引き継ぎ先は既存変更と外部操作の結果を確認して残作業を判断する。CLI セッション自体の移植、外部操作の exactly-once 実行、認証失効の自動修復を保証するものではない。毎回の呼び出しは新しい実行で、上限解除時刻の予測や継続的な監視は行わない。

## 結果の扱い

Claudeのレビュー・受入確認・Issue下書きは `--json-schema` を指定し、成功した
terminal result に `structured_output` があれば、そのオブジェクトを優先する。
このフィールドが壊れている場合は失敗とし、未提供の場合だけ従来の `result` 本文を使う。
レビューでは応答全体を解析し、重複キーや説明文中の断片は承認にしない。
Codexの進捗メッセージは原記録に残し、完了したターンの最終応答だけを判定に使う。
phaseがない旧形式では最後のメッセージを使う。
仕様は [Claude Code structured output](https://code.claude.com/docs/en/headless#get-structured-output)
を参照し、導入CLIの対応オプションと実応答でも確認する。

- レビューの指摘は利用者への承認待ちではなく、メインエージェントへの判断材料とする。メインが根拠と影響を評価し、採用する指摘の修正・検証・必要な再レビューを自律的に進める。採否と理由は Vault に記録する。
- CLI は一回の実行結果を返し、修正方針の判断はメインエージェントが担う。終了コード3を受け取っても「修正してよいか」と利用者へ差し戻さない。固定の role 順序や機械的な全指摘採用ループは導入しない。
- 明示的な approve と空の findings は、limitations に補足事項があっても承認として扱い、補足は返却原文に保持する。判断不能な場合は incomplete を使う。JSON 全体を囲むコードブロックも受け付ける。
- 終了コード0は CLI の正常終了、またはレビュー承認。作業のテスト・公開完了は実際の成果で確認する。
- 終了コード3はレビューの修正指摘。終了コード2は実行失敗、認証・上限・権限・時間制約、またはレビュー判断不能。
- 完了イベントなし、質問だけのレビュー、情報不足を承認として扱わない。
- 記録の秘密値は環境変数の既知値と代表的なパターンを伏せる。未知の形式を完全に検出する保証はなく、Vault を公開する前には別途確認する。
- `gh` は明示指定されたコマンドを通常の権限で実行する薄い入口。認証情報を出力するコマンドや対話ログインは、ユーザーのターミナルで扱う。

## 検証

モバイルアプリの検証を扱う場合は、共通ルールから参照する[モバイルアプリのテスト環境](../policies/mobile-testing.md)に従う。Simulator / Emulatorでの日常的な確認、実機での機能確認、配布用ビルドでの最終確認を分ける。iPhoneミラーリングは任意の補助機能であり、このCLIがGUI操作を提供・保証するものではない。

```sh
python3 -m unittest discover -s tests -v
```

テストは provider を模擬し、認証保持、利用上限の分類、Codex 引き継ぎ、権限、記録、タイムアウトを検証する。実サービスの5時間枠を意図的に使い切る試験は行わない。

参考: [GitHub CLI environment](https://cli.github.com/manual/gh_help_environment)、[Claude authentication](https://code.claude.com/docs/en/authentication)、[Claude CLI](https://code.claude.com/docs/en/cli-reference)。

### 復旧時の検証上の境界

実行ディレクトリをプロセス寿命のロックで占有し、同時の再開を防ぐ。
プロセスの検査権限がない場合は `unknown` とし、終了済みとは判定しない。
完了済みの実行は `--resume` でも完了状態を維持し、新しい作業を開始しない。
ストリーム記録は完全な行ごとに秘密値を伏せて保存する。改行されていない
末尾は EOF まで保留し、複数行の秘密鍵は本文を保存しない。ログの読み戻しは
外部操作の exactly-once を保証しない。未知の公開結果は別途 GitHub で照合する。

## CodexなどからCursor Agentを呼ぶ

公式Cursor CLIをインストールし、通常のターミナルで `cursor-agent login`、
`cursor-agent status`、`cursor-agent models` を実行する。Desktopへのログインとは
別にCLIのブラウザ認証が必要な場合がある。API keyへの切り替えは行わない。

```sh
python3 -m harness run --provider cursor --cursor-model MODEL_ID \
  --workspace "$PROJECT_ROOT" --prompt-file "$AGENTS_VAULT_ROOT/request.md" --timeout 900
```

`MODEL_ID` は `cursor-agent models` に表示される利用可能なモデルID、
`PROJECT_ROOT` は依頼対象の既存作業ディレクトリに置き換える。
モデルは明示指定を必須とし、既定モデルや別providerへ自動切り替えしない。
`--effort` はCursorへ渡さず、記録も未指定とする。

この入口は公式CLIの `--print --output-format stream-json` を使う。
COMMON-AGENTSを依頼に添付し、既存のrunnerで依頼・会話・ツール入出力・
結果・観測できたモデル/usageを秘密値除去のうえ同じVaultへ保存する。
Cursorがusageを返さない場合は推測して埋めない。モデル名がdisplay nameだけなら
その値を保存し、要求したIDとの一致は未確認のままにする。

作業は `--sandbox enabled --auto-review` と既存のCursor権限設定を使用する。
呼び出し元が指定したworkspaceへの信頼確認は `--trust` で省略するが、
`--force`、sandbox無効化、MCPの一括承認は行わない。自動審査で実行できない
操作はCLI側の承認待ち・失敗やtimeoutとして残り、必要な対処を呼び出し元が判断する。
既存のrules/skills/plugins/hooksを隔離するsafe modeではない。
強制的な読み取り専用境界は検証していないため `review --provider cursor` は未対応。
この対応は一回の `harness run` 用で、常駐serviceへのCursor登録は未対応。

設定・テストの成功と、本人認証後の実モデルの実行成功は区別する。
CLIの初回ログインと実行確認が済むまでは利用可能と報告しない。

仕様: [Installation](https://cursor.com/docs/cli/installation)、
[Authentication](https://cursor.com/docs/cli/reference/authentication)、
[Headless](https://cursor.com/docs/cli/headless)、
[Output format](https://cursor.com/docs/cli/reference/output-format)。
