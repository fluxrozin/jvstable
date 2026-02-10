"""orchestration/phase_loaders/masters.py の拡張テスト.

_make_dump_path, _cleanup_dump, _dump_masters_stream, load_masters_phase
の未カバーパスをテストする。
"""

from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from jvstable.infra.dump_reader import DumpResult
from jvstable.orchestration.phase_loaders._config import ExecutionContext, LoadConfig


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


def _make_dump_result(
    return_code: int = 0,
    read_count: int = 0,
    download_count: int = 0,
    timestamp: str = "",
    output_path: str = "dummy.jsonl",
) -> DumpResult:
    """テスト用 DumpResult を生成するヘルパー."""
    return DumpResult(
        return_code=return_code,
        read_count=read_count,
        download_count=download_count,
        timestamp=timestamp,
        output_path=output_path,
    )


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
# _make_dump_path
# =============================================================================
class TestMakeDumpPath:
    """_make_dump_path のテスト."""

    def test_creates_directory(self, masters_mod) -> None:
        """data/dump ディレクトリが作成される."""
        with patch("pathlib.Path.mkdir") as mock_mkdir:
            with patch("time.time", return_value=1234567890):
                result = masters_mod._make_dump_path("test_label")
                # Windows のパス区切り文字を考慮
                assert "data" in result.replace("\\", "/")
                assert "dump" in result.replace("\\", "/")
                assert "test_label" in result
                assert "1234567890" in result
                mock_mkdir.assert_called_once_with(parents=True, exist_ok=True)

    def test_path_format(self, masters_mod) -> None:
        """パス形式が正しい."""
        with patch("pathlib.Path.mkdir"):
            with patch("time.time", return_value=1234567890):
                result = masters_mod._make_dump_path("DIFF_masters")
                assert result.endswith(".jsonl")
                assert "DIFF_masters" in result
                assert "1234567890" in result


# =============================================================================
# _cleanup_dump
# =============================================================================
class TestCleanupDump:
    """_cleanup_dump のテスト."""

    def test_file_exists(self, masters_mod) -> None:
        """ファイルが存在する場合は削除される."""
        with patch("os.path.exists", return_value=True):
            with patch("os.unlink") as mock_unlink:
                masters_mod._cleanup_dump("test.jsonl")
                mock_unlink.assert_called_once_with("test.jsonl")

    def test_file_not_exists(self, masters_mod) -> None:
        """ファイルが存在しない場合は何もしない."""
        with patch("os.path.exists", return_value=False):
            with patch("os.unlink") as mock_unlink:
                masters_mod._cleanup_dump("test.jsonl")
                mock_unlink.assert_not_called()

    def test_none_path(self, masters_mod) -> None:
        """パスが None の場合は何もしない."""
        with patch("os.path.exists") as mock_exists:
            masters_mod._cleanup_dump(None)
            mock_exists.assert_not_called()

    def test_os_error_handled(self, masters_mod) -> None:
        """OSError が発生しても例外を投げない."""
        with patch("os.path.exists", return_value=True):
            with patch("os.unlink", side_effect=OSError("Permission denied")):
                # 例外が発生しないことを確認
                masters_mod._cleanup_dump("test.jsonl")


