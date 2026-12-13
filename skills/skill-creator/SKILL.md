---
name: skill-creator
description: 新しいユーザー管理スキルを作る、または新しいワークフローをスキル化するときに使う。既存スキルの修正・改善・description更新は skill-updater、複数スキルの責務や重複の監査は skill-manager を使う。
user-invocable: true
---

# スキルクリエイター

新規スキルの設計、作成、必要な検証を支援する。依頼や会話から目的・利用者・成功条件を読み取り、不明点が結果を左右するときだけ確認する。

## 作成

1. 既存スキルや実際の作業例を確認し、対象範囲、入力、期待する成果、失敗時の扱いを定める。説明に必要な根拠を調べ、推測を事実として書かない。
2. `$SKILLS_ROOT/TEMPLATE.md` を参考に `SKILL.md` を作る。`name` は短く一意な識別子、`description` は機能と起動すべき具体的な依頼を説明する。明確な positive と、語句は似るが対象外となる near-miss を区別する。隣接スキル（特に skill-updater と skill-manager）の担当を奪わない。
3. 本文には実行に必要な判断・手順・出力・安全境界だけを書く。長い資料は必要なとき読む `references/` に分け、繰り返し可能な決定処理は `scripts/` に置く。存在しないツール、設定、承認、外部操作を前提にしない。
4. インストール済みのスキルを直接上書きしない。配置先と導入方法が不明なら推測せず、作成したソースと未解決点を示す。導入も依頼されていれば `$AGENTS_ROOT/docs/skill-installation.md` に従い、既存データを保護して配置し、実際の読み込み元を確認する。

## 評価と検証

作成したスキルの振る舞いを確認する場合は、対象を見分けられる positive と難しい near-miss を含む少数の現実的な入力から始める。期待結果は観察可能にし、スキルなしとの比較は同一入力・同じ条件で行う。両方が通るだけの簡単なケースや、スキル適用の差が出ない比較を根拠にしない。ユーザーがテストを断った場合は強制せず、未検証と明記する。

`skill-creator/` を作業ディレクトリとして構造を検証する。

```bash
python3 scripts/quick_validate.py <skill-directory>
```

CLI が受け付ける引数はスキルディレクトリ1つ。eval 実行は明示的に選ぶ場合のみ行う。認証済み Codex CLI を使い、モデル費用や時間のかかる最適化ループはユーザーが望む場合に限る。

```bash
python3 scripts/run_eval.py --eval-set <eval.json> --skill-path <skill-directory>
```

`run_eval.py` が明示したモデル・reasoning effortで `codex exec` を呼び、説明文で起動対象を識別できるかを測る。成果物の品質は別に評価する。説明文を反復改善する `scripts/run_loop.py` の結果だけを `scripts/generate_report.py` に渡す。複数実行の採点結果を集計する場合は `scripts/aggregate_benchmark.py` を使う。評価結果・条件・未取得値を明示し、測定していない改善を主張しない。

## 提示

ユーザーが求める場合に限り、実在するスクリプトで配布物を作る。次のコマンドは `skill-creator/` で実行する。

```bash
python3 scripts/package_skill.py <skill-directory> [output-directory]
```

パッケージ作成前に `quick_validate.py` が自動実行される。出力先と得られたファイルを報告する。スキル本文から外部送信、公開、インストールを自動実行しない。
