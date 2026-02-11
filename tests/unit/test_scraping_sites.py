"""scraping.sites の単体テスト."""

from __future__ import annotations

import pytest

from jvstable.scraping.sites.keibabook import (
    KeibabookCredentials,
    _parse_danwa_text,
    race_id_to_keibabook,
)


class TestRaceIdToKeibabook:
    """race_id_to_keibabook のテスト."""

    def test_race_id_to_keibabook_success(self) -> None:
        """race_id_to_keibabook が正常に変換する."""
        # 阪神09, 1回, 1日, 1R（新形式: YYYYMMDDJJRR）
        jv_race_id = "202101010901"
        kb_race_id = race_id_to_keibabook(
            jv_race_id, round_number="01", day_number="01"
        )
        assert kb_race_id == "202101010101"  # 1回, 阪神01, 1日, 1R

    def test_race_id_to_keibabook_tokyo(self) -> None:
        """東京競馬場の変換をテストする."""
        # 東京05, 2回, 3日, 5R（新形式: YYYYMMDDJJRR）
        jv_race_id = "202103010505"
        kb_race_id = race_id_to_keibabook(
            jv_race_id, round_number="02", day_number="03"
        )
        assert kb_race_id == "202102040305"  # 2回, 東京04, 3日, 5R

    def test_race_id_to_keibabook_kyoto(self) -> None:
        """京都競馬場の変換をテストする."""
        # 京都08, 3回, 2日, 10R（新形式: YYYYMMDDJJRR）
        jv_race_id = "202306010810"
        kb_race_id = race_id_to_keibabook(
            jv_race_id, round_number="03", day_number="02"
        )
        assert kb_race_id == "202303000210"  # 3回, 京都00, 2日, 10R

    def test_race_id_to_keibabook_invalid_length(self) -> None:
        """race_id の長さが不正な場合 ValueError を送出する."""
        with pytest.raises(ValueError, match="race_id は 12 桁である必要がある"):
            race_id_to_keibabook("12345")

    def test_race_id_to_keibabook_invalid_course_cd(self) -> None:
        """未対応の course_cd の場合 ValueError を送出する."""
        with pytest.raises(ValueError, match="未対応の course_cd"):
            race_id_to_keibabook("202101019901")  # course_cd=99 は未対応


class TestParseDanwaText:
    """_parse_danwa_text のテスト."""

    def test_parse_danwa_text_with_marker(self) -> None:
        """評価記号付きの談話テキストをパースする."""
        text = "◎サクラバクシンオー【出典】この馬は好調です。"
        marker, source, content = _parse_danwa_text(text)
        assert marker == "◎"
        assert source == "出典"
        assert content == "この馬は好調です。"

    def test_parse_danwa_text_without_marker(self) -> None:
        """評価記号なしの談話テキストをパースする."""
        text = "サクラバクシンオー【出典】この馬は好調です。"
        marker, source, content = _parse_danwa_text(text)
        assert marker is None or marker == ""
        assert source == "出典"
        assert content == "この馬は好調です。"

    def test_parse_danwa_text_multiline(self) -> None:
        """複数行の談話テキストをパースする."""
        text = "○テスト馬【出典】\n1行目\n2行目\n3行目"
        marker, source, content = _parse_danwa_text(text)
        assert marker == "○"
        assert source == "出典"
        assert content == "1行目\n2行目\n3行目"  # strip() で先頭の改行が削除される

    def test_parse_danwa_text_no_source(self) -> None:
        """出典がない談話テキストをパースする."""
        text = "サクラバクシンオーこの馬は好調です。"
        marker, source, content = _parse_danwa_text(text)
        # 【】が含まれない場合、コメント全体を content に返す
        assert marker is None
        assert source is None
        assert content == "サクラバクシンオーこの馬は好調です。"


class TestKeibabookCredentials:
    """KeibabookCredentials のテスト."""

    def test_keibabook_credentials_creation(self) -> None:
        """KeibabookCredentials の作成をテストする."""
        creds = KeibabookCredentials(username="test_user", password="test_pass")
        assert creds.username == "test_user"
        assert creds.password == "test_pass"

    def test_keibabook_credentials_from_env_success(self) -> None:
        """環境変数から認証情報を取得する."""
        import os
        from unittest.mock import patch

        with patch.dict(
            os.environ,
            {"KEIBABOOK_USERNAME": "env_user", "KEIBABOOK_PASSWORD": "env_pass"},
        ):
            creds = KeibabookCredentials.from_env()
            assert creds is not None
            assert creds.username == "env_user"
            assert creds.password == "env_pass"

    def test_keibabook_credentials_from_env_none(self) -> None:
        """環境変数が未設定の場合 None を返す."""
        import os
        from unittest.mock import patch

        with patch.dict(os.environ, {}, clear=True):
            creds = KeibabookCredentials.from_env()
            assert creds is None

    def test_keibabook_credentials_from_env_partial(self) -> None:
        """環境変数が一部のみ設定されている場合 None を返す."""
        import os
        from unittest.mock import patch

        # 環境変数を削除してから一部のみ設定
        with patch.dict(os.environ, {}, clear=True):
            os.environ["KEIBABOOK_USERNAME"] = "env_user"
            # KEIBABOOK_PASSWORD は設定しない
            creds = KeibabookCredentials.from_env()
            assert creds is None
            # クリーンアップ
            del os.environ["KEIBABOOK_USERNAME"]
