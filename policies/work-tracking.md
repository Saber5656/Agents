# 作業状況の把握

- ローカルタスクを実行状態の正本とし、担当・依存・作業単位・Issue/PRリンク・個別受入証拠を保持する。Issue化状態は実行状態と独立させる。
- 新しい別課題は担当者がローカル登録し、別バッチのエージェントがIssue化する。元作業の不具合・採用済みレビュー指摘は担当範囲で自動修正する。
- [リポジトリ方針](repository-delivery.md) に従って反映先を確認する。別課題のIssue化待ちで元の作業を止めない。
- 常駐サービスに明示登録された作業は、保存した状態から継続・復旧する。処理単位のタイムアウトや利用枠待ちをタスク全体の放棄へ変換しない。

`harness.context.RequirementLedger` は、TaskStore の要件・revision・acceptance
記録を正本として、要件間の依存、選択中の要件、最新のscope correction、別課題の
local-only follow-upを明示的な sidecar に保存する。部分的に一つの要件だけを選択しても
全要件と依存を handoff に含め、follow-up をIssue作成や実装範囲へ自動変換しない。
