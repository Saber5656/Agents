---
name: github-oss-repo-hardening
description: >
  GitHub で public-first の OSS repository を作成・公開・保護するときに使う。
  ユーザーが GitHub repository 作成、OSS 向けプロダクト名・リポジトリ名の検討、
  Rulesets、protected branch、main 保護、merge queue、GitHub Actions hardening、
  Dependabot、CodeQL、secret scanning、push protection、CODEOWNERS、OSS 公開前チェック、
  gh コマンドによる repository 設定自動化や token 権限の安全性に言及したらこのスキルを使う。
  単なるアプリ機能実装、PR レビュー、CI 失敗修正だけなら使わない。
user-invocable: true
allowed-tools: Read, Grep, Glob, Bash, Edit, Write
category: Security
created: 2026-06-17
status: active
purpose: public-first OSS repository を GitHub Free 前提で安全に立ち上げ、保護設定を順序立ててフォローする
argument-hint: "[owner/repo または repository 作成方針]"
---

# GitHub OSS Repo Hardening

依頼された範囲の設定を既存の運用に合わせる。対象の owner/repo、公開範囲、
既定ブランチ、権限、既存ルール、適用中のワークフローと直近の結果を読む。
リポジトリ名の検討には [命名](references/naming.md)、公開準備全体には
[チェックリスト](references/checklist.md) を使う。設定変更だけの依頼で改名、
公開範囲変更、タグ作成、デプロイを行わない。

## ブランチ方針を先に選ぶ

Saber5656 の公開リポジトリ（フォークを除く）は新規作成時にも
`$AGENTS_ROOT/policies/repository-delivery.md` の初期設定を適用する。
release への最終マージは本人が手動で行う。自動マージは無効にする。

- **通常は main に直接反映し、リリースのみ PR**。この方式を採る場合、
  タスクごとにローカルの worktree を作る。レビューしたコミットに静的検査を行い、
  main に直接 push する。両ブランチで強制更新と削除を防ぎ、release だけに
  PR、会話の解決、指定アプリの CI を要求する。main に PR や push CI を追加しない。
  単独保守なら承認数は 0。マージコミットで両方の履歴を残し、前回のリリースを
  main に取り込ませる設定を避ける。実装例は `$AGENTS_ROOT/.github/rulesets/` と
  `$AGENTS_ROOT/docs/git-delivery.md`。他プロジェクトにジョブ名を流用しない。
- **main にも PR が必要なプロジェクト**。既存の制約を尊重する。
  [既定ブランチ保護とマージキュー](references/pr-ruleset.md)、
  既定の自動生成テンプレートはこの方式専用。直接反映方式には適用しない。

`scripts/apply-default-branch-ruleset.py` は `--payload-in` の指定時だけ、
用意した JSON の対象とルールをそのまま使う。直接反映方式では、ブランチごとに
別のファイルを指定し、適用前の確認と実行で同じ入力と認証元を使う。

どちらもルールセット、上位組織のルール、従来の保護設定を合わせて確認する。
既存設定は変更対象だけを修正する。取得できない設定を「なし」とみなさない。
署名・必須ジョブ・マージキューを課す前に、実際の利用可能性を確認する。

## 適用と照合

1. 変更前に [GitHub 操作と認証](references/gh-automation.md) と
   [認証元の判定](references/gh-credential-context.md) を読む。利用者の依頼が
   対象と変更を許可しているかを確認する。監査や案の作成だけなら書き込まない。
2. 現在の状態、対象、実行主体、必要権限、適用予定の差分、復元方法を記録する。
   ルールセットの変更にはリポジトリの Administration write が必要。
   閲覧成功と更新権限を区別し、トークン値は表示・保存しない。
3. 適用直前に対象と変更前の状態を再確認する。他者の変更、上位の制限や
   指定外のルールを上書きしない。応答が不明なら再取得してから判断する。
4. API で保存された設定と各ブランチの有効なルールを照合する。
   対象ブランチ、必須チェック名と実行元、履歴の保護、マージ方式を確認する。
   許可された実作業で、通常の反映とリリースの両方を確認し、未実施を明記する。

## 検証範囲

- [Actions](references/actions-hardening-baseline.md) では最小権限、外部アクションの
  完全な SHA 固定、フォークの扱いを確認する。信頼できないコードに書き込み権限や
  秘密値を渡さない。PR が変更できるワークフローのジョブ名だけでは、
  信頼された定義で実行された証明にならない。マージ担当も実際の送信元を確認する。
- [セキュリティ機能](references/advanced-security-ui-baseline.md) は対応プランと
  現在の設定に合わせる。依存関係の更新、コード解析、秘密情報の検出を別に扱う。
- [レビュー](references/review-rubric.md) では意図した動作、実測結果、残る制約を照合する。
