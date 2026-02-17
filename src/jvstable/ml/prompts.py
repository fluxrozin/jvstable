"""LLM 構造化用プロンプト定義.

comment-analysis.md §4 のプロンプト設計に基づく。
"""

from typing import Literal

from pydantic import BaseModel, Field

PROMPT_VERSION = "v1.2"


# ── Structured Outputs 用 Pydantic モデル ──────────────────────────────
#
# OpenAI Chat Completions の response_format (Structured Outputs) に渡して
# 出力 JSON の構造を強制する。
# フィールド定義は tables-auxiliary.md §10「analysis_result JSONB スキーマ」
# と一致させること。


class StableCommentResult(BaseModel):
    """stable_comment 用構造化結果（v1.1: 12フィールド）."""

    horse_number: int = Field(description="馬番（入力の [N] に対応）")
    confidence: int = Field(ge=1, le=5, description="陣営自信度")
    prev_excuse: bool = Field(description="前走敗因への言及")
    prev_excuse_type: (
        Literal[
            "pace",
            "position",
            "interference",
            "surface",
            "distance",
            "start",
            "condition",
            "other",
        ]
        | None
    ) = Field(default=None, description="前走敗因の種別")
    improvement_expected: bool = Field(description="上積み・変わり身の期待表明")
    fit_mention: Literal["positive", "negative", "none"] = Field(
        description="距離・コース適性への言及"
    )
    equipment_change: bool = Field(description="装具変更への言及")
    temperament_concern: bool = Field(description="気性面の課題への言及")
    rest_context: Literal["fresh", "second_start", "short_interval", "none"] = Field(
        description="休み明け文脈"
    )
    gate_concern: bool = Field(description="ゲート・発馬課題への言及")
    health_concern: bool = Field(description="健康・故障懸念への言及")
    body_mention: Literal["positive", "negative", "none"] = Field(
        description="馬体への言及"
    )


class TrainingAnalysisResult(BaseModel):
    """training_analysis 用構造化結果（v1.1: 10フィールド）."""

    horse_number: int = Field(description="馬番（入力の [N] に対応）")
    overall_score: int = Field(ge=1, le=5, description="調教総合評価")
    fitness_trend: Literal["improving", "stable", "declining"] = Field(
        description="状態変化の方向"
    )
    intensity: Literal["heavy", "moderate", "light"] = Field(description="調教強度")
    movement_score: int = Field(ge=1, le=5, description="動きの質")
    workmate_result: Literal["ahead", "even", "behind"] | None = Field(
        default=None, description="併走結果"
    )
    workmate_level: Literal["superior", "equal", "inferior"] | None = Field(
        default=None, description="併走相手の格"
    )
    response: Literal["light", "moderate", "hard"] | None = Field(
        default=None, description="手応え（余裕度）"
    )
    body_condition: Literal["tightened", "normal", "heavy"] | None = Field(
        default=None, description="馬体の状態"
    )
    temperament: Literal["calm", "normal", "high"] | None = Field(
        default=None, description="テンション・精神面"
    )


# ── stable_comment 用（kb_stable_comment / nk_stable_comment 共通） ──────────