# =============================================================================
# _dump_masters_stream
# =============================================================================
class TestDumpMastersStream:
    """_dump_masters_stream のテスト."""

    def test_reuse_existing_dump(self, masters_mod) -> None:
        """既存のダンプファイルを再利用する."""
        config = _make_config()
        existing_dump = "data/dump/existing.jsonl"

        with (
            patch.object(
                masters_mod,
                "load_progress",
                return_value={"key": {"dump_file_diff": existing_dump}},
            ),
            patch.object(masters_mod, "is_dump_complete", return_value=True),
            patch.object(masters_mod, "result_from_dump_file") as mock_result,
        ):
            mock_result.return_value = _make_dump_result(
                return_code=0, read_count=10, output_path=existing_dump
            )
            result = masters_mod._dump_masters_stream(
                config,
                "DIFF",
                "19860101000000",
                "DIFF_masters",
                "key",
                "dump_file_diff",
            )
            assert result is not None
            assert result.read_count == 10
            # 新規ダンプは実行されない
            config.api.dump_data.assert_not_called()

    def test_reuse_incomplete_dump_cleanup(self, masters_mod) -> None:
        """不完全なダンプファイルは削除される."""
        config = _make_config()
        existing_dump = "data/dump/incomplete.jsonl"

        with (
            patch.object(
                masters_mod,
                "load_progress",
                return_value={"key": {"dump_file_diff": existing_dump}},
            ),
            patch.object(masters_mod, "is_dump_complete", return_value=False),
            patch.object(masters_mod, "_cleanup_dump") as mock_cleanup,
            patch.object(masters_mod, "_make_dump_path", return_value="new.jsonl"),
            patch.object(
                config.api,
                "dump_data",
                return_value=_make_dump_result(read_count=0),
            ),
        ):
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

    def test_reuse_dump_no_data(self, masters_mod) -> None:
        """再利用したダンプファイルにデータがない場合."""
        config = _make_config()
        existing_dump = "data/dump/existing.jsonl"

        with (
            patch.object(
                masters_mod,
                "load_progress",
                return_value={"key": {"dump_file_diff": existing_dump}},
            ),
            patch.object(masters_mod, "is_dump_complete", return_value=True),
            patch.object(masters_mod, "result_from_dump_file") as mock_result,
            patch.object(masters_mod, "_cleanup_dump") as mock_cleanup,
        ):
            mock_result.return_value = _make_dump_result(
                return_code=0, read_count=0, output_path=existing_dump
            )
            result = masters_mod._dump_masters_stream(
                config,
                "DIFF",
                "19860101000000",
                "DIFF_masters",
                "key",
                "dump_file_diff",
            )
            assert result is None
            # データがない場合はファイルが削除される
            mock_cleanup.assert_called_with(existing_dump)

    def test_new_dump_success(self, masters_mod) -> None:
        """新規ダンプが成功する場合."""
        config = _make_config()
        new_dump = "data/dump/new.jsonl"

        with (
            patch.object(masters_mod, "load_progress", return_value={}),
            patch.object(masters_mod, "_make_dump_path", return_value=new_dump),
            patch.object(
                config.api,
                "dump_data",
                return_value=_make_dump_result(read_count=5, output_path=new_dump),
            ),
            patch.object(masters_mod, "save_progress_run") as mock_save,
        ):
            result = masters_mod._dump_masters_stream(
                config,
                "DIFF",
                "19860101000000",
                "DIFF_masters",
                "key",
                "dump_file_diff",
            )
            assert result is not None
            assert result.read_count == 5
            # 進捗に保存される
            mock_save.assert_called_once()

    def test_new_dump_no_data(self, masters_mod) -> None:
        """新規ダンプにデータがない場合."""
        config = _make_config()
        new_dump = "data/dump/new.jsonl"

        with (
            patch.object(masters_mod, "load_progress", return_value={}),
            patch.object(masters_mod, "_make_dump_path", return_value=new_dump),
            patch.object(
                config.api,
                "dump_data",
                return_value=_make_dump_result(read_count=0, output_path=new_dump),
            ),
            patch.object(masters_mod, "_cleanup_dump") as mock_cleanup,
        ):
            result = masters_mod._dump_masters_stream(
                config,
                "DIFF",
                "19860101000000",
                "DIFF_masters",
                "key",
                "dump_file_diff",
            )
            assert result is None
            # データがない場合はファイルが削除される
            mock_cleanup.assert_called_with(new_dump)

    def test_dump_error(self, masters_mod) -> None:
        """ダンプエラーが発生した場合."""
        config = _make_config()
        new_dump = "data/dump/new.jsonl"

        with (
            patch.object(masters_mod, "load_progress", return_value={}),
            patch.object(masters_mod, "_make_dump_path", return_value=new_dump),
            patch.object(
                config.api, "dump_data", side_effect=RuntimeError("dump error")
            ),
            patch.object(masters_mod, "_cleanup_dump") as mock_cleanup,
        ):
            result = masters_mod._dump_masters_stream(
                config,
                "DIFF",
                "19860101000000",
                "DIFF_masters",
                "key",
                "dump_file_diff",
            )
            assert result is None
            # エラー時もファイルが削除される
            mock_cleanup.assert_called_with(new_dump)


