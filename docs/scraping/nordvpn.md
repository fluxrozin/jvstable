# NordVPN Docker コンテナ統合ガイド

Docker コンテナ内で NordVPN CLI を使用して VPN 接続を確立する方法と、構築時のトラブルシューティングをまとめる。

---

## 1. 前提条件

| 項目           | 内容                                                 |
| -------------- | ---------------------------------------------------- |
| Docker ホスト  | Synology NAS（DSM 7.x）または Docker Desktop（WSL2） |
| ベースイメージ | `ubuntu:24.04`                                       |
| NordVPN 認証   | アクセストークン方式（`NORDVPN_TOKEN`）              |
| VPN プロトコル | OpenVPN（TCP）                                       |
| 用途           | スクレイピング時の IP 変更によるレート制限回避       |

### 1.1 NordVPN アクセストークンの取得

1. [NordVPN ダッシュボード](https://my.nordaccount.com/) にログイン
2. 「サービス」→「NordVPN」→「アクセストークン」から新規トークンを発行
3. `.env` ファイルに `NORDVPN_TOKEN=取得したトークン` を設定

---

## 2. 構成の全体像

NordVPN を Docker コンテナ内で動作させるには、以下の 3 つが全て正しく設定されている必要がある。

```text
┌──────────────────────────────────────────────────────────┐
│  docker-compose.yml                                       │
│  ┌────────────────────────────────────────────────────┐  │
│  │ cap_add: NET_ADMIN, NET_RAW, SYS_MODULE           │  │
│  │ devices: /dev/net/tun                              │  │
│  │ NORDVPN_TOKEN 環境変数                             │  │
│  └────────────────────────────────────────────────────┘  │
│                         ▼                                 │
│  ┌────────────────────────────────────────────────────┐  │
│  │ Dockerfile.scraper                                  │  │
│  │ ・iptables, iproute2, kmod 等のパッケージ         │  │
│  │ ・iptables-legacy への切り替え ← 最重要           │  │
│  │ ・NordVPN CLI のインストール                       │  │
│  └────────────────────────────────────────────────────┘  │
│                         ▼                                 │
│  ┌────────────────────────────────────────────────────┐  │
│  │ entrypoint.sh                                      │  │
│  │ ・TUN デバイスの確認/作成                          │  │
│  │ ・NordVPN デーモン起動・待機                       │  │
│  │ ・ネットワーク診断                                 │  │
│  │ ・OpenVPN (TCP) テクノロジー設定                    │  │
│  │ ・アプリケーション起動（exec "$@"）                │  │
│  └────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────┘
```

### 2.1 docker-compose.yml（scraper サービス部分）

```yaml
scraper:
  build:
    context: .
    dockerfile: Dockerfile.scraper
  container_name: jvstable-scraper
  hostname: jvstable-scraper
  restart: "no"
  cap_add:
    - NET_ADMIN # ネットワーク設定変更に必須
    - NET_RAW # raw ソケット操作に必須
    - SYS_MODULE # カーネルモジュールロードに必要
  sysctls:
    - net.ipv6.conf.all.disable_ipv6=0
  devices:
    - /dev/net/tun:/dev/net/tun # VPN トンネルデバイス
  env_file: .env
  environment:
    DB_HOST: db
    DB_PORT: 5432
    BROWSER_STORAGE_STATE_DIR: /app/sessions
  volumes:
    - ./logs:/app/logs
    - ./sessions:/app/sessions
    - ./scrapes:/app/data/scrape
  depends_on:
    - db
```

### 2.2 Dockerfile.scraper（NordVPN 関連部分）

```dockerfile
FROM ubuntu:24.04

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        wget curl apt-transport-https ca-certificates gnupg \
        iptables iproute2 iputils-ping kmod dnsutils \
        python3 python3-pip python3-venv python3-dev build-essential && \
    # NordVPN CLI のインストール
    wget -qO /etc/apt/trusted.gpg.d/nordvpn_public.asc \
        https://repo.nordvpn.com/gpg/nordvpn_public.asc && \
    echo "deb https://repo.nordvpn.com/deb/nordvpn/debian stable main" \
        > /etc/apt/sources.list.d/nordvpn.list && \
    apt-get update && \
    apt-get install -y --no-install-recommends nordvpn && \
    apt-get clean && rm -rf /var/lib/apt/lists/* && \
    # ★ 最重要: iptables を legacy モードに切り替え
    update-alternatives --set iptables /usr/sbin/iptables-legacy && \
    update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy
```

### 2.3 entrypoint.sh の処理フロー

`entrypoint.sh` はコンテナ起動時に以下の順序で初期化を行う。

| ステップ | 処理                     | 補足                                                                                    |
| -------- | ------------------------ | --------------------------------------------------------------------------------------- |
| 1        | TUN デバイスの確認・作成 | `/dev/net/tun` が存在しなければ `mknod` で作成                                          |
| 2        | `modprobe tun`           | TUN カーネルモジュールのロード試行（失敗しても続行）                                    |
| 3        | NordVPN デーモン起動     | `/etc/init.d/nordvpn start`                                                             |
| 4        | デーモン起動待機         | 最大 60 秒（2 秒間隔 × 30 回）                                                          |
| 5        | ネットワーク診断         | `ip link`, `nslookup`, `ping 8.8.8.8`, `iptables -L`                                    |
| 6        | NordVPN 設定             | `technology openvpn`, `protocol tcp`, `firewall off`, `killswitch off`, `analytics off` |
| 7        | アプリケーション起動     | `exec "$@"` で CMD を実行                                                               |

### 2.4 Python 側の VPN 管理（vpn.py）

`entrypoint.sh` でデーモン起動と基本設定を完了した後、Python アプリが `NordVPNManager` クラスで接続を管理する。

```text
接続フロー:
1. entrypoint.sh がデーモン起動 + OpenVPN 設定
2. NordVPNManager.login() でトークン認証
3. NordVPNManager.connect("Japan") で VPN 接続（最大 3 回リトライ、10 秒間隔）
4. スクレイピング実行
5. 定期ローテーション: disconnect() → connect()（新サーバーに接続 = IP 変更）
6. NordVPNManager.disconnect() で切断
```

---

## 3. 試行錯誤の記録

NordVPN の Docker コンテナ内での接続確立には 4 回の試行を要した。以下にその経緯と原因・解決策を記録する。

### 3.1 試行 1: 基本構成（失敗）

**構成**: `ubuntu:24.04` + `nordvpn` パッケージのみ、NordVPN のデフォルト設定（NordLynx / WireGuard）

**症状**: `We couldn't connect you to the VPN. Please check your internet connection and try again.`

**分析**: NordLynx は WireGuard カーネルモジュールに依存するが、Docker コンテナからはアクセスできない。また iptables パッケージが未インストール。

### 3.2 試行 2: OpenVPN 切り替え + iptables 追加（失敗）

**変更**: `iptables`, `iproute2` をインストール。`entrypoint.sh` に OpenVPN 設定を追加。

**症状**: 接続が即座に失敗する（設定自体は正しいが、まだ何かが足りない）。

### 3.3 試行 3: 診断情報追加（原因特定）

**変更**: `kmod`, `dnsutils` を追加。TUN デバイス・DNS・iptables の診断ステップを追加。

**診断結果**:

```text
/dev/net/tun already exists              ← TUN デバイス: OK
nslookup nordvpn.com → 104.16.208.203   ← DNS: OK
ping 8.8.8.8 → 10.2ms                   ← インターネット疎通: OK
iptables: Could not fetch rule set       ← iptables: NG ★
```

**根本原因**: Ubuntu 24.04 のデフォルト `iptables` は **nf_tables バックエンド** を使用するが、Docker ホスト（Synology NAS / WSL2）のカーネルは **iptables-legacy** を使用している。このバックエンドの不一致により、NordVPN が VPN トンネルのルーティングルールを設定できなかった。

### 3.4 試行 4: iptables-legacy への切り替え（成功）

**変更**:

```dockerfile
update-alternatives --set iptables /usr/sbin/iptables-legacy
update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy
```

**結果**: 1 回目の試行で VPN 接続に成功。iptables-legacy への切り替えが決定的な修正であった。

### 3.5 補足: Playwright の networkidle タイムアウト

VPN 接続成功後、Playwright の `wait_until="networkidle"` が広告・トラッキングスクリプトの常時通信により到達不可能になる問題が発生した。全箇所で `"networkidle"` を `"load"` に変更して解決した。

---

## 4. トラブルシューティング

### 4.1 診断チェックリスト

NordVPN 接続に失敗した場合、`entrypoint.sh` の起動ログで以下の順序で診断する。

| #   | チェック項目       | ログの確認箇所              | 期待値                                 |
| --- | ------------------ | --------------------------- | -------------------------------------- |
| 1   | TUN デバイス       | `=== TUN device setup ===`  | `already exists` または `created`      |
| 2   | NordVPN デーモン   | `NordVPN daemon is ready`   | attempt 数が表示される                 |
| 3   | DNS 解決           | `-- DNS resolution test --` | IP アドレスが表示される                |
| 4   | インターネット疎通 | `Internet: OK`              | `ping 8.8.8.8` が成功                  |
| 5   | **iptables**       | `-- iptables modules --`    | `Chain INPUT (policy ACCEPT)`          |
| 6   | NordVPN 設定       | `=== NordVPN settings ===`  | `Technology: OPENVPN`, `Protocol: TCP` |

### 4.2 よくある問題と対処法

#### iptables エラー: `Could not fetch rule set generation id`

**原因**: コンテナ内の iptables が nf_tables バックエンドを使用しているが、ホストカーネルは iptables-legacy を使用している。

**対処**: `Dockerfile.scraper` で iptables-legacy に切り替える。

```dockerfile
update-alternatives --set iptables /usr/sbin/iptables-legacy
update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy
```

#### NordLynx (WireGuard) 接続エラー

**原因**: NordLynx は WireGuard カーネルモジュールに依存するが、Docker コンテナからはアクセスできない。

**対処**: `entrypoint.sh` で OpenVPN に切り替える（設定済み）。

```bash
nordvpn set technology openvpn
```

#### TUN デバイスが存在しない

**対処**: `docker-compose.yml` に `devices` を追加し、`entrypoint.sh` でフォールバック作成する。

```yaml
devices:
  - /dev/net/tun:/dev/net/tun
```

#### NET_ADMIN capability が不足

**対処**: `docker-compose.yml` に capability を追加する。

```yaml
cap_add:
  - NET_ADMIN
  - NET_RAW
  - SYS_MODULE
```

#### Playwright `networkidle` タイムアウト

**原因**: 広告・トラッキングスクリプトのバックグラウンド通信により `networkidle` 状態に到達しない。

**対処**: `"networkidle"` を `"load"` に変更する。

### 4.3 手動デバッグ手順

コンテナにシェルで入って手動で診断する場合:

```bash
# コンテナにシェルで入る
docker-compose run --rm scraper bash

# NordVPN の状態確認
nordvpn status
nordvpn settings

# iptables の確認
iptables -L -n

# ネットワーク疎通確認
ping -c 3 8.8.8.8
nslookup nordvpn.com

# 手動で VPN 接続テスト
nordvpn login --token $NORDVPN_TOKEN
nordvpn set technology openvpn
nordvpn set protocol tcp
nordvpn connect Japan
nordvpn status

# 接続後の IP 確認
curl -s https://api.ipify.org
```

---

## 5. 設計判断の根拠

### 5.1 なぜ OpenVPN (TCP) を選択したか

| テクノロジー         | Docker 対応                          | パフォーマンス | 安定性                                   |
| -------------------- | ------------------------------------ | -------------- | ---------------------------------------- |
| NordLynx (WireGuard) | **非対応**（カーネルモジュール必須） | 高速           | 高い                                     |
| OpenVPN (UDP)        | 対応                                 | 中程度         | ファイアウォールでブロックされる場合あり |
| **OpenVPN (TCP)**    | **対応**                             | やや低速       | **最も安定**                             |

Docker コンテナ環境では NordLynx が使用不可であり、OpenVPN (TCP) が最も安定した選択肢である。

### 5.2 なぜ firewall と killswitch を off にしたか

NordVPN の firewall / killswitch 機能は、VPN 接続が切れた場合にすべてのネットワーク通信をブロックする安全機能である。しかし Docker コンテナ環境では以下の問題を引き起こす:

- **firewall on**: Docker 内部ネットワーク（`db` サービスへの通信）がブロックされる
- **killswitch on**: VPN 切断時に PostgreSQL への接続も遮断される

スクレイピングの用途では IP 変更が目的であり、通信の秘匿性が目的ではないため、これらを off にしている。

### 5.3 なぜ ubuntu:24.04 を選択したか

| ベースイメージ     | NordVPN CLI 対応             | Playwright 対応 | イメージサイズ |
| ------------------ | ---------------------------- | --------------- | -------------- |
| `python:3.12-slim` | △（手動インストール必要）    | ○               | 小             |
| **`ubuntu:24.04`** | **○（公式 deb パッケージ）** | **○**           | 中             |
| `debian:bookworm`  | △                            | ○               | 中             |

NordVPN CLI は Ubuntu/Debian 向けの公式 deb パッケージを提供しており、`ubuntu:24.04` が最も素直にインストールできる。

---

## 6. 教訓のまとめ

1. **iptables のバックエンド不一致は Docker 環境で頻発する問題である。** Ubuntu 24.04 以降は nf_tables がデフォルトだが、多くの Docker ホスト（NAS、WSL2、古いカーネル）は iptables-legacy を使用している。VPN・ファイアウォール系のツールを Docker で使う場合は必ず確認すること。

2. **NordLynx (WireGuard) は Docker コンテナ内で動作しない。** WireGuard はカーネルモジュールに依存するため、コンテナから利用できない。OpenVPN を使用すること。

3. **診断情報を起動時に出力する設計が有効である。** `entrypoint.sh` で TUN デバイス・DNS・iptables 等の状態を出力することで、リモート環境（NAS 等）でのデバッグが大幅に容易になった。

4. **Playwright の `networkidle` は広告のあるサイトで使用しない。** サードパーティスクリプトの通信により到達不可能になる。`"load"` を使用すること。

---

## 7. 関連ドキュメント

- アーキテクチャ: [architecture.md](architecture.md)
- 運用: [operations.md](operations.md)
- Docker 構成: [../operations/docker.md](../operations/docker.md)
- 自動化: [../operations/automation.md](../operations/automation.md)
- NordVPN 公式 Docker ガイド: <https://support.nordvpn.com/hc/ja/articles/20465811527057>
