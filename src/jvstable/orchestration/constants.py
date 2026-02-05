"""オーケストレーション層の定数定義.

DataLoader で使用するバッチサイズ、コミット間隔などの定数を集約する。
"""

from __future__ import annotations

# マスタフェーズ: この件数ごとにトランザクションをコミットする
MASTER_BATCH_COMMIT_SIZE = 1000

# マスタフェーズ: バッチ UPSERT の1回あたり件数
MASTER_BATCH_UPSERT_SIZE = 200

# レースフェーズ: この件数ごとにトランザクションをコミットする
RACES_BATCH_COMMIT_SIZE = 20

# オッズフェーズ: このバッチ回数ごとにコミットする
ODDS_COMMIT_EVERY_BATCHES = 25

# オッズフェーズ: この行数以上で並列分割
ODDS_PARALLEL_THRESHOLD = 2000

# オッズフェーズ: 並列ワーカー数の上限
ODDS_PARALLEL_MAX_WORKERS = 8

# JVGets のバッファサイズ
JV_GETS_BUFFER_SIZE = 60000

# オッズフェーズ: 一括投入のバッチサイズ
ODDS_BATCH_SIZE = 5000

# マイニングフェーズ: バッチ UPSERT の1回あたり件数
MINING_BATCH_UPSERT_SIZE = 200

# 血統フェーズ（HN）: この件数ごとにトランザクションをコミットする
BREEDING_BATCH_COMMIT_SIZE = 1000

# 血統フェーズ（HN）: バッチ UPSERT の1回あたり件数
BREEDING_BATCH_UPSERT_SIZE = 200
