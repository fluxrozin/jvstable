"""ml.extractor の単体テスト."""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

from pytest_mock import MockerFixture

from jvstable.ml.extractor import CommentExtractor, extract_kb_comment


class TestExtractKbComment:
    """extract_kb_comment 関数のテスト."""

    def test_format_a_brackets(self) -> None:
        """形式 A（【】形式）からコメント本文を抽出する."""
        raw = "○オロパタジン【相沢師】前走はオーバーペース。稽古では相変わらず掛かり気味で難しい馬だが、癖を知っている鞍上で改めて。"
        result = extract_kb_comment(raw)
        assert (
            result
            == "前走はオーバーペース。稽古では相変わらず掛かり気味で難しい馬だが、癖を知っている鞍上で改めて。"
        )

    def test_format_a_double_circle(self) -> None:
        """形式 A で ◎ の評価記号に対応する."""
        raw = "◎マルカイシ【田中師】調教の動きが素晴らしい。"
        result = extract_kb_comment(raw)
        assert result == "調教の動きが素晴らしい。"

    def test_format_a_triangle(self) -> None:
        """形式 A で △ の評価記号に対応する."""
        raw = "△テスト馬【鈴木助手】久々でどこまで。"
        result = extract_kb_comment(raw)
        assert result == "久々でどこまで。"

    def test_format_b_dash(self) -> None:
        """形式 B（師名―― 形式）からコメント本文を抽出する."""
        raw = "○プルパレイ(ワンパンチを)\n\u3000北村助手――７歳馬だけに上積みはどうかと思いますが、状態は維持しています。ワンパンチが利けば。"
        result = extract_kb_comment(raw)
        assert (
            result
            == "７歳馬だけに上積みはどうかと思いますが、状態は維持しています。ワンパンチが利けば。"
        )

    def test_format_b_double_circle(self) -> None:
        """形式 B で ◎ の評価記号に対応する."""
        raw = "◎スムースベルベット(小倉合う)\n\u3000南田師――時計も詰めたし、もう本物と見ていいかな。"
        result = extract_kb_comment(raw)
        assert result == "時計も詰めたし、もう本物と見ていいかな。"

    def test_format_b_triangle(self) -> None:
        """形式 B で △ の評価記号に対応する."""
        raw = "△ユキノファラオ(爪良化も)\n\u3000小野次師――長期休養明けになるが、爪の状態は落ち着いている。"
        result = extract_kb_comment(raw)
        assert result == "長期休養明けになるが、爪の状態は落ち着いている。"

    def test_format_b_with_fullwidth_parens(self) -> None:
        """形式 B で全角括弧に対応する."""
        raw = "○テスト馬（期待大）\n\u3000山田師――状態は非常にいい。"
        result = extract_kb_comment(raw)
        assert result == "状態は非常にいい。"

    def test_no_match_returns_original(self) -> None:
        """パターン不一致時は元テキストを返す."""
        raw = "特にプレフィックスのないコメント。"
        result = extract_kb_comment(raw)
        assert result == "特にプレフィックスのないコメント。"

    def test_empty_string_returns_empty(self) -> None:
        """空文字列を渡すと空文字列を返す."""
        assert extract_kb_comment("") == ""

    def test_whitespace_stripped(self) -> None:
        """結果の前後の空白を除去する."""
        raw = "○テスト【師名】  コメント本文  "
        result = extract_kb_comment(raw)
        assert result == "コメント本文"

    def test_format_a_with_space_after_brackets(self) -> None:
        """形式 A で【】の後に空白がある場合も抽出できる."""
        raw = "○テスト馬【田中師】 調教は順調です。"
        result = extract_kb_comment(raw)
        assert result == "調教は順調です。"

    def test_format_b_multiline_comment(self) -> None:
        """形式 B で複数行コメントを正しく抽出する."""
        raw = "○テスト馬(前走好走)\n\u3000佐藤師――前走は良い内容だった。\n今回も期待したい。"
        result = extract_kb_comment(raw)
        assert result == "前走は良い内容だった。\n今回も期待したい。"


class TestCommentExtractorInit:
    """CommentExtractor の初期化テスト."""

    def test_engine_is_lazy(self) -> None:
        """エンジンは遅延生成される."""
        extractor = CommentExtractor()
        assert extractor._engine is None


class TestCommentExtractorFetchTargetRows:
    """fetch_target_rows のテスト."""

    def test_returns_rows_from_db(self, mocker: MockerFixture) -> None:
        """DB からレコードを取得して辞書リストを返す."""
        mock_row = (1, "202601010101", 1, date(2026, 1, 1), "○テスト【師名】コメント")
        mock_conn = MagicMock()
        mock_conn.__enter__ = MagicMock(return_value=mock_conn)
        mock_conn.__exit__ = MagicMock(return_value=False)
        mock_conn.execute.return_value.fetchall.return_value = [mock_row]

        mock_engine = MagicMock()
        mock_engine.connect.return_value = mock_conn

        extractor = CommentExtractor()
        extractor._engine = mock_engine

        rows = extractor.fetch_target_rows(
            since=date(2026, 1, 1), until=date(2026, 1, 31)
        )
        assert len(rows) == 1
        assert rows[0]["id"] == 1
        assert rows[0]["kb_stable_comment"] == "○テスト【師名】コメント"


class TestCommentExtractorRun:
    """CommentExtractor.run のテスト."""

    def test_run_extracts_and_saves(self, mocker: MockerFixture) -> None:
        """抽出して保存する."""
        rows = [
            {
                "id": 1,
                "race_id": "202601010101",
                "horse_number": 1,
                "race_date": date(2026, 1, 1),
                "kb_stable_comment": "○テスト【師名】コメント本文",
            },
        ]
        extractor = CommentExtractor()
        mocker.patch.object(extractor, "fetch_target_rows", return_value=rows)
        mock_save = mocker.patch.object(extractor, "save_extracted", return_value=1)

        total = extractor.run(since=date(2026, 1, 1), until=date(2026, 1, 31))
        assert total == 1
        saved_rows = mock_save.call_args[0][0]
        assert saved_rows[0]["extracted"] == "コメント本文"

    def test_run_no_targets_returns_zero(self, mocker: MockerFixture) -> None:
        """対象がない場合は 0 を返す."""
        extractor = CommentExtractor()
        mocker.patch.object(extractor, "fetch_target_rows", return_value=[])
        total = extractor.run()
        assert total == 0