# =============================================================================
# load_masters_phase
# =============================================================================
class TestLoadMastersPhase:
    """load_masters_phase の拡張テスト."""

    def test_resume_diff(self, masters_mod, mock_engine) -> None:
        """DIFF のレジューム処理."""
        api = MagicMock()
        api.dump_data.return_value = _make_dump_result(
            read_count=5, output_path="diff.jsonl"
        )
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(engine=mock_engine, api=api, ctx=ctx)

        with (
            patch.object(
                masters_mod,
                "load_progress",
                side_effect=[
                    {"key": {"last_file_index_diff": 3}},  # DIFF のレジューム確認
                    {},  # DIFF の record_count_by_spec 取得
                ],
            ),
            patch.object(masters_mod, "get_progress_key", return_value="key"),
            patch.object(masters_mod, "set_etl_watermark"),
            patch.object(masters_mod, "_cleanup_dump"),
            patch.object(masters_mod, "_dump_masters_stream") as mock_dump,
        ):
            # _dump_masters_stream はモックされているので、その内部の load_progress は呼ばれない
            # DIFF のみを返し、DIFN は None を返す
            mock_dump.side_effect = [
                _make_dump_result(read_count=5, output_path="diff.jsonl"),  # DIFF
                None,  # DIFN
            ]
            result = masters_mod.load_masters_phase(config, 0.0)
            assert result is not None
            # read_and_save_data が resume_from_file_index=3 で呼ばれる
            call_args = read_and_save.call_args[0][0]
            assert call_args.resume_from_file_index == 3

    def test_resume_difn(self, masters_mod, mock_engine) -> None:
        """DIFN のレジューム処理."""
        api = MagicMock()
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(engine=mock_engine, api=api, ctx=ctx)

        with (
            patch.object(
                masters_mod,
                "load_progress",
                side_effect=[
                    {},  # DIFF 用（最初の呼び出し）
                    {},  # DIFF 用（record_count_by_spec 取得）
                    {"key": {"last_file_index_difn": 2}},  # DIFN 用（レジューム確認）
                    {},  # DIFN 用（record_count_by_spec 取得）
                ],
            ),
            patch.object(masters_mod, "get_progress_key", return_value="key"),
            patch.object(masters_mod, "set_etl_watermark"),
            patch.object(masters_mod, "_cleanup_dump"),
            patch.object(masters_mod, "_dump_masters_stream") as mock_dump,
        ):
            mock_dump.side_effect = [
                _make_dump_result(read_count=0),  # DIFF: データなし
                _make_dump_result(
                    read_count=3, output_path="difn.jsonl"
                ),  # DIFN: データあり
            ]
            result = masters_mod.load_masters_phase(config, 0.0)
            assert result is not None
            # read_and_save_data が resume_from_file_index=2 で呼ばれる
            call_args = read_and_save.call_args[0][0]
            assert call_args.resume_from_file_index == 2

    def test_watermark_set(self, masters_mod, mock_engine) -> None:
        """watermark が設定される."""
        api = MagicMock()
        config = _make_config(engine=mock_engine, api=api)

        with (
            patch.object(masters_mod, "load_progress", return_value={}),
            patch.object(masters_mod, "get_progress_key", return_value="key"),
            patch.object(masters_mod, "set_etl_watermark") as mock_watermark,
            patch.object(masters_mod, "_cleanup_dump"),
            patch.object(masters_mod, "_dump_masters_stream", return_value=None),
        ):
            masters_mod.load_masters_phase(config, 0.0)
            # watermark が設定される
            mock_watermark.assert_called_once()
            call_args = mock_watermark.call_args[0]
            assert call_args[1] == "masters"  # phase

    def test_diff_and_difn_flow(self, masters_mod, mock_engine) -> None:
        """DIFF → DIFN の順に処理される."""
        api = MagicMock()
        read_and_save = MagicMock()
        ctx = ExecutionContext(read_and_save_data=read_and_save)
        config = _make_config(engine=mock_engine, api=api, ctx=ctx)

        with (
            patch.object(masters_mod, "load_progress", return_value={}),
            patch.object(masters_mod, "get_progress_key", return_value="key"),
            patch.object(masters_mod, "set_etl_watermark"),
            patch.object(masters_mod, "_cleanup_dump"),
            patch.object(masters_mod, "_dump_masters_stream") as mock_dump,
        ):
            mock_dump.side_effect = [
                _make_dump_result(read_count=2, output_path="diff.jsonl"),  # DIFF
                _make_dump_result(read_count=3, output_path="difn.jsonl"),  # DIFN
            ]
            result = masters_mod.load_masters_phase(config, 0.0)
            assert result is not None
            # DIFF と DIFN の両方が処理される
            assert mock_dump.call_count == 2
            assert read_and_save.call_count == 2
