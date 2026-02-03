"""データロード責務ごとのモジュール.

マスタ・レース・オッズ・コース・調教・マイニングの UPSERT を提供する。
"""

from jvstable.loaders.courses import (
    upsert_course,
    upsert_course_records_batch,
    upsert_courses_batch,
)
from jvstable.loaders.training import upsert_training_record
from jvstable.loaders.masters import (
    MASTER_BATCH_UPSERT_SIZE,
    dedupe_rows_by_key,
    ensure_stub_masters_for_race_entries,
    upsert_breeder,
    upsert_breeders_batch,
    upsert_horse,
    upsert_horses_batch,
    upsert_jockey,
    upsert_jockeys_batch,
    upsert_owner,
    upsert_owners_batch,
    upsert_trainer,
    upsert_trainers_batch,
)

__all__ = [
    # Masters
    "MASTER_BATCH_UPSERT_SIZE",
    "dedupe_rows_by_key",
    "ensure_stub_masters_for_race_entries",
    "upsert_breeder",
    "upsert_breeders_batch",
    "upsert_owner",
    "upsert_owners_batch",
    "upsert_jockey",
    "upsert_jockeys_batch",
    "upsert_trainer",
    "upsert_trainers_batch",
    "upsert_horse",
    "upsert_horses_batch",
    # Courses
    "upsert_course",
    "upsert_courses_batch",
    "upsert_course_records_batch",
    # Training
    "upsert_training_record",
]
