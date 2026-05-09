"""派生カラム更新（derived_columns）のテスト."""

from unittest.mock import MagicMock

import pytest
from pytest_mock import MockerFixture

from jvstable.orchestration.derived_columns import (
    update_all_derived_columns,
    update_derived_column,
    update_interval_days,
    update_post_pace_position_4c_ratio,
    update_post_speed_figure,
)


@pytest.fixture
def mock_engine() -> MagicMock:
    """モックエンジンを返す."""
    engine = MagicMock()
    conn = MagicMock()
    engine.begin.return_value.__enter__ = MagicMock(return_value=conn)
    engine.begin.return_value.__exit__ = MagicMock(return_value=False)
    result = MagicMock()
    result.rowcount = 10
    conn.execute.return_value = result
    return engine


class TestUpdateIntervalDays:
    """update_interval_days のテスト."""

    def test_default_mode_includes_null_condition(self, mock_engine: MagicMock) -> None:
        """force=False の場合、SQL に IS NULL 条件が含まれる."""
        update_interval_days(mock_engine, force=False)
        call_args = mock_engine.begin().__enter__().execute.call_args
        sql_text = str(call_args[0][0])
        assert "interval_days IS NULL" in sql_text

    def test_force_mode_excludes_null_condition(self, mock_engine: MagicMock) -> None:
        """force=True の場合、SQL に IS NULL 条件が含まれない."""
        update_interval_days(mock_engine, force=True)
        call_args = mock_engine.begin().__enter__().execute.call_args
        sql_text = str(call_args[0][0])
        assert "interval_days IS NULL" not in sql_text

    def test_returns_rowcount(self, mock_engine: MagicMock) -> None:
        """更新行数を返す."""
        result = update_interval_days(mock_engine)
        assert result == 10


class TestUpdatePostPacePosition4cRatio:
    """update_post_pace_position_4c_ratio のテスト."""

    def test_default_mode_includes_null_condition(self, mock_engine: MagicMock) -> None:
        """force=False の場合、SQL に IS NULL 条件が含まれる."""
        update_post_pace_position_4c_ratio(mock_engine, force=False)
        call_args = mock_engine.begin().__enter__().execute.call_args
        sql_text = str(call_args[0][0])
        assert "post_pace_position_4c_ratio IS NULL" in sql_text

    def test_force_mode_excludes_null_condition(self, mock_engine: MagicMock) -> None:
        """force=True の場合、SQL に IS NULL 条件が含まれない."""
        update_post_pace_position_4c_ratio(mock_engine, force=True)
        call_args = mock_engine.begin().__enter__().execute.call_args
        sql_text = str(call_args[0][0])
        assert "post_pace_position_4c_ratio IS NULL" not in sql_text


class TestUpdatePostSpeedFigure:
    """update_post_speed_figure のテスト."""

    def test_default_mode_includes_null_condition(self, mock_engine: MagicMock) -> None:
        """force=False の場合、SQL に IS NULL 条件が含まれる."""
        update_post_speed_figure(mock_engine, force=False)
        call_args = mock_engine.begin().__enter__().execute.call_args
        sql_text = str(call_args[0][0])
        assert "post_speed_figure IS NULL" in sql_text

    def test_force_mode_excludes_null_condition(self, mock_engine: MagicMock) -> None:
        """force=True の場合、SQL に IS NULL 条件が含まれない."""
        update_post_speed_figure(mock_engine, force=True)
        call_args = mock_engine.begin().__enter__().execute.call_args
        sql_text = str(call_args[0][0])
        assert "post_speed_figure IS NULL" not in sql_text

    def test_sql_excludes_zero_post_time_sec(self, mock_engine: MagicMock) -> None:
        """SQL に post_time_sec > 0 ガードが含まれる（未走レース除外）."""
        update_post_speed_figure(mock_engine, force=False)
        call_args = mock_engine.begin().__enter__().execute.call_args
        sql_text = str(call_args[0][0])
        assert "post_time_sec > 0" in sql_text


class TestUpdateAllDerivedColumns:
    """update_all_derived_columns のテスト."""

    def test_calls_all_update_functions(self, mocker: MockerFixture) -> None:
        """全ての更新関数を呼び出す."""
        mock_interval = mocker.patch(
            "jvstable.orchestration.derived_columns.update_interval_days"
        )
        mock_4c = mocker.patch(
            "jvstable.orchestration.derived_columns.update_post_pace_position_4c_ratio"
        )
        mock_speed = mocker.patch(
            "jvstable.orchestration.derived_columns.update_post_speed_figure"
        )
        mock_interval.return_value = 10
        mock_4c.return_value = 20
        mock_speed.return_value = 30
        engine = MagicMock()
        result = update_all_derived_columns(engine, force=True)

        mock_interval.assert_called_once_with(engine, force=True, since_date=None)
        mock_4c.assert_called_once_with(engine, force=True, since_date=None)
        mock_speed.assert_called_once_with(engine, force=True, since_date=None)
        assert result == {
            "interval_days": 10,
            "post_pace_position_4c_ratio": 20,
            "post_speed_figure": 30,
        }


class TestUpdateDerivedColumn:
    """update_derived_column のテスト."""

    def test_target_all(self, mocker: MockerFixture) -> None:
        """target='all' で全カラムを更新."""
        mock_all = mocker.patch(
            "jvstable.orchestration.derived_columns.update_all_derived_columns"
        )
        mock_all.return_value = {"a": 1, "b": 2, "c": 3}
        engine = MagicMock()
        result = update_derived_column(engine, "all", force=False)
        mock_all.assert_called_once_with(engine, force=False, since_date=None)
        assert result == {"a": 1, "b": 2, "c": 3}

    def test_target_interval_days(self, mocker: MockerFixture) -> None:
        """target='interval_days' で interval_days のみ更新."""
        mock_fn = mocker.patch(
            "jvstable.orchestration.derived_columns.update_interval_days"
        )
        mock_fn.return_value = 50
        engine = MagicMock()
        result = update_derived_column(engine, "interval_days", force=True)
        mock_fn.assert_called_once_with(engine, force=True, since_date=None)
        assert result == {"interval_days": 50}

    def test_target_post_pace_position_4c_ratio(self, mocker: MockerFixture) -> None:
        """target='post_pace_position_4c_ratio' で該当カラムのみ更新."""
        mock_fn = mocker.patch(
            "jvstable.orchestration.derived_columns.update_post_pace_position_4c_ratio"
        )
        mock_fn.return_value = 60
        engine = MagicMock()
        result = update_derived_column(
            engine, "post_pace_position_4c_ratio", force=False
        )
        mock_fn.assert_called_once_with(engine, force=False, since_date=None)
        assert result == {"post_pace_position_4c_ratio": 60}

    def test_target_post_speed_figure(self, mocker: MockerFixture) -> None:
        """target='post_speed_figure' で該当カラムのみ更新."""
        mock_fn = mocker.patch(
            "jvstable.orchestration.derived_columns.update_post_speed_figure"
        )
        mock_fn.return_value = 70
        engine = MagicMock()
        result = update_derived_column(engine, "post_speed_figure", force=True)
        mock_fn.assert_called_once_with(engine, force=True, since_date=None)
        assert result == {"post_speed_figure": 70}

    def test_invalid_target_raises_error(self) -> None:
        """不正な target は ValueError."""
        engine = MagicMock()
        with pytest.raises(ValueError, match="不明な target"):
            update_derived_column(engine, "invalid_target", force=False)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
