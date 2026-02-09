"""オーケストレーション層の定数定義.

DataLoader で使用するバッチサイズ、コミット間隔などの定数を集約する。
"""

from __future__ import annotations

# マスタフェーズ: この件数ごとにトランザクションをコミットする
MASTER_BATCH_COMMIT_SIZE = 1000

# マスタフェーズ: バッチ UPSERT の1回あたり件数（insertmanyvalues 最適化）
MASTER_BATCH_UPSERT_SIZE = 500

# レースフェーズ: この件数ごとにトランザクションをコミットする
RACES_BATCH_COMMIT_SIZE = 20

# オッズフェーズ: このバッチ回数ごとにコミットする（WAL負荷を分散するため小さめに）
ODDS_COMMIT_EVERY_BATCHES = 10

# オッズフェーズ: この行数以上で並列分割
ODDS_PARALLEL_THRESHOLD = 5000

# オッズフェーズ: 並列ワーカー数の上限
ODDS_PARALLEL_MAX_WORKERS = 4

# JVGets のバッファサイズ
# H6（3連単票数）が最大 102,890 バイトのため、余裕を持って 110,000 に設定
JV_GETS_BUFFER_SIZE = 110000

# COM GC 間隔: この件数ごとに gc.collect() を実行し COM VARIANT バッファの残留を回収する
COM_GC_INTERVAL = 200

# オッズフェーズ: 一括投入のバッチサイズ（insertmanyvalues で効率化）
ODDS_BATCH_SIZE = 10000

# オッズフェーズ: COPY戦略を使用するかどうか（True: COPY, False: insertmanyvalues）
ODDS_USE_COPY_STRATEGY = False

# マイニングフェーズ: バッチ UPSERT の1回あたり件数
MINING_BATCH_UPSERT_SIZE = 200

# 血統フェーズ（HN）: この件数ごとにトランザクションをコミットする
BREEDING_BATCH_COMMIT_SIZE = 1000

# 血統フェーズ（HN）: バッチ UPSERT の1回あたり件数
BREEDING_BATCH_UPSERT_SIZE = 200
