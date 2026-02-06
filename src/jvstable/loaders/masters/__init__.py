"""マスタ UPSERT パッケージ.

生産者・馬主・騎手・調教師・競走馬のバッチ UPSERT とスタブ挿入を提供する。
"""

from jvstable.loaders.masters._common import (
    MASTER_BATCH_UPSERT_SIZE,
    dedupe_rows_by_key,
)
from jvstable.loaders.masters.breeders import (
    upsert_breeder,
    upsert_breeders_batch,
)
from jvstable.loaders.masters.horses import (
    upsert_horse,
    upsert_horses_batch,
)
from jvstable.loaders.masters.jockeys import (
    upsert_jockey,
    upsert_jockeys_batch,
)
from jvstable.loaders.masters.owners import (
    upsert_owner,
    upsert_owners_batch,
)
from jvstable.loaders.masters.stubs import (
    ensure_stub_masters_for_race_entries,
    ensure_stub_masters_for_race_entries_batch,
)
from jvstable.loaders.masters.trainers import (
    upsert_trainer,
    upsert_trainers_batch,
)

__all__ = [
    # Constants
    "MASTER_BATCH_UPSERT_SIZE",
    # Utilities
    "dedupe_rows_by_key",
    # Breeders
    "upsert_breeder",
    "upsert_breeders_batch",
    # Owners
    "upsert_owner",
    "upsert_owners_batch",
    # Jockeys
    "upsert_jockey",
    "upsert_jockeys_batch",
    # Trainers
    "upsert_trainer",
    "upsert_trainers_batch",
    # Horses
    "upsert_horse",
    "upsert_horses_batch",
    # Stubs
    "ensure_stub_masters_for_race_entries",
    "ensure_stub_masters_for_race_entries_batch",
]
