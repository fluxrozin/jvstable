# コメント構造化・ベクトル化パイプライン

`race_entries_extra` テーブルに格納された厩舎コメント・調教解説テキストを、LLM API で構造化し LightGBM 用の数値・カテゴリカル特徴量に変換するパイプラインと、エンベディングモデルでベクトル化し類似検索を可能にするパイプラインについて定義する。

---

## 目次

1. [概要](#1-概要)
2. [データソース](#2-データソース)
3. [コメント抽出パイプライン（正規表現）](#3-コメント抽出パイプライン正規表現)
4. [構造化パイプライン（LLM）](#4-構造化パイプラインllm)
5. [プロンプト設計](#5-プロンプト設計)
6. [ベクトル化パイプライン（Embedding）](#6-ベクトル化パイプラインembedding)
7. [LightGBM 特徴量変換](#7-lightgbm-特徴量変換)
8. [コスト見積もり](#8-コスト見積もり)
9. [CLI コマンド](#9-cli-コマンド)
10. [運用スケジュール](#10-運用スケジュール)
11. [関連ドキュメント](#11-関連ドキュメント)

---

## 1. 概要

### 目的

競馬の厩舎コメント・調教解説は、調教師や記者の主観・客観評価を自然言語で記録したものである。これを構造化し、予測モデル（LightGBM）の特徴量として活用する。

### 3つのパイプライン

| パイプライン                  | 入力               | 出力                         | 格納先                          | 用途            |
| ----------------------------- | ------------------ | ---------------------------- | ------------------------------- | --------------- |
| **抽出**（正規表現）          | `kb_stable_comment`| ノイズ除去済みテキスト       | `kb_stable_comment_extracted`   | 前処理          |
| **構造化**（LLM）             | テキスト           | JSON（スコア・分類）         | `race_comments_features`        | LightGBM 特徴量 |
| **ベクトル化**（Embedding）   | テキスト           | 384次元ベクトル              | `race_comments_embeddings`      | 類似検索・RAG   |

### アーキテクチャ図

```
race_entries_extra
  │
  ├── kb_stable_comment ──→ extract-comments（正規表現）──→ kb_stable_comment_extracted
  │                                                          │
  ├── kb_stable_comment ─────┐                               │
  ├── nk_stable_comment ─────┼── OpenAI gpt-5-nano API ──→ race_comments_features (JSONB)
  └── kb_training_analysis ──┘       │                         │
                                     │                    JSONB → flatten
                                     ├─ 初回: Batch API        │
                                     └─ 日次: 通常 API    LightGBM Dataset

  ├── kb_stable_comment_extracted ──┐
  ├── nk_stable_comment_extracted ──┼── Ruri v3-70m (ローカル) ──→ race_comments_embeddings
  ├── kb_training_analysis ─────────┤       │                        (pgvector)
  ├── kb_training_brief ────────────┤  類似検索 / RAG
  └── nk_training_brief ────────────┘
      ※ _extracted が NULL の場合は元カラムにフォールバック
```

### 実行環境

`ml-pipeline` コンテナ（`jvstable-ml-pipeline`）として NAS 上の Docker で実行する。スクレイピング用の `scraper` コンテナとは独立した環境である。

| 項目                         | 内容                                                           |
| ---------------------------- | -------------------------------------------------------------- |
| サービス名（docker-compose） | `ml-pipeline`                                                  |
| コンテナ名                   | `jvstable-ml-pipeline`                                         |
| 主要依存                     | `openai`（OpenAI API）、`sentence-transformers`（Ruri v3-70m） |
| DB 接続                      | Docker 内部ネットワーク経由（`db:5432`）                       |
| VPN / ブラウザ               | 不要（`scraper` コンテナとの違い）                             |

```
┌─────────────────────────────────────────────── NAS (Docker) ───┐
│                                                                │
│  scraper           ml-pipeline              db                 │
│  ┌────────────┐    ┌──────────────────┐    ┌────────────────┐  │
│  │ Playwright │    │ OpenAI API 呼出  │    │ PostgreSQL 18  │  │
│  │ NordVPN    │    │ Ruri v3-70m 推論 │    │                │  │
│  │            │    │                  │    │                │  │
│  │ scrape ────┼───→│ analyze-comments ├───→│ race_comments_ │  │
│  │            │    │ embed-comments   │    │ features /     │  │
│  │            │    │                  │    │ embeddings     │  │
│  └────────────┘    └──────────────────┘    └────────────────┘  │
│                                                                │
└────────────────────────────────────────────────────────────────┘
```

---

## 2. データソース

### LLM 構造化の対象カラム（3カラム）

| `target_column`        | ソース     | 内容                               | テキスト長  | カバー率            |
| ---------------------- | ---------- | ---------------------------------- | ----------- | ------------------- |
| `kb_stable_comment`    | 競馬ブック | 厩舎コメント（調教師・助手の談話） | 50〜200文字 | ほぼ全出走馬        |
| `nk_stable_comment`    | netkeiba   | 厩舎コメント（質問＋回答形式）     | 50〜200文字 | 新馬戦と特別レース  |
| `kb_training_analysis` | 競馬ブック | 調教解説（記者による客観評価）     | 50〜300文字 | 重賞・OP クラスのみ |

### ベクトル化の対象カラム（5カラム）

上記3カラムに加え、以下の短文カラムもベクトル化対象とする。

| `target_column`     | ソース     | 内容                          | テキスト長 |
| ------------------- | ---------- | ----------------------------- | ---------- |
| `kb_training_brief` | 競馬ブック | 調教短評（5〜10文字の定型句） | 5〜15文字  |
| `nk_training_brief` | netkeiba   | 調教短評                      | 5〜15文字  |

**注意**: `kb_training_brief` と `nk_training_brief` は LLM 構造化の対象外である。短すぎて LLM で構造化するコスパが悪い。代わりにキーワードマッチやベクトル類似度で活用する。`discourse_evaluation`（○△等）は既に構造化済みのカテゴリ値であり、そのまま LightGBM に投入可能である。

### テキストの特徴

#### 厩舎コメント（kb_stable_comment / nk_stable_comment）

**情報の主体**: 調教師・関係者（**主観**）。陣営の自信度、前走の弁解、今回の好転材料を伝える。

フォーマットは少なくとも2種類存在する。

```
形式A: ○馬名【師名】コメント本文
形式B: ○馬名(見出し)\n 師名――コメント本文
```

#### 調教解説（kb_training_analysis）

**情報の主体**: 記者（**客観**）。調教の動き、併走結果、馬体の観察を報告する。重要レース（重賞・OP クラス）のみ存在する。

```
例: 軽く促されたが、前脚を高く上げて力強さ溢れるフットワーク。馬体も引き締まって及第点以上の仕上がり。
```

---

## 3. コメント抽出パイプライン（正規表現）

### 目的

競馬ブックの `kb_stable_comment` には、コメント本文の前に評価記号・馬名・出典（師名/助手名）がプレフィックスとして付与されている。このノイズを正規表現で除去し、ピュアなコメント本文を `kb_stable_comment_extracted` に格納する。

ベクトル化パイプライン（`embed-comments`）の入力は `kb_stable_comment_extracted` を使用する。これにより、馬名・師名のノイズがベクトルに混入するのを防ぐ。構造化パイプライン（`analyze-comments`）は現状通り元の `kb_stable_comment` を使用する。

### 対象フォーマット

#### 形式 A（【】形式）— 1行完結

```
○オロパタジン【相沢師】前走はオーバーペース。稽古では相変わらず掛かり気味で…
```

→ 抽出結果: `前走はオーバーペース。稽古では相変わらず掛かり気味で…`

**正規表現**: `^[^【]*【[^】]+】\s*(.+)` — `】` 以降を取得する。

#### 形式 B（師名―― 形式）— 改行あり

```
○プルパレイ(ワンパンチを)
　北村助手――７歳馬だけに上積みはどうかと思いますが、状態は維持しています。
```

→ 抽出結果: `７歳馬だけに上積みはどうかと思いますが、状態は維持しています。`

**正規表現**: `^.+?[（(][^)）]*[）)]\s*\n\s*\S+?[―─—–]{1,2}\s*(.+)` — `――` 以降を取得する。

#### パターン不一致時

いずれのパターンにも一致しない場合は、元テキストをそのまま `kb_stable_comment_extracted` に保存する（Fail-Soft 設計）。

### netkeiba 側の `nk_stable_comment_extracted`

netkeiba の厩舎コメントは HTML 構造を利用してスクレイピング時に `nk_stable_comment_extracted` へ抽出済みである（`<dd>` 要素から `<span>` を除外）。そのため `extract-comments` コマンドの対象外である。

### ベクトル化パイプラインとの連携

`embed-comments` は以下のカラムを入力として使用する。

| カラム名                       | フォールバック先         | 説明                       |
| ------------------------------ | ------------------------ | -------------------------- |
| `kb_stable_comment_extracted`  | `kb_stable_comment`      | 正規表現で抽出済みテキスト |
| `nk_stable_comment_extracted`  | `nk_stable_comment`      | スクレイピング時に抽出済み |
| `kb_training_analysis`         | —                        | そのまま使用               |
| `kb_training_brief`            | —                        | そのまま使用               |
| `nk_training_brief`            | —                        | そのまま使用               |

`_extracted` カラムが NULL の場合は自動的に元カラムにフォールバックする（SQL の `COALESCE` で実装）。

### 実装

抽出ロジックは `src/jvstable/ml/extractor.py` に実装されている。

- `extract_kb_comment(raw: str) -> str` — 単一テキストの抽出関数
- `CommentExtractor` — DB からの読み取り・抽出・保存を行うエンジンクラス

---

## 4. 構造化パイプライン（LLM）

### モデル選定

**OpenAI gpt-5-nano-2025-08-07** を採用する（2026年2月時点）。

| 評価項目               | gpt-5-nano（通常）   | gpt-5-nano（Batch）  | Gemini 2.5 Flash    |
| ---------------------- | -------------------- | -------------------- | ------------------- |
| Input / 1M tokens      | $0.10                | **$0.05**            | $0.30               |
| Output / 1M tokens     | $0.40                | **$0.20**            | $2.50               |
| 構造化出力             | Structured Outputs ◎ | Structured Outputs ◎ | `response_schema` ○ |
| 日本語品質             | ○                    | ○                    | ○                   |
| レスポンス             | 即時                 | 最大 24 時間         | 即時                |
| **年間コスト（推定）** | **~$8**              | **~$4**              | ~$47                |

**選定理由**:

- 本タスクは「短い日本語テキスト → 固定スキーマの JSON」という単純な分類・スコアリングであり、推論力は不要である
- OpenAI の Structured Outputs（`text.format` パラメータ / Responses API）は JSON Schema を厳密に強制でき、パース失敗リスクはほぼゼロである
- Batch API を併用することで、初期セットアップ（バックフィル）のコストを通常 API の **50%** に抑えられる
- Pydantic モデルをそのまま `text_format` に渡せるため、スキーマ定義の二重管理が不要である
- `reasoning.effort: "medium"` を設定し、前提セクションの解釈に必要な推論力を確保しつつコストを抑制する

### API モードの使い分け

| モード              | 用途                      | API                    | コスト      | レスポンス   |
| ------------------- | ------------------------- | ---------------------- | ----------- | ------------ |
| **通常（online）**  | 日次更新                  | Responses API          | 通常料金    | 即時         |
| **バッチ（batch）** | 初回バックフィル / 再生成 | Batch API（Responses） | **50% OFF** | 最大 24 時間 |

- **日次更新**: レース翌日に当日分の未処理コメントを通常 API で即時処理する。処理量が少ないため（数十コール/日）、通常 API で十分である
- **初回バックフィル**: 10 年分（約 21,000 コール）を Batch API でまとめて処理する。コスト半額で約 $40 に抑えられる
- **プロンプト改訂時の再生成**: 全件再処理が必要な場合も Batch API を使用する

### バッチ処理戦略

**1レース × 1カラム = 1 API コール** を基本単位とする。

```
1コールの構成:
  システムプロンプト（ルーブリック + Few-Shot）: ~800 tokens
  入力テキスト 16頭分:                         ~1,600 tokens
  出力 JSON 16頭分:                            ~2,400 tokens
  ──────────────────────────────────────────────
  合計:                                        ~4,800 tokens
```

| 戦略                | コール数/年 | メリット                       | デメリット                        |
| ------------------- | ----------- | ------------------------------ | --------------------------------- |
| 1件ずつ             | ~108,000    | 実装が単純                     | コスト高、Rate Limit に引っかかる |
| **1レース×1カラム** | **~7,000**  | **コスト最安、スコアの一貫性** | 1コール失敗で1レース分リトライ    |
| 1レース×全カラム    | ~3,500      | コール数最小                   | スキーマ混在で精度低下            |

**1レース単位でまとめる理由**:

1. **コスト**: システムプロンプト（800 tok）を 108,000 回送るか 7,000 回で済ませるかの差
2. **スコアの一貫性**: 同一レースの全馬を並べてスコアリングすることで、レース内の相対的なバランスが取れる
3. **カラムは分ける**: 厩舎コメント（陣営の主観）と調教解説（記者の客観）は抽出スキーマが異なるため、混ぜると精度が落ちる

### 処理フロー

#### 通常モード（日次更新）

```
race_entries_extra (DB)
  │
  ├─ SELECT ... WHERE race_id = ? (1レース分取得)
  │
  ├─ kb_stable_comment  → OpenAI コール①  ──→ race_comments_features へ INSERT
  │                      (target_column='kb_stable_comment')
  │
  ├─ nk_stable_comment  → OpenAI コール②  ──→ race_comments_features へ INSERT
  │                      (target_column='nk_stable_comment')
  │
  └─ kb_training_analysis → OpenAI コール③  ──→ race_comments_features へ INSERT
      (重要レースのみ)       (target_column='kb_training_analysis')
```

#### バッチモード（初回バックフィル / 再生成）

```
1. 全未処理レースのリクエストを JSONL ファイルに書き出し
   └─ data/batch/ に一時保存（1行 = 1リクエスト）

2. OpenAI Batch API でバッチジョブを送信
   ├─ client.files.create()  … JSONL アップロード
   └─ client.batches.create() … バッチ作成（endpoint: /v1/chat/completions）

3. ポーリングで完了を待機（最大 24 時間）
   └─ client.batches.retrieve() で状態確認

4. 結果の取得とエラーチェック
   ├─ output_file_id … 成功した結果の JSONL
   ├─ error_file_id  … 失敗したリクエストの JSONL（存在する場合）
   └─ 失敗分は custom_id を抽出して通常 API でリトライ

5. 成功結果を DB に保存
   └─ race_comments_features へ UPSERT
```

### Structured Outputs のスキーマ設計

OpenAI の Structured Outputs（`text.format` / Responses API）は、トップレベルに `additionalProperties: false` を持つオブジェクトを要求する。そのため、配列を直接返すのではなく、**ラッパーモデル**でリストを包む必要がある。

```python
from pydantic import BaseModel

class RaceStableCommentResult(BaseModel):
    """stable_comment 用 ラッパーモデル（text_format に渡す）."""
    comments: list[StableCommentResult]

class RaceTrainingAnalysisResult(BaseModel):
    """training_analysis 用 ラッパーモデル."""
    comments: list[TrainingAnalysisResult]
```

各馬の結果モデル（`StableCommentResult`, `TrainingAnalysisResult`）は `prompts.py` に定義済みのものをそのまま使用する。`horse_number` フィールドを含めることで、出力リストの順序に依存せず入出力を紐付けられる。

### OpenAI API 呼び出し例

#### 通常モード（Responses API + Structured Outputs）

```python
from openai import OpenAI

client = OpenAI()

response = client.responses.parse(
    model="gpt-5-nano-2025-08-07",
    instructions=system_prompt,
    input=[{"role": "user", "content": user_prompt}],
    text_format=RaceStableCommentResult,  # Pydantic モデルで出力スキーマを強制
    reasoning={"effort": "medium"},
    store=False,
)

result = response.output_parsed  # RaceStableCommentResult 型
comments = result.comments  # list[StableCommentResult]
```

**ポイント**:

- `responses.parse()` を使用する。SDK が Pydantic モデルから JSON Schema を自動生成し、`text.format` に埋め込む
- `instructions` でシステムプロンプトを渡し、`input` でユーザーメッセージを渡す
- `output_parsed` で型付きオブジェクトとして取得できる。`json.loads()` は不要である
- `reasoning.effort: "medium"` でコメントのバイアスや文脈を適切に解釈させる

#### バッチモード（JSONL 1行の例）

Batch API は `/v1/responses` エンドポイントを使用する。`body` の構造は Responses API と同一である。

```json
{
  "custom_id": "202501010101-kb_stable_comment",
  "method": "POST",
  "url": "/v1/responses",
  "body": {
    "model": "gpt-5-nano-2025-08-07",
    "instructions": "（システムプロンプト）",
    "input": [{"role": "user", "content": "[1] コメント\n[2] コメント..."}],
    "text": {
      "format": {
        "type": "json_schema",
        "name": "RaceStableCommentResult",
        "strict": true,
        "schema": { "...Pydantic の model_json_schema() で生成..." }
      }
    },
    "reasoning": {"effort": "medium"},
    "store": false
  }
}
```

**ポイント**:

- `custom_id` に `{race_id}-{target_column}` を設定し、結果取得時に DB への紐付けに使用する
- `text.format.schema` は `RaceStableCommentResult.model_json_schema()` で生成した辞書を埋め込む。手書きは避ける
- `strict: true` を指定して、スキーマに厳密に準拠した出力を強制する

### Batch API のエラーハンドリング

Batch API は非同期処理のため、「24 時間待った結果、一部リクエストだけ失敗する」ケースに備える必要がある。

#### エラーの種類

| エラー種別           | 発生条件                          | 対処                                                                   |
| -------------------- | --------------------------------- | ---------------------------------------------------------------------- |
| バッチ全体の失敗     | JSONL フォーマット不正等          | JSONL を修正して再送信                                                 |
| 個別リクエストの失敗 | Context Length 超過、レート制限等 | `error_file_id` から失敗した `custom_id` を抽出し、通常 API でリトライ |
| タイムアウト         | 24 時間以内に完了しない           | `client.batches.cancel()` で中止し、分割して再送信                     |

#### 結果取得と検証のフロー

```python
batch = client.batches.retrieve(batch_id)

if batch.status == "completed":
    # 成功結果の取得
    if batch.output_file_id:
        output = client.files.content(batch.output_file_id)
        # JSONL をパースして DB に保存

    # エラーファイルの確認（部分失敗の検出）
    if batch.error_file_id:
        errors = client.files.content(batch.error_file_id)
        # 失敗した custom_id を抽出 → 通常 API でリトライ

elif batch.status == "failed":
    # バッチ全体が失敗 → ログに記録して原因を調査
    logger.error("バッチ失敗: %s", batch.errors)
```

**リトライ戦略**: 失敗した `custom_id` から `race_id` と `target_column` を復元し、通常 API（`_run_online`）で個別にリトライする。これにより、成功分は Batch API のコスト（50% OFF）で処理し、失敗分のみ通常料金で補完できる。

---

## 5. プロンプト設計

### 設計原則

- **ルーブリック埋め込み**: 各スコアに具体的な語例を列挙し、モデル交換時のスコアブレを最小化する
- **Few-Shot**: 5〜8 例を含め、スコア分布の全域（1〜5）をカバーする
- **境界ケースの注記**: 曖昧な表現の判定ルールを明記する（「改めて」は improvement ではない等）
- **バージョン管理**: プロンプトを改訂したら `prompt_version` を上げ、旧バージョンの結果と共存させる

### 5.1 stable_comment 用プロンプト（v1.2）

`kb_stable_comment` と `nk_stable_comment` の両方に共通で使用する。

#### 出力スキーマ（11フィールド）

| フィールド             | 型        | 値域                                                                            | 説明                       |
| ---------------------- | --------- | ------------------------------------------------------------------------------- | -------------------------- |
| `confidence`           | int       | 1–5                                                                             | 陣営自信度                 |
| `prev_excuse`          | bool      | true/false                                                                      | 前走敗因への言及           |
| `prev_excuse_type`     | str\|null | pace / position / interference / surface / distance / start / condition / other | 前走敗因の種別             |
| `improvement_expected` | bool      | true/false                                                                      | 上積み・変わり身の期待表明 |
| `fit_mention`          | str       | positive / negative / none                                                      | 距離・コース適性への言及   |
| `equipment_change`     | bool      | true/false                                                                      | 装具変更への言及           |
| `temperament_concern`  | bool      | true/false                                                                      | 気性面の課題への言及       |
| `rest_context`         | str       | fresh / second_start / short_interval / none                                    | 休み明け文脈               |
| `gate_concern`         | bool      | true/false                                                                      | ゲート・発馬課題への言及   |
| `health_concern`       | bool      | true/false                                                                      | 健康・故障懸念への言及     |
| `body_mention`         | str       | positive / negative / none                                                      | 馬体への言及               |

#### confidence ルーブリック

| スコア | 基準                                     | 語例                                                               |
| ------ | ---------------------------------------- | ------------------------------------------------------------------ |
| 5      | 勝ち負けを明言。具体的根拠を伴う強い自信 | 「楽しみにしている」「決めたい」「もう本物」「本格化は間違いない」 |
| 4      | 好材料を挙げて前向き                     | 「上積み見込める」「いい状態で持ってこられた」「状態凄くいい」     |
| 3      | 可もなく不可もなく。淡々とした報告       | 「体調は維持」「デキはキープ」「展開次第」「条件が噛み合えば」     |
| 2      | 課題・不安材料が目立つ                   | 「いきなりはどうか」「まだ本調子でない」「まずは使ってから」       |
| 1      | 明確に期待薄                             | 「現状では厳しい」「叩き台」「どこまでやれるか」                   |

#### フィールド判定の注意事項

- **冒頭記号（◎○△）**: コメント本文ではなく `discourse_evaluation` カラムに格納済みのため、confidence の判定には使用しない
- **「体は立派」**: 競馬用語で「太め」の婉曲表現。`body_mention="negative"` とする
- **「改めて」「きっかけを」「何とか」**: 曖昧な願望であり `improvement_expected=false`
- **`prev_excuse_type` に `start` を含む**: ゲート・発馬を前走敗因とする場合に使用
- **`health_concern`**: 現在は回復している場合でも `true`（懸念の「言及」があること自体が情報）

#### Few-Shot 例

```
入力:
[1] 前走はオーバーペース。稽古では相変わらず掛かり気味で難しい馬だが、癖を知っている鞍上で改めて。
[2] 前回に比べれば、この中間は調整過程がいいし、前走を使った上積みは見込める。小回りの１７００メートルはいいイメージを持っているし、変わり身を期待したい。
[3] 長期休養明けになるが、爪の状態は落ち着いているし、体もできている。ただ、年齢的なものか動きにメリハリがないので、いきなりはどうか。
[4] 中間はゲート練習に力を入れました。ロケットスタートを切れるようならば、逃げ切りも可能。リラックスして臨めれば。
[5] 時計も詰めたし、もう本物と見ていいかな。ここを狙っていい状態で持ってこられた。先行力があって平坦の小倉は合う。
[6] ついていけなくはないですが、イレ込んで力を消耗して直線まで保たない感じで……。４キロ減騎手を起用してどこまで。
[7] 前走はきつめのハミに換えたのが裏目に出ていたので、更に換えて工夫してみます。芝、ダートは問わないので、ハミの効果で見直したい。

出力:
[
  {"horse_number":1,"confidence":3,"prev_excuse":true,"prev_excuse_type":"pace","improvement_expected":false,"fit_mention":"none","equipment_change":false,"temperament_concern":true,"rest_context":"none","gate_concern":false,"health_concern":false,"body_mention":"none"},
  {"horse_number":2,"confidence":4,"prev_excuse":false,"prev_excuse_type":null,"improvement_expected":true,"fit_mention":"positive","equipment_change":false,"temperament_concern":false,"rest_context":"second_start","gate_concern":false,"health_concern":false,"body_mention":"none"},
  {"horse_number":3,"confidence":2,"prev_excuse":false,"prev_excuse_type":null,"improvement_expected":false,"fit_mention":"none","equipment_change":false,"temperament_concern":false,"rest_context":"fresh","gate_concern":false,"health_concern":true,"body_mention":"positive"},
  {"horse_number":4,"confidence":4,"prev_excuse":false,"prev_excuse_type":null,"improvement_expected":false,"fit_mention":"none","equipment_change":false,"temperament_concern":false,"rest_context":"none","gate_concern":true,"health_concern":false,"body_mention":"none"},
  {"horse_number":5,"confidence":5,"prev_excuse":false,"prev_excuse_type":null,"improvement_expected":false,"fit_mention":"positive","equipment_change":false,"temperament_concern":false,"rest_context":"none","gate_concern":false,"health_concern":false,"body_mention":"positive"},
  {"horse_number":6,"confidence":1,"prev_excuse":false,"prev_excuse_type":null,"improvement_expected":false,"fit_mention":"none","equipment_change":false,"temperament_concern":true,"rest_context":"none","gate_concern":false,"health_concern":false,"body_mention":"none"},
  {"horse_number":7,"confidence":3,"prev_excuse":true,"prev_excuse_type":"other","improvement_expected":false,"fit_mention":"none","equipment_change":true,"temperament_concern":false,"rest_context":"none","gate_concern":false,"health_concern":false,"body_mention":"none"}
]
```

### 5.2 training_analysis 用プロンプト（v1.2）

`kb_training_analysis` に使用する。

#### 出力スキーマ（9フィールド）

| フィールド        | 型        | 値域                           | 説明               |
| ----------------- | --------- | ------------------------------ | ------------------ |
| `overall_score`   | int       | 1–5                            | 調教総合評価       |
| `fitness_trend`   | str       | improving / stable / declining | 状態変化の方向     |
| `intensity`       | str       | heavy / moderate / light       | 調教強度           |
| `movement_score`  | int       | 1–5                            | 動きの質           |
| `workmate_result` | str\|null | ahead / even / behind          | 併走結果           |
| `workmate_level`  | str\|null | superior / equal / inferior    | 併走相手の格       |
| `response`        | str\|null | light / moderate / hard        | 手応え（余裕度）   |
| `body_condition`  | str\|null | tightened / normal / heavy     | 馬体の状態         |
| `temperament`     | str\|null | calm / normal / high           | テンション・精神面 |

#### overall_score ルーブリック

| スコア | 基準                       | 語例                                                           |
| ------ | -------------------------- | -------------------------------------------------------------- |
| 5      | 絶好調。複数の好材料が揃う | 「文句なし」「万全」「素軽さ満点」「バネの利いたフットワーク」 |
| 4      | 好調。明確な好材料がある   | 「上々」「好気配」「仕上がり良好」「悪くはない」               |
| 3      | 普通。良くも悪くもない     | 「順調」「まずまず」「及第点」。情報が乏しい場合もここ         |
| 2      | やや不満。期待を下回る     | 「物足りず」「もうひとつ」「パッとしない」「案外」             |
| 1      | 不調。明確にネガティブ     | 「平凡」「脚が上がった」「ピリッとしない」「ダラッとした」     |

#### フィールド判定の注意事項

- **「遅れはしたが余裕残し」**: `workmate_result="behind"` + `response="light"` で表現する。意図的に追わなかった結果であり、`overall_score` は下げない
- **「追われて案外」**: `response="hard"` + `overall_score` を下げる判断材料
- **「ふっくらといい感じ」**: 肯定的文脈であり `body_condition="tightened"`。「太め」「絞り切れず」との区別に注意
- **「時計以上の動き」「数字以上に」**: 時計が凡庸でも動きの質を高く評価する文脈。`movement_score` に反映する
- **「一変？」**: 疑問形は根拠を伴わないため `fitness_trend="improving"` にしない
- **空欄**: `overall_score=3, movement_score=3, fitness_trend="stable", intensity="moderate"` で埋め、残りは null

#### Few-Shot 例

```
入力:
[1] テンションが高く、常に道中で掛かってしまう。一変？
[2] 熱心に乗り込まれた。楽な手応えで格上に先着して上々
[3] （空欄）
[4] 意欲的に追われたが、最後は完全に脚が上がった。平凡
[5] 軽く促されたが、前脚を高く上げて力強さ溢れるフットワーク。馬体も引き締まって及第点以上の仕上がり。
[6] 遅れはしたが無理はせず。実質の追い切りは先週末に済ませており、しっかりと追走先着。態勢整う。
[7] サッと流す程度。時計的にはごく平凡だが、数字以上に素軽さを感じさせる走りだった。馬体もふっくらといい感じ。仕上がりは良好。
[8] 前半少しハミを噛んだが、３角からは落ち着いていい伸びを見せていた。多少頭が高いのはいつものことでしっかり仕上がっている。

出力:
[
  {"horse_number":1,"overall_score":2,"fitness_trend":"stable","intensity":"moderate","movement_score":2,"workmate_result":null,"workmate_level":null,"response":null,"body_condition":null,"temperament":"high"},
  {"horse_number":2,"overall_score":5,"fitness_trend":"improving","intensity":"moderate","movement_score":5,"workmate_result":"ahead","workmate_level":"superior","response":"light","body_condition":null,"temperament":"normal"},
  {"horse_number":3,"overall_score":3,"fitness_trend":"stable","intensity":"moderate","movement_score":3,"workmate_result":null,"workmate_level":null,"response":null,"body_condition":null,"temperament":null},
  {"horse_number":4,"overall_score":1,"fitness_trend":"declining","intensity":"heavy","movement_score":1,"workmate_result":null,"workmate_level":null,"response":"hard","body_condition":null,"temperament":"normal"},
  {"horse_number":5,"overall_score":5,"fitness_trend":"improving","intensity":"light","movement_score":5,"workmate_result":null,"workmate_level":null,"response":"light","body_condition":"tightened","temperament":"normal"},
  {"horse_number":6,"overall_score":4,"fitness_trend":"stable","intensity":"light","movement_score":3,"workmate_result":"behind","workmate_level":null,"response":"light","body_condition":null,"temperament":"normal"},
  {"horse_number":7,"overall_score":4,"fitness_trend":"stable","intensity":"light","movement_score":4,"workmate_result":null,"workmate_level":null,"response":null,"body_condition":"tightened","temperament":"normal"},
  {"horse_number":8,"overall_score":4,"fitness_trend":"improving","intensity":"moderate","movement_score":4,"workmate_result":null,"workmate_level":null,"response":null,"body_condition":null,"temperament":"high"}
]
```

### 5.3 プロンプトバージョン管理

| バージョン | 変更内容                                                                                                                                                                                         |
| ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| v1.0       | 初版。stable_comment 8フィールド、training_analysis 9フィールド                                                                                                                                  |
| v1.1       | stable_comment に `gate_concern`, `health_concern`, `body_mention` を追加（計11フィールド）。`prev_excuse_type` に `start` を追加。ルーブリック語例を実データで拡充。Few-Shot を 5→7〜8 例に増量 |
| v1.2       | スキーマ変更なし。プロンプト文面を微調整し、LLM の解釈精度を向上。`PROMPT_VERSION` 定数を `v1.2` に更新                                                                                          |

プロンプトを改訂した場合は `prompt_version` を上げ、旧バージョンの結果と DB 上で共存させる。再生成は該当の `(llm_model, prompt_version)` を DELETE → 再 INSERT で行う。

---

## 6. ベクトル化パイプライン（Embedding）

### モデル選定

**Ruri v3-70m** を採用する。NAS（Synology DS1823xs+, Ryzen V1780B 4C/8T, GPU なし）上でローカル CPU 推論を行う。

| モデル                  | パラメータ | 次元 | メモリ  | 速度（目安） | 位置づけ         |
| ----------------------- | ---------- | ---- | ------- | ------------ | ---------------- |
| **Ruri v3-70m**（採用） | 70M        | 384  | ~280 MB | ~10 ms/件    | 日本語特化・軽量 |
| multilingual-e5-small   | 118M       | 384  | ~450 MB | ~15 ms/件    | 多言語対応       |
| Ruri v3-310m            | 315M       | 768  | ~1.2 GB | ~40 ms/件    | 日本語最高精度   |

**選定理由**:

- 名古屋大学開発の日本語特化モデルで、JMTEB ベンチマークで高スコア
- 384 次元・70M パラメータと軽量で、NAS の CPU 推論で十分な速度
- 競馬コメントは日本語のみのため、多言語モデルより特化モデルが適切
- API コスト不要（ローカル実行）

### 処理方式

```python
from sentence_transformers import SentenceTransformer

model = SentenceTransformer("cl-nagoya/ruri-v3-70m")

# バッチ処理（1レース分をまとめてエンコード）
texts = ["query: " + text for text in comment_texts]  # Ruri はプレフィックスが必要
vectors = model.encode(texts, normalize_embeddings=True)
```

### 容量見積もり（10年間）

年間 49,000 件 × 10 年 = 490,000 件。

| シナリオ        | 行数      | 純データ量 | HNSW 込み |
| --------------- | --------- | ---------- | --------- |
| 全件 × 5 カラム | 2,450,000 | 4.3 GB     | 6.4 GB    |
| 全件 × 3 カラム | 1,470,000 | 2.6 GB     | 3.8 GB    |

### 処理時間見積もり

10 年分の全件処理（245 万件）: ~10 ms/件 × 2,450,000 = **約 7 時間**。NAS の夜間バッチで実行可能。

---

## 7. LightGBM 特徴量変換

### JSONB → 特徴量の展開

```python
def flatten_stable_comment(r: dict) -> dict:
    """stable_comment の analysis_result を LightGBM 特徴量に展開する。"""
    return {
        "sc_confidence": r.get("confidence"),
        "sc_prev_excuse": int(r.get("prev_excuse", False)),
        "sc_prev_excuse_type": r.get("prev_excuse_type"),
        "sc_improvement": int(r.get("improvement_expected", False)),
        "sc_fit_mention": r.get("fit_mention"),
        "sc_equipment_change": int(r.get("equipment_change", False)),
        "sc_temperament_concern": int(r.get("temperament_concern", False)),
        "sc_rest_context": r.get("rest_context"),
        "sc_gate_concern": int(r.get("gate_concern", False)),
        "sc_health_concern": int(r.get("health_concern", False)),
        "sc_body_mention": r.get("body_mention"),
    }


def flatten_training_analysis(r: dict) -> dict:
    """training_analysis の analysis_result を LightGBM 特徴量に展開する。"""
    return {
        "ta_overall_score": r.get("overall_score"),
        "ta_fitness_trend": r.get("fitness_trend"),
        "ta_intensity": r.get("intensity"),
        "ta_movement_score": r.get("movement_score"),
        "ta_workmate_result": r.get("workmate_result"),
        "ta_workmate_level": r.get("workmate_level"),
        "ta_response": r.get("response"),
        "ta_body_condition": r.get("body_condition"),
        "ta_temperament": r.get("temperament"),
    }
```

### カテゴリカル特徴量の指定

```python
categorical_features = [
    "sc_prev_excuse_type", "sc_fit_mention", "sc_rest_context", "sc_body_mention",
    "ta_fitness_trend", "ta_intensity",
    "ta_workmate_result", "ta_workmate_level",
    "ta_response", "ta_body_condition", "ta_temperament",
]
```

null / None は LightGBM が欠損値として自動処理するため、無理に埋める必要はない。

### 派生特徴量（主観と客観の乖離）

厩舎コメント（主観）と調教解説（客観）を組み合わせた派生特徴量を生成する。

```python
# 陣営自信度 vs 調教実態の乖離
df["gap_confidence_vs_training"] = df["sc_confidence"] - df["ta_overall_score"]
```

| 値      | 解釈                       | 予測上の意味                       |
| ------- | -------------------------- | ---------------------------------- |
| +2 以上 | 陣営は強気だが調教は微妙   | 過信リスク（人気先行の危険）       |
| -2 以下 | 陣営は控えめだが調教は好調 | 穴候補（過小評価されている可能性） |
| -1〜+1  | 主観と客観が概ね一致       | 評価は妥当                         |

### 特徴量数サマリ

| ソース                                        | 特徴量数   | 型                       |
| --------------------------------------------- | ---------- | ------------------------ |
| `kb_stable_comment` 構造化                    | 11         | int / bool / categorical |
| `nk_stable_comment` 構造化                    | 11         | int / bool / categorical |
| `kb_training_analysis` 構造化                 | 9          | int / categorical        |
| `discourse_evaluation`（既存）                | 1          | categorical              |
| `kb_training_brief`（既存、キーワードマッチ） | 1〜3       | int / categorical        |
| 派生（乖離スコア等）                          | 1〜3       | int                      |
| **合計**                                      | **34〜39** | —                        |

### 特徴量の重要度予測

LightGBM の feature importance で上位に来やすいと予想される順。

| 順位 | 特徴量                                     | 理由                                   |
| ---- | ------------------------------------------ | -------------------------------------- |
| 1    | `sc_confidence`                            | 陣営の内部情報が最も直接的に反映される |
| 2    | `ta_overall_score`                         | 客観的な調教評価は成績と高相関         |
| 3    | `ta_fitness_trend`                         | 上昇/下降の方向は着順変動と直結        |
| 4    | `gap_confidence_vs_training`               | 主観と客観の乖離は穴馬検出に有効       |
| 5    | `sc_prev_excuse`                           | 前走敗因あり → 今走巻き返しのシグナル  |
| 6    | `ta_workmate_result` + `ta_workmate_level` | 格上先着は強力な好走シグナル           |
| 7    | `ta_response`                              | 楽な手応え = 余力あり                  |
| 8    | `sc_equipment_change`                      | 装具変更は劇的変化の可能性             |

---

## 8. コスト見積もり

### 前提条件

| 項目                   | 数値                           |
| ---------------------- | ------------------------------ |
| 年間出走数             | ~50,000 頭                     |
| `kb_stable_comment`    | 50,000 件/年                   |
| `nk_stable_comment`    | 50,000 件/年                   |
| `kb_training_analysis` | ~8,000 件/年（重賞 + OP のみ） |
| 合計分析タスク         | ~108,000 件/年                 |

### 年間コスト（gpt-5-nano 通常 API、日次更新）

| 項目                                  | トークン数 | 単価     | コスト  |
| ------------------------------------- | ---------- | -------- | ------- |
| 入力（システムプロンプト + コメント） | 19.8M      | $0.10/1M | $1.98   |
| 出力（JSON）                          | 16.5M      | $0.40/1M | $6.60   |
| **年間合計**                          |            |          | **~$8** |

### 歴史データバックフィル（10年分、Batch API）

Batch API は通常料金の **50% OFF** で処理できる。

| 項目                 | トークン数 | 単価（Batch） | コスト               |
| -------------------- | ---------- | ------------- | -------------------- |
| 入力                 | 198M       | $0.05/1M      | $9.90                |
| 出力                 | 165M       | $0.20/1M      | $33.00               |
| **バックフィル合計** |            |               | **~$43**（一回限り） |

通常 API で実行した場合は約 $86 となるため、Batch API により約 $43 のコスト削減となる。

### ベクトル化

API コストなし（NAS ローカル推論）。電気代のみ。

---

## 9. CLI コマンド

| コマンド                                                                 | 説明                                                                   |
| ------------------------------------------------------------------------ | ---------------------------------------------------------------------- |
| `extract-comments`                                                       | 実行日 ± 3日の kb_stable_comment から抽出してextracted に格納する       |
| `extract-comments --race-id 202602151012`                                | 特定レースのみ抽出                                                     |
| `extract-comments --start-date 2016-01-01 --end-date 2016-12-31`         | 期間指定で未処理分を抽出                                               |
| `extract-comments --force --start-date 2024-01-01 --end-date 2024-12-31` | 処理済みも含めて強制再抽出                                             |
| `analyze-comments`                                                       | 実行日 ± 3日の未処理コメントを通常 API で構造化する                    |
| `analyze-comments --batch`                                               | Batch API で構造化する（初回バックフィル / 再生成用）                  |
| `analyze-comments --race-id 202602151012`                                | 特定レースのみ処理（強制上書き）                                       |
| `analyze-comments --target-column kb_stable_comment`                     | 特定カラムのみ処理                                                     |
| `analyze-comments --start-date 2016-01-01 --end-date 2016-12-31`         | 期間指定で未処理分を対象                                               |
| `analyze-comments --force --start-date 2024-01-01 --end-date 2024-12-31` | 処理済みも含めて強制再処理                                             |
| `analyze-comments --dry-run`                                             | API を呼ばずにプロンプトを確認                                         |
| `embed-comments`                                                         | 実行日 ± 3日の未処理コメントをベクトル化する                           |
| `embed-comments --race-id 202602151012`                                  | 特定レースのみベクトル化                                               |
| `embed-comments --target-column kb_stable_comment_extracted`             | 特定カラムのみベクトル化                                               |
| `embed-comments --start-date 2016-01-01 --end-date 2016-12-31`           | 期間指定でベクトル化                                                   |
| `embed-comments --force --start-date 2024-01-01 --end-date 2024-12-31`   | 処理済みも含めて強制再ベクトル化                                       |

### Docker 実行

`ml-pipeline` コンテナ経由で実行する。

```bash
# 日次処理（抽出 → 構造化 → ベクトル化）
docker compose run --rm ml-pipeline extract-comments
docker compose run --rm ml-pipeline analyze-comments
docker compose run --rm ml-pipeline embed-comments

# 特定レースのみ（強制上書き）
docker compose run --rm ml-pipeline extract-comments --race-id 202602151012
docker compose run --rm ml-pipeline analyze-comments --race-id 202602151012
docker compose run --rm ml-pipeline embed-comments --race-id 202602151012

# バックフィル（抽出 → 構造化 → ベクトル化）
docker compose run --rm ml-pipeline extract-comments --start-date 2016-01-01 --end-date 2026-02-17
docker compose run --rm ml-pipeline analyze-comments --batch --start-date 2016-01-01 --end-date 2026-02-17
docker compose run --rm ml-pipeline embed-comments --start-date 2016-01-01 --end-date 2026-02-17

# 期間指定（2024年分のみ未処理分を対象）
docker compose run --rm ml-pipeline extract-comments --start-date 2024-01-01 --end-date 2024-12-31
docker compose run --rm ml-pipeline analyze-comments --start-date 2024-01-01 --end-date 2024-12-31
docker compose run --rm ml-pipeline embed-comments --start-date 2024-01-01 --end-date 2024-12-31

# 強制再処理（処理済みも含めて上書き）
docker compose run --rm ml-pipeline extract-comments --force --start-date 2024-01-01 --end-date 2024-12-31
docker compose run --rm ml-pipeline analyze-comments --force --start-date 2024-01-01 --end-date 2024-12-31
docker compose run --rm ml-pipeline embed-comments --force --start-date 2024-01-01 --end-date 2024-12-31

# ドライラン（API を呼ばずにプロンプトを確認）
docker compose run --rm ml-pipeline analyze-comments --dry-run
```

**注意**:

- `--start-date` / `--end-date` を省略すると実行日 ± 3日がデフォルトとなる（`load-data` / `scrape` と統一）。片方だけの指定はエラーとなる。
- `--batch` と `--race-id` は併用不可である。Batch API は大量処理向けであり、単一レースの処理には通常 API を使用する。
- `--force` 未指定時はデフォルトで差分処理（未処理分のみ）である。`--race-id` 指定時は常に強制上書きとなる。
- `--log-file` でログ出力先を指定できる。既定値は `extract-comments` が `logs/extract-comments.log`、`analyze-comments` が `logs/analyze-comments.log`、`embed-comments` が `logs/embed-comments.log` である。

---

## 10. 運用スケジュール

### 日次処理（レース翌日）— 通常 API

```
1. scraper コンテナ: scrape
   → race_entries_extra に厩舎コメント・調教解説を格納

2. ml-pipeline コンテナ: extract-comments
   → kb_stable_comment からプレフィックスを除去
   → kb_stable_comment_extracted に格納

3. ml-pipeline コンテナ: analyze-comments（通常 API）
   → 新規コメントを OpenAI API で即時構造化
   → race_comments_features に INSERT

4. ml-pipeline コンテナ: embed-comments
   → 新規コメント（_extracted 版）を Ruri v3-70m でベクトル化
   → race_comments_embeddings に INSERT
```

```bash
# 実行例（NAS 上の cron 等でスケジュール）
docker compose run --rm scraper
docker compose run --rm ml-pipeline extract-comments
docker compose run --rm ml-pipeline analyze-comments
docker compose run --rm ml-pipeline embed-comments
```

### 初回セットアップ（バックフィル）— Batch API

Batch API を使用してコストを 50% に抑える。結果の取得まで最大 24 時間かかるため、時間に余裕を持って実行する。

```bash
# 10年分の kb_stable_comment から抽出（数分で完了）
docker compose run --rm ml-pipeline extract-comments --start-date 2016-01-01 --end-date 2026-02-17

# 10年分のコメントを Batch API で一括構造化（約 $43、最大 24 時間）
docker compose run --rm ml-pipeline analyze-comments --batch --start-date 2016-01-01 --end-date 2026-02-17

# 10年分のコメントを一括ベクトル化（約 7 時間、NAS 夜間実行）
docker compose run --rm ml-pipeline embed-comments --start-date 2016-01-01 --end-date 2026-02-17
```

### プロンプト改訂時 — Batch API

全件再処理が必要なため、Batch API でコストを抑える。

```bash
# 1. prompt_version を v1.2 → v1.3 に更新

# 2. 新プロンプトで全件再生成（Batch API、旧バージョンは DB に残る）
docker compose run --rm ml-pipeline analyze-comments --batch --start-date 2016-01-01 --end-date 2026-02-17 --prompt-version v1.3

# 3. LightGBM で新旧の特徴量を比較し、精度向上を確認
```

---

## 11. 関連ドキュメント

- テーブル定義: [../database/tables-auxiliary.md §10-11](../database/tables-auxiliary.md#10-race_comments_featuresコメント構造化特徴量)
- ML 特徴量全体: [ml-features.md](ml-features.md)
- スクレイピング（データ取得元）: [../scraping/README.md](../scraping/README.md)
- ビュー定義（v_ml_features 等）: [../database/views.md](../database/views.md)
- CLI コマンド: [../operations/commands.md](../operations/commands.md)
- インデックス定義: [../database/indexes.md](../database/indexes.md)
