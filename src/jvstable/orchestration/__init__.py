"""オーケストレーション層 - DataLoader の責務分割モジュール群.

依存の方向:
    cli/ → orchestration, loaders, core
    orchestration/ → loaders, core
    loaders/ → core
"""

from jvstable.orchestration.audit import check_integrity, format_integrity_output
from jvstable.orchestration.buffers import (
    CoursesBuffer,
    MasterBuffer,
    MiningBuffer,
    OddsBuffer,
    RaceBuffer,
    TrainingBuffer,
)
from jvstable.orchestration.check_stubs import (
    format_check_stubs_output,
    run_check_stubs,
)
from jvstable.orchestration.constants import (
    JV_GETS_BUFFER_SIZE,
    MASTER_BATCH_COMMIT_SIZE,
    MASTER_BATCH_UPSERT_SIZE,
    MINING_BATCH_UPSERT_SIZE,
    ODDS_BATCH_SIZE,
    ODDS_COMMIT_EVERY_BATCHES,
    ODDS_PARALLEL_MAX_WORKERS,
    ODDS_PARALLEL_THRESHOLD,
    ODDS_USE_COPY_STRATEGY,
    RACES_BATCH_COMMIT_SIZE,
)
from jvstable.orchestration.derived_columns import (
    update_all_derived_columns,
    update_interval_days,
    update_post_pace_position_4c_ratio,
    update_post_speed_figure,
)
from jvstable.orchestration.metrics import (
    METRICS_PREFIX,
    MetricsCollector,
    PhaseMetricsContext,
    emit_phase_metrics,
    format_elapsed,
    log_bottleneck_summary,
    log_phase_completion,
    log_processing_summary,
    with_phase_metrics,
)

# フェーズローダー
from jvstable.orchestration.phase_loaders import (
    ExecutionContext,
    LoadConfig,
    load_masters_phase,
    load_mining_phase,
    load_odds_phase,
    load_pedigree_phase,
    load_races_phase,
)
from jvstable.orchestration.phases import (
    PhaseContext,
    handle_courses_record,
    handle_master_record,
    handle_mining_record,
    handle_odds_record,
    handle_race_record,
    handle_training_record,
)
from jvstable.orchestration.progress import (
    ProgressManager,
    clear_progress_run,
    get_progress_key,
    load_progress,
    save_progress_run,
)
from jvstable.orchestration.read_loop import (
    log_file_progress,
    run_read_loop,
    skip_to_resume_point,
)

__all__ = [
    # progress
    "ProgressManager",
    "get_progress_key",
    "load_progress",
    "save_progress_run",
    "clear_progress_run",
    "check_integrity",
    "format_integrity_output",
    # check_stubs
    "run_check_stubs",
    "format_check_stubs_output",
    # metrics
    "MetricsCollector",
    "PhaseMetricsContext",
    "emit_phase_metrics",
    "format_elapsed",
    "log_bottleneck_summary",
    "log_phase_completion",
    "log_processing_summary",
    "with_phase_metrics",
    "METRICS_PREFIX",
    # derived_columns
    "update_interval_days",
    "update_post_pace_position_4c_ratio",
    "update_post_speed_figure",
    "update_all_derived_columns",
    # buffers
    "RaceBuffer",
    "TrainingBuffer",
    "MiningBuffer",
    "MasterBuffer",
    "CoursesBuffer",
    "OddsBuffer",
    # phases
    "PhaseContext",
    "handle_master_record",
    "handle_race_record",
    "handle_training_record",
    "handle_courses_record",
    "handle_mining_record",
    "handle_odds_record",
    # constants
    "MASTER_BATCH_COMMIT_SIZE",
    "MASTER_BATCH_UPSERT_SIZE",
    "RACES_BATCH_COMMIT_SIZE",
    "ODDS_COMMIT_EVERY_BATCHES",
    "ODDS_PARALLEL_THRESHOLD",
    "ODDS_PARALLEL_MAX_WORKERS",
    "JV_GETS_BUFFER_SIZE",
    "ODDS_BATCH_SIZE",
    "ODDS_USE_COPY_STRATEGY",
    "MINING_BATCH_UPSERT_SIZE",
    # loaders
    "ExecutionContext",
    "LoadConfig",
    "load_masters_phase",
    "load_races_phase",
    "load_odds_phase",
    "load_mining_phase",
    "load_pedigree_phase",
    # read_loop
    "run_read_loop",
    "log_file_progress",
    "skip_to_resume_point",
]
