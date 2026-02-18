"""オーケストレーション層の定数定義.

DataLoader で使用するバッチサイズ、コミット間隔などの定数を集約する。
"""

from __future__ import annotations

# マスタフェーズ: この件数ごとにトランザクションをコミットする
MASTER_BATCH_COMMIT_SIZE = 3000

# マスタフェーズ: バッチ UPSERT の1回あたり件数（insertmanyvalues 最適化）
MASTER_BATCH_UPSERT_SIZE = 1000

# レースフェーズ: この件数ごとにトランザクションをコミットする
RACES_BATCH_COMMIT_SIZE = 20

# オッズフェーズ: このバッチ回数ごとにコミットする（WAL負荷を分散するため小さめに）
ODDS_COMMIT_EVERY_BATCHES = 10

# JVRead のバッファサイズ
# H6（3連単票数）が最大 102,890 バイトのため、余裕を持って 110,000 に設定
JV_READ_BUFFER_SIZE = 110000

# オッズフェーズ: 一括投入のバッチサイズ（insertmanyvalues で効率化）
ODDS_BATCH_SIZE = 10000

# マイニングフェーズ: この件数ごとにトランザクションをコミットする
MINING_BATCH_COMMIT_SIZE = 5000

# マイニングフェーズ: バッチ UPSERT の1回あたり件数
MINING_BATCH_UPSERT_SIZE = 2000

# 血統フェーズ（HN）: この件数ごとにトランザクションをコミットする
BREEDING_BATCH_COMMIT_SIZE = 5000

# 血統フェーズ（HN）: バッチ UPSERT の1回あたり件数
BREEDING_BATCH_UPSERT_SIZE = 1000

# 出走別着度数フェーズ（CK）: この件数ごとにトランザクションをコミットする
# COPY 戦略ではバッチあたりの処理量が大きいため、コミット間隔も広げる
STATS_BATCH_COMMIT_SIZE = 5000

# 出走別着度数フェーズ（CK）: バッチ UPSERT の1回あたり件数
# COPY FROM STDIN 戦略では大きいバッチほど効率が良いため 5000 に設定
STATS_BATCH_UPSERT_SIZE = 5000
