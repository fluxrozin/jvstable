"""orchestration/phase_loaders/masters.py の拡張テスト.

make_dump_path, cleanup_dump, _dump_masters_stream, load_masters_phase
の未カバーパスをテストする。
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.infra import dump_manager as dm_mod
from jvstable.orchestration.phase_loaders._config import ExecutionContext, LoadConfig
from tests.helpers import make_dump_result


@pytest.fixture()
def masters_mod():
    """masters モジュールをインポートする fixture."""
    from jvstable.orchestration.phase_loaders import masters

    return masters


@pytest.fixture()
def mock_engine():
    """モックエンジンを生成する fixture."""
    engine = MagicMock()
    mock_conn = MagicMock()
    engine.begin.return_value.__enter__ = MagicMock(return_value=mock_conn)
    engine.begin.return_value.__exit__ = MagicMock(return_value=False)
    return engine


def _make_config(
    engine: MagicMock | None = None,
    api: MagicMock | None = None,
    ctx: ExecutionContext | None = None,
    **kwargs,
) -> LoadConfig:
    """テスト用 LoadConfig を生成するヘルパー."""
    return LoadConfig(
        engine=engine or MagicMock(),
        api=api or MagicMock(),
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="masters",
        fromtime="20231231000000",
        option=1,
        ctx=ctx,
        **kwargs,
    )


# =============================================================================
# make_dump_path（dump_manager モジュール）
# =============================================================================
class TestMakeDumpPath:
    """make_dump_path のテスト."""

    def test_creates_directory(self, mocker: MockerFixture) -> None:
        """data/dump ディレクトリが作成される."""
        mock_mkdir = mocker.patch("pathlib.Path.mkdir")
        mocker.patch("time.time", return_value=1234567890)
        result = dm_mod.make_dump_path("test_label")
        # Windows のパス区切り文字を考慮
        assert "data" in result.replace("\\", "/")
        assert "dump" in result.replace("\\", "/")
        assert "test_label" in result
        assert "1234567890" in result
        mock_mkdir.assert_called_once_with(parents=True, exist_ok=True)

    def test_path_format(self, mocker: MockerFixture) -> None:
        """パス形式が正しい."""
        mocker.patch("pathlib.Path.mkdir")
        mocker.patch("time.time", return_value=1234567890)
        result = dm_mod.make_dump_path("DIFF_masters")
        assert result.endswith(".jsonl")
        assert "DIFF_masters" in result
        assert "1234567890" in result


# =============================================================================
# cleanup_dump（dump_manager モジュール）
# =============================================================================
class TestCleanupDump:
    """cleanup_dump のテスト."""

    def test_file_exists(self, mocker: MockerFixture) -> None:
        """ファイルと .loaded サイドカーが存在する場合は両方削除される."""
        mocker.patch("os.path.exists", return_value=True)
        mock_unlink = mocker.patch("os.unlink")
        dm_mod.cleanup_dump("test.jsonl")
        assert mock_unlink.call_count == 2
        mock_unlink.assert_any_call("test.jsonl")
        mock_unlink.assert_any_call("test.jsonl.loaded")

    def test_file_not_exists(self, mocker: MockerFixture) -> None:
        """ファイルが存在しない場合は何もしない."""
        mocker.patch("os.path.exists", return_value=False)
        mock_unlink = mocker.patch("os.unlink")
        dm_mod.cleanup_dump("test.jsonl")
        mock_unlink.assert_not_called()

    def test_none_path(self, mocker: MockerFixture) -> None:
        """パスが None の場合は何もしない."""
        mock_exists = mocker.patch("os.path.exists")
        dm_mod.cleanup_dump(None)
        mock_exists.assert_not_called()

    def test_os_error_handled(self, mocker: MockerFixture) -> None:
        """OSError が発生しても例外を投げない（warning ログが出力される）."""
        mocker.patch("os.path.exists", return_value=True)
        mocker.patch("os.unlink", side_effect=OSError("Permission denied"))
        # 例外が発生しないことを確認
        dm_mod.cleanup_dump("test.jsonl")


# =============================================================================
# _dump_masters_stream
# =============================================================================
class TestDumpMastersStream:
    """_dump_masters_stream のテスト."""

    def test_reuse_existing_dump(self, masters_mod, mocker: MockerFixture) -> None:
        """既存のダンプファイルを再利用する."""
        config = _make_config()
        existing_dump = "data/dump/existing.jsonl"

        mocker.patch.object(
            masters_mod,
            "load_progress",
            return_value={"key": {"dump_file_diff": existing_dump}},
        )
        mocker.patch.object(masters_mod, "is_dump_complete", return_value=True)
        mocker.patch.object(masters_mod, "is_dump_loaded", return_value=False)
        mock_result = mocker.patch.object(masters_mod, "result_from_dump_file")
        mock_result.return_value = make_dump_result(
            return_code=0, read_count=10, output_path=existing_dump
        )
        result, is_live = masters_mod._dump_masters_stream(
            config,
            "DIFF",
            "19860101000000",
            "DIFF_masters",
            "key",
            "dump_file_diff",
        )
        assert result is not None
        assert result.read_count == 10
        assert is_live is False
        # 新規ダンプは実行されない
        config.api.start_dump.assert_not_called()

    def test_reuse_incomplete_dump_cleanup(
        self, masters_mod, mocker: MockerFixture
    ) -> None:
        """不完全なダンプファイルは削除される."""
        config = _make_config()
        existing_dump = "data/dump/incomplete.jsonl"

        mocker.patch.object(
            masters_mod,
            "load_progress",
            return_value={"key": {"dump_file_diff": existing_dump}},
        )
        mocker.patch.object(masters_mod, "is_dump_complete", return_value=False)
        mock_cleanup = mocker.patch.object(masters_mod, "cleanup_dump")
        mocker.patch.object(masters_mod, "make_dump_path", return_value="new.jsonl")
        mocker.patch.object(
            config.api,
            "start_dump",
            return_value=make_dump_result(read_count=0),
        )
        masters_mod._dump_masters_stream(
            config,
            "DIFF",
            "19860101000000",
            "DIFF_masters",
            "key",
            "dump_file_diff",
        )
        # 不完全なファイルが削除される（最初の呼び出し）
        cleanup_calls = [call[0][0] for call in mock_cleanup.call_args_list]
        assert existing_dump in cleanup_calls

    def test_reuse_dump_no_data(self, masters_mod, mocker: MockerFixture) -> None:
        """再利用したダンプファイルにデータがない場合."""
        config = _make_config()
        existing_dump = "data/dump/existing.jsonl"

        mocker.patch.object(
            masters_mod,
            "load_progress",
            return_value={"key": {"dump_file_diff": existing_dump}},
        )
        mocker.patch.object(masters_mod, "is_dump_complete", return_value=True)
        mocker.patch.object(masters_mod, "is_dump_loaded", return_value=False)
        mock_result = mocker.patch.object(masters_mod, "result_from_dump_file")
        mock_cleanup = mocker.patch.object(masters_mod, "cleanup_dump")
        mock_result.return_value = make_dump_result(
            return_code=0, read_count=0, output_path=existing_dump
        )
        result, is_live = masters_mod._dump_masters_stream(
            config,
            "DIFF",
            "19860101000000",
            "DIFF_masters",
            "key",
            "dump_file_diff",
        )
        assert result is None
        assert is_live is False
        # データがない場合はファイルが削除される
        mock_cleanup.assert_called_with(existing_dump)

    def test_new_dump_success(self, masters_mod, mocker: MockerFixture) -> None:
        """新規ダンプが成功する場合."""
        config = _make_config()
        new_dump = "data/dump/new.jsonl"

        mocker.patch.object(masters_mod, "load_progress", return_value={})
        mocker.patch.object(masters_mod, "make_dump_path", return_value=new_dump)
        mocker.patch.object(
            config.api,
            "start_dump",
            return_value=make_dump_result(read_count=5, output_path=new_dump),
        )
        mock_save = mocker.patch.object(masters_mod, "save_progress_run")
        result, is_live = masters_mod._dump_masters_stream(
            config,
            "DIFF",
            "19860101000000",
            "DIFF_masters",
            "key",
            "dump_file_diff",
        )
        assert result is not None
        assert result.read_count == 5
        assert is_live is True
        # 進捗に保存される
        mock_save.assert_called_once()

    def test_new_dump_no_data(self, masters_mod, mocker: MockerFixture) -> None:
        """新規ダンプにデータがない場合."""
        config = _make_config()
        new_dump = "data/dump/new.jsonl"

        mocker.patch.object(masters_mod, "load_progress", return_value={})
        mocker.patch.object(masters_mod, "make_dump_path", return_value=new_dump)
        mocker.patch.object(
            config.api,
            "start_dump",
            return_value=make_dump_result(read_count=0, output_path=new_dump),
        )
        mock_cleanup = mocker.patch.object(masters_mod, "cleanup_dump")
        result, is_live = masters_mod._dump_masters_stream(
            config,
            "DIFF",
            "19860101000000",
            "DIFF_masters",
            "key",
            "dump_file_diff",
        )
        assert result is None
        assert is_live is False
        # データがない場合はファイルが削除される
        mock_cleanup.assert_called_with(new_dump)

    def test_dump_error(self, masters_mod, mocker: MockerFixture) -> None:
        """ダンプエラーが発生した場合."""
        config = _make_config()
        new_dump = "data/dump/new.jsonl"

        mocker.patch.object(masters_mod, "load_progress", return_value={})
        mocker.patch.object(masters_mod, "make_dump_path", return_value=new_dump)
        mocker.patch.object(
            config.api, "start_dump", side_effect=RuntimeError("dump error")
        )
        mock_cleanup = mocker.patch.object(masters_mod, "cleanup_dump")
        result, is_live = masters_mod._dump_masters_stream(
            config,
            "DIFF",
            "19860101000000",
            "DIFF_masters",
            "key",
            "dump_file_diff",
        )
        assert result is None
        assert is_live is False
        # エラー時もファイルが削除される
        mock_cleanup.assert_called_with(new_dump)


# =============================================================================
# load_masters_phase
# =============================================================================
class TestLoadMastersPhase:
    """load_masters_phase の拡張テスト."""

    def test_resume_diff(self, masters_mod, mock_engine, mocker: MockerFixture) -> None:
        """DIFF のレジューム処理."""
        api = MagicMock()
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(engine=mock_engine, api=api, ctx=ctx)

        mocker.patch.object(
            masters_mod,
            "load_progress",
            side_effect=[
                {"key": {"last_file_index_diff": 3}},  # DIFF のレジューム確認
                {},  # DIFF の record_count_by_spec 取得
            ],
        )
        mocker.patch.object(masters_mod, "get_progress_key", return_value="key")
        mocker.patch.object(masters_mod, "set_etl_watermark")
        mocker.patch.object(masters_mod, "cleanup_dump")
        mocker.patch.object(masters_mod, "mark_dump_loaded")
        mock_dump = mocker.patch.object(masters_mod, "_dump_masters_stream")
        mock_dump.side_effect = [
            (make_dump_result(read_count=5, output_path="diff.jsonl"), True),  # DIFF
            (None, False),  # DIFN
        ]
        result = masters_mod.load_masters_phase(config, 0.0)
        assert result is not None
        # read_and_save_data が resume_from_file_index=3 で呼ばれる
        call_args = read_and_save.call_args[0][0]
        assert call_args.resume_from_file_index == 3

    def test_resume_difn(self, masters_mod, mock_engine, mocker: MockerFixture) -> None:
        """DIFN のレジューム処理."""
        api = MagicMock()
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(engine=mock_engine, api=api, ctx=ctx)

        mocker.patch.object(
            masters_mod,
            "load_progress",
            side_effect=[
                {"key": {"last_file_index_difn": 2}},  # DIFN 用（レジューム確認）
                {},  # DIFN 用（record_count_by_spec 取得）
            ],
        )
        mocker.patch.object(masters_mod, "get_progress_key", return_value="key")
        mocker.patch.object(masters_mod, "set_etl_watermark")
        mocker.patch.object(masters_mod, "cleanup_dump")
        mocker.patch.object(masters_mod, "mark_dump_loaded")
        mock_dump = mocker.patch.object(masters_mod, "_dump_masters_stream")
        mock_dump.side_effect = [
            (None, False),  # DIFF: データなし
            (
                make_dump_result(read_count=3, output_path="difn.jsonl"),
                True,
            ),  # DIFN: データあり
        ]
        result = masters_mod.load_masters_phase(config, 0.0)
        assert result is not None
        # read_and_save_data が resume_from_file_index=2 で呼ばれる
        call_args = read_and_save.call_args[0][0]
        assert call_args.resume_from_file_index == 2

    def test_watermark_set(
        self, masters_mod, mock_engine, mocker: MockerFixture
    ) -> None:
        """watermark が設定される."""
        api = MagicMock()
        config = _make_config(engine=mock_engine, api=api)

        mocker.patch.object(masters_mod, "load_progress", return_value={})
        mocker.patch.object(masters_mod, "get_progress_key", return_value="key")
        mock_watermark = mocker.patch.object(masters_mod, "set_etl_watermark")
        mocker.patch.object(masters_mod, "cleanup_dump")
        mocker.patch.object(masters_mod, "mark_dump_loaded")
        mocker.patch.object(
            masters_mod, "_dump_masters_stream", return_value=(None, False)
        )
        masters_mod.load_masters_phase(config, 0.0)
        # watermark が設定される
        mock_watermark.assert_called_once()
        call_args = mock_watermark.call_args[0]
        assert call_args[1] == "masters"  # phase

    def test_diff_and_difn_flow(
        self, masters_mod, mock_engine, mocker: MockerFixture
    ) -> None:
        """DIFF → DIFN の順に処理される."""
        api = MagicMock()
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(engine=mock_engine, api=api, ctx=ctx)

        mocker.patch.object(masters_mod, "load_progress", return_value={})
        mocker.patch.object(masters_mod, "get_progress_key", return_value="key")
        mocker.patch.object(masters_mod, "set_etl_watermark")
        mocker.patch.object(masters_mod, "cleanup_dump")
        mocker.patch.object(masters_mod, "mark_dump_loaded")
        mock_dump = mocker.patch.object(masters_mod, "_dump_masters_stream")
        mock_dump.side_effect = [
            (make_dump_result(read_count=2, output_path="diff.jsonl"), True),  # DIFF
            (make_dump_result(read_count=3, output_path="difn.jsonl"), True),  # DIFN
        ]
        result = masters_mod.load_masters_phase(config, 0.0)
        assert result is not None
        # DIFF と DIFN の両方が処理される
        assert mock_dump.call_count == 2
        assert read_and_save.call_count == 2
