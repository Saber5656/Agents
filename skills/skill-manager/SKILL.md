---
name: skill-manager
description: >
  skills全体のread-onlyメタQAを行い、重複、責任の混在・所有競合、trigger衝突、metadata/reference/eval/test/benchmarkの劣化、
  least-privilegeやcontrol-plane境界違反を監視する。ユーザーが「skillを棚卸し」「重複skillを整理」
  「責任単一になっているか」「skills全体の品質を監査」「廃止・統合候補を確認」などを求めたら必ず使う。
  このskill自身は削除・統合・rename・description変更・廃止を実行せず、根拠付きproposalを
  skill-updater、skill-creator、または人間ownerへ渡す。単一skillの具体的な修正依頼だけならskill-updaterを使う。
user-invocable: true
allowed-tools: Read, Grep, Glob, Bash
category: Dev
created: 2026-07-16
status: active
purpose: skill portfolio全体の重複・責務・trigger・品質をread-onlyで継続監査する
argument-hint: "[source revision or scope; mode: full | changed]"
---

# Skill Manager

`skill-manager`はskill portfolioの検査役である。作成は`skill-creator`、既存skillの変更は`skill-updater`、削除・rename・正本変更は人間承認に残し、このskillは監査証拠とhandoffだけを作る。

決定論的検査は `scripts/scan_skill_portfolio.py` を使う。監査契約は [audit-contract.md](references/audit-contract.md)、指標とsemantic QAは [quality-model.md](references/quality-model.md) を読む。

## 対象の決め方

依頼と Git からリポジトリ、完全なコミットID、対象ディレクトリを特定する。
設定ファイルを利用者に作らせない。管理対象の正本、インストールされたコピー、
ベンダー配布物、シンボリックリンクを分け、同じスキルを重複計上しない。

## 実行

- Agents 全体はルートで `python3 scripts/validate.py --evidence-dir "$EVIDENCE_DIR"` を使う。
  監査用の入力は自動生成される。出力先には対象ツリー外の非公開ディレクトリを使う。
- 部分監査と差分比較では `scripts/scan_skill_portfolio.py --manifest "$INPUT" --json "$REPORT" --markdown "$NOTES"`
  を使う。`scripts/validate.py` の `portfolio_manifest` を例に対象ルートからの相対パス
  （例 `skills/*`）と実際のリビジョンを設定する。差分比較には前回のレポートが必要。
  作業中の変更、欠落、リビジョン不一致は未完了として扱う。
- 各スキルの起動例、紛らわしい対象外の例、成果物、書き込み範囲を照合する。
  共通指示と重なる箇所や矛盾は、実装・テスト・実行結果から判断する。
  語句一致やファイルの有無だけで品質の合否を決めない。

## 結果

対象リビジョン、件数、重大な問題、改善候補、未確認の範囲と根拠を報告する。
既存スキルの変更は `skill-updater`、新設は `skill-creator` へ分ける。
監査だけの依頼では編集・削除・公開しない。