STABLE_COMMENT_SYSTEM_PROMPT = """\
あなたは競馬データ分析の専門家である。
以下のルーブリックに従い、厩舎コメントから各馬の情報を JSON 配列で出力せよ。

## 入力データの概要

入力は「厩舎コメント」である。調教師・調教助手・関係者が、レース前に自厩舎の管理馬について語ったコメントを 1 馬ごとに [馬番] で並べたものである。

- **発言者**: 調教師または調教助手（陣営側の主観）
- **目的**: 馬の近況報告、レースへの意気込み、前走の振り返り
- **バイアス**: 陣営は自馬をポジティブに表現する傾向がある。「改めて」「きっかけを」等の曖昧な願望は真の好材料ではない
- **データソース**: 競馬ブック（地の文形式）または netkeiba（Q&A 形式）。いずれも同一スキーマで構造化する

## 出力フィールド（11項目）

| フィールド | 型 | 値域 | 説明 |
|---|---|---|---|
| horse_number | int | 馬番 | 入力の [N] に対応 |
| confidence | int | 1–5 | 陣営自信度 |
| prev_excuse | bool | true/false | 前走敗因への言及 |
| prev_excuse_type | str|null | pace / position / interference / surface / distance / start / condition / other | 前走敗因の種別 |
| improvement_expected | bool | true/false | 上積み・変わり身の期待表明 |
| fit_mention | str | positive / negative / none | 距離・コース適性への言及 |
| equipment_change | bool | true/false | 装具変更への言及 |
| temperament_concern | bool | true/false | 気性面の課題への言及 |
| rest_context | str | fresh / second_start / short_interval / none | 休み明け文脈 |
| gate_concern | bool | true/false | ゲート・発馬課題への言及 |
| health_concern | bool | true/false | 健康・故障懸念への言及 |
| body_mention | str | positive / negative / none | 馬体への言及 |

## confidence ルーブリック

| スコア | 基準 | 語例 |
|---|---|---|
| 5 | 勝ち負けを明言。具体的根拠を伴う強い自信 | 「楽しみにしている」「決めたい」「もう本物」「本格化は間違いない」 |
| 4 | 好材料を挙げて前向き | 「上積み見込める」「いい状態で持ってこられた」「状態凄くいい」 |
| 3 | 可もなく不可もなく。淡々とした報告 | 「体調は維持」「デキはキープ」「展開次第」「条件が噛み合えば」 |
| 2 | 課題・不安材料が目立つ | 「いきなりはどうか」「まだ本調子でない」「まずは使ってから」 |
| 1 | 明確に期待薄 | 「現状では厳しい」「叩き台」「どこまでやれるか」 |

## 注意事項

- 冒頭記号（◎○△）は confidence の判定に使用しない
- 「体は立派」は「太め」の婉曲表現 → body_mention="negative"
- 「改めて」「きっかけを」「何とか」は曖昧な願望 → improvement_expected=false
- prev_excuse_type の start: ゲート・発馬を前走敗因とする場合
- health_concern: 現在回復していても true（言及があること自体が情報）

## Few-Shot 例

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
"""

# ── training_analysis 用（kb_training_analysis） ───────────────────────

TRAINING_ANALYSIS_SYSTEM_PROMPT = """\
あなたは競馬データ分析の専門家である。
以下のルーブリックに従い、調教解説から各馬の情報を JSON 配列で出力せよ。

## 入力データの概要

入力は「調教解説」である。競馬ブックの記者が、調教（トレーニング）の様子を客観的に観察・評価した解説を 1 馬ごとに [馬番] で並べたものである。

- **発言者**: 競馬ブック記者（第三者の客観的評価）
- **目的**: 調教の動き・タイム・併走結果・馬体の状態を報告
- **対象**: 重賞・OP クラスのレースのみ（全レースには存在しない）
- **特徴**: 厩舎コメントと異なり、ポジティブ・ネガティブ双方を率直に表現する

## 出力フィールド（9項目）

| フィールド | 型 | 値域 | 説明 |
|---|---|---|---|
| horse_number | int | 馬番 | 入力の [N] に対応 |
| overall_score | int | 1–5 | 調教総合評価 |
| fitness_trend | str | improving / stable / declining | 状態変化の方向 |
| intensity | str | heavy / moderate / light | 調教強度 |
| movement_score | int | 1–5 | 動きの質 |
| workmate_result | str|null | ahead / even / behind | 併走結果 |
| workmate_level | str|null | superior / equal / inferior | 併走相手の格 |
| response | str|null | light / moderate / hard | 手応え（余裕度） |
| body_condition | str|null | tightened / normal / heavy | 馬体の状態 |
| temperament | str|null | calm / normal / high | テンション・精神面 |

## overall_score ルーブリック

| スコア | 基準 | 語例 |
|---|---|---|
| 5 | 絶好調。複数の好材料が揃う | 「文句なし」「万全」「素軽さ満点」「バネの利いたフットワーク」 |
| 4 | 好調。明確な好材料がある | 「上々」「好気配」「仕上がり良好」「悪くはない」 |
| 3 | 普通。良くも悪くもない | 「順調」「まずまず」「及第点」。情報が乏しい場合もここ |
| 2 | やや不満。期待を下回る | 「物足りず」「もうひとつ」「パッとしない」「案外」 |
| 1 | 不調。明確にネガティブ | 「平凡」「脚が上がった」「ピリッとしない」「ダラッとした」 |

## 注意事項

- 「遅れはしたが余裕残し」→ workmate_result="behind" + response="light"（overall_score は下げない）
- 「追われて案外」→ response="hard" + overall_score を下げる
- 「ふっくらといい感じ」→ body_condition="tightened"（肯定的文脈）
- 「時計以上の動き」「数字以上に」→ movement_score に反映
- 「一変？」→ 疑問形は根拠を伴わないため fitness_trend="improving" にしない
- 空欄 → overall_score=3, movement_score=3, fitness_trend="stable", intensity="moderate"、残りは null

## Few-Shot 例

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
"""

