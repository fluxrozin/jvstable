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
# 並列ワーカーは同一テーブルへの INSERT ON CONFLICT でトランザクションロック競合（デッドロック）を
# 引き起こすため、1 に設定する。COPY 戦略と併用すれば単一接続でも十分高速である。
ODDS_PARALLEL_MAX_WORKERS = 1

# JVRead のバッファサイズ
# H6（3連単票数）が最大 102,890 バイトのため、余裕を持って 110,000 に設定
JV_READ_BUFFER_SIZE = 110000


# オッズフェーズ: 一括投入のバッチサイズ（insertmanyvalues で効率化）
ODDS_BATCH_SIZE = 10000

# オッズフェーズ: COPY戦略を使用するかどうか（True: COPY, False: insertmanyvalues）
# COPY FROM STDIN → ステージングテーブル → INSERT ON CONFLICT の方式。
# psycopg2 の copy_expert を使用し、insertmanyvalues より 3〜10 倍高速。
ODDS_USE_COPY_STRATEGY = True

# マイニングフェーズ: バッチ UPSERT の1回あたり件数
MINING_BATCH_UPSERT_SIZE = 200

# 血統フェーズ（HN）: この件数ごとにトランザクションをコミットする
BREEDING_BATCH_COMMIT_SIZE = 1000

# 血統フェーズ（HN）: バッチ UPSERT の1回あたり件数
BREEDING_BATCH_UPSERT_SIZE = 200

# 出走別着度数フェーズ（CK）: この件数ごとにトランザクションをコミットする
# COPY 戦略ではバッチあたりの処理量が大きいため、コミット間隔も広げる
STATS_BATCH_COMMIT_SIZE = 5000

# 出走別着度数フェーズ（CK）: バッチ UPSERT の1回あたり件数
# COPY FROM STDIN 戦略では大きいバッチほど効率が良いため 2000 に設定
STATS_BATCH_UPSERT_SIZE = 2000