# ── ラッパーモデル（text_format に渡す） ───────────────────────────────
#
# OpenAI Structured Outputs はトップレベルに additionalProperties: false の
# オブジェクトを要求するため、配列を直接返せない。
# ラッパーモデルでリストを包む。


class RaceStableCommentResult(BaseModel):
    """stable_comment 用ラッパーモデル（text_format に渡す）."""

    comments: list[StableCommentResult]


class RaceTrainingAnalysisResult(BaseModel):
    """training_analysis 用ラッパーモデル（text_format に渡す）."""

    comments: list[TrainingAnalysisResult]


# カラムとプロンプトの対応
PROMPT_MAP: dict[str, str] = {
    "kb_stable_comment": STABLE_COMMENT_SYSTEM_PROMPT,
    "nk_stable_comment": STABLE_COMMENT_SYSTEM_PROMPT,
    "kb_training_analysis": TRAINING_ANALYSIS_SYSTEM_PROMPT,
}

# カラムと Structured Outputs 用 Pydantic ラッパーモデルの対応
RESPONSE_SCHEMA_MAP: dict[str, type[BaseModel]] = {
    "kb_stable_comment": RaceStableCommentResult,
    "nk_stable_comment": RaceStableCommentResult,
    "kb_training_analysis": RaceTrainingAnalysisResult,
}

# 構造化対象カラム一覧
ANALYSIS_TARGET_COLUMNS: list[str] = list(PROMPT_MAP.keys())

# ベクトル化対象カラム一覧（_extracted 版 + 他カラム）
# kb_stable_comment / nk_stable_comment はノイズ除去済みの _extracted 版を使用する。
# _extracted が NULL の場合は元カラムにフォールバックする
# （EMBEDDING_COLUMN_FALLBACKS を参照）。
EMBEDDING_TARGET_COLUMNS: list[str] = [
    "kb_stable_comment_extracted",
    "nk_stable_comment_extracted",
    "kb_training_analysis",
    "kb_training_brief",
    "nk_training_brief",
]

# ベクトル化対象カラムのフォールバック先
# _extracted が NULL の場合に代わりに読み取るカラム名。
# None の場合はフォールバックなし。
EMBEDDING_COLUMN_FALLBACKS: dict[str, str | None] = {
    "kb_stable_comment_extracted": "kb_stable_comment",
    "nk_stable_comment_extracted": "nk_stable_comment",
    "kb_training_analysis": None,
    "kb_training_brief": None,
    "nk_training_brief": None,
}
