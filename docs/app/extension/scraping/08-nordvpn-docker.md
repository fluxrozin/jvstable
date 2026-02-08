# NordVPN Docker コンテナ統合ガイド

Docker コンテナ内で NordVPN CLI を使用して VPN 接続を確立する方法と、構築時の試行錯誤の記録をまとめる。

---

## 1. 前提条件

| 項目 | 内容 |
|------|------|
| Docker ホスト | Synology NAS（DSM 7.x）または Docker Desktop（WSL2）|
| ベースイメージ | `ubuntu:24.04` |
| NordVPN 認証 | アクセストークン方式（`NORDVPN_TOKEN`） |
| VPN プロトコル | OpenVPN（TCP） |
| 用途 | スクレイピング時の IP 変更によるレート制限回避 |

### 1.1 NordVPN アクセストークンの取得

1. [NordVPN ダッシュボード](https://my.nordaccount.com/) にログイン
2. 「サービス」→「NordVPN」→「アクセストークン」から新規トークンを発行
3. `.env` ファイルに `NORDVPN_TOKEN=取得したトークン` を設定

---

## 2. 最終的な構成（動作確認済み）

### 2.1 必要なコンポーネント

NordVPN を Docker コンテナ内で動作させるには、以下の3つが全て正しく設定されている必要がある。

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
│  │ ・NordVPN デーモン起動                             │  │
│  │ ・OpenVPN (TCP) テクノロジー設定                    │  │
│  │ ・ネットワーク診断                                 │  │
│  └────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────┘
```

### 2.2 docker-compose.yml（scraper サービス部分）

```yaml
scraper:
  build: .
  container_name: jvstable-scraper
  hostname: jvstable-scraper
  restart: "no"
  cap_add:
    - NET_ADMIN       # ネットワーク設定変更に必須
    - NET_RAW          # raw ソケット操作に必須
    - SYS_MODULE       # カーネルモジュールロードに必要
  sysctls:
    - net.ipv6.conf.all.disable_ipv6=0
  devices:
    - /dev/net/tun:/dev/net/tun   # VPN トンネルデバイス
  environment:
    NORDVPN_TOKEN: ${NORDVPN_TOKEN}
  volumes:
    - ./logs:/app/logs
```

**重要**: `cap_add` と `devices` の設定がないと、VPN トンネルの作成やルーティング設定ができず接続に失敗する。

### 2.3 Dockerfile.scraper（NordVPN 関連部分）

```dockerfile
FROM ubuntu:24.04

RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        wget curl apt-transport-https ca-certificates gnupg \
        iptables \       # VPN ルーティング設定に必須
        iproute2 \       # ip コマンド（診断用）
        iputils-ping \   # ping（診断用）
        kmod \           # modprobe（TUN モジュールロード用）
        dnsutils \       # nslookup（DNS 診断用）
        ... && \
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

### 2.4 entrypoint.sh

```bash
#!/bin/sh
set -e

# --- TUN デバイスの確認・作成 ---
if [ ! -c /dev/net/tun ]; then
  mkdir -p /dev/net
  mknod /dev/net/tun c 10 200
  chmod 600 /dev/net/tun
fi

# TUN カーネルモジュールのロード試行
modprobe tun 2>/dev/null || true

# --- NordVPN デーモンの起動 ---
mkdir -p /run/nordvpn
/etc/init.d/nordvpn start

# デーモンの起動を待機（最大60秒）
for i in $(seq 1 30); do
  nordvpn status > /dev/null 2>&1 && break
  sleep 2
done

# --- NordVPN 設定 ---
nordvpn set technology openvpn || true    # NordLynx は Docker 非対応
nordvpn set protocol tcp || true          # TCP の方が安定
nordvpn set firewall off || true          # Docker 内部通信を遮断しない
nordvpn set killswitch off || true        # DB 接続を遮断しない

exec "$@"
```

### 2.5 Python 側の VPN 管理（vpn.py）

```python
# NordVPN CLI をラップする Python クラス
class NordVPNManager:
    def login(self) -> bool:
        """nordvpn login --token $NORDVPN_TOKEN を実行."""
        ...

    def connect(self, country="Japan", max_retries=3) -> VPNStatus:
        """nordvpn connect Japan を実行（リトライ付き）."""
        ...

    def disconnect(self) -> bool:
        """nordvpn disconnect を実行."""
        ...
```

接続フロー:
1. `entrypoint.sh` がデーモン起動 + OpenVPN 設定
2. Python アプリが `NordVPNManager.login()` でトークン認証
3. Python アプリが `NordVPNManager.connect("Japan")` で VPN 接続
4. スクレイピング実行
5. Python アプリが `NordVPNManager.disconnect()` で切断

---

## 3. 試行錯誤の記録

NordVPN の Docker コンテナ内での接続確立には4回の試行を要した。以下にその経緯と原因・解決策を時系列で記録する。

### 3.1 試行1: 基本構成（失敗）

**日時**: 2026-02-07 01:21 UTC

**構成**:
- `ubuntu:24.04` + `nordvpn` パッケージのみ
- `entrypoint.sh` でデーモン起動のみ
- NordVPN のデフォルト設定（NordLynx / WireGuard）

**症状**:
```
NordVPNログイン成功
NordVPN接続中: Japan...
NordVPN接続失敗: Connecting to Japan #787 (jp787.nordvpn.com)
We couldn't connect you to the VPN. Please check your internet connection
and try again.
```

- ログインは成功するが、`nordvpn connect Japan` が即座に失敗
- リトライなし（1回で終了）

**分析**:
- NordVPN のデフォルトテクノロジーは **NordLynx（WireGuard ベース）**
- WireGuard はホストカーネルの WireGuard モジュールに依存するが、Docker コンテナからはアクセスできない
- また、iptables パッケージが未インストールでルーティング設定ができない

### 3.2 試行2: OpenVPN 切り替え + iptables 追加（失敗）

**日時**: 2026-02-07 02:11 UTC

**変更内容**:
1. `Dockerfile.scraper` に `iptables`, `iproute2`, `iputils-ping` を追加
2. `entrypoint.sh` に以下の NordVPN 設定を追加:
   ```bash
   nordvpn set technology openvpn
   nordvpn set protocol tcp
   nordvpn set firewall off
   nordvpn set killswitch off
   ```
3. `vpn.py` にリトライ機能を追加（3回、10秒間隔）

**症状**:
```
NordVPN設定:
Technology: OPENVPN
Protocol: TCP
Firewall: disabled
...
NordVPN接続中: Japan... (試行 1/3)
NordVPN接続失敗 (試行 1/3): Connecting to Japan #759 (jp759.nordvpn.com)
We couldn't connect you to the VPN.
```

- OpenVPN + TCP の設定は正しく反映された
- しかし接続は依然として約2秒で即座に失敗（タイムアウトではない）
- 3回のリトライがすべて失敗

**分析**:
- OpenVPN の設定自体は正しいが、まだ何かが足りない
- 接続が即座に失敗することから、ネットワーク疎通かカーネルモジュールの問題を疑う

### 3.3 試行3: TUN デバイス診断 + 診断情報追加（原因特定）

**日時**: 2026-02-07 03:08 UTC

**変更内容**:
1. `Dockerfile.scraper` に `kmod`（modprobe 用）、`dnsutils`（nslookup 用）を追加
2. `entrypoint.sh` に以下の診断ステップを追加:
   - `/dev/net/tun` の存在確認、なければ `mknod` で作成
   - `modprobe tun` の試行
   - `ip link show`（ネットワークインターフェース一覧）
   - `nslookup nordvpn.com`（DNS 解決テスト）
   - `ping -c 1 8.8.8.8`（インターネット疎通テスト）
   - `iptables -L -n`（iptables 動作テスト）

**診断結果**:
```
/dev/net/tun already exists              ← TUN デバイス: OK
nslookup nordvpn.com → 104.16.208.203   ← DNS: OK
ping 8.8.8.8 → 10.2ms                   ← インターネット疎通: OK

# Warning: iptables-legacy tables present, use iptables-legacy to see them
iptables v1.8.10 (nf_tables): Could not fetch rule set generation id:
  Invalid argument                       ← iptables: NG ★
```

**根本原因の特定**:

Ubuntu 24.04 のデフォルトの `iptables` は **nf_tables バックエンド**を使用するが、
Docker ホスト（Synology NAS / WSL2）のカーネルは **iptables-legacy** を使用している。
このバックエンドの不一致により、iptables コマンドがルールセットを取得できず、
NordVPN（OpenVPN）が VPN トンネルのルーティングルールを設定できなかった。

### 3.4 試行4: iptables-legacy への切り替え（成功）

**日時**: 2026-02-07 04:11 UTC

**変更内容**:
`Dockerfile.scraper` に以下を追加:
```dockerfile
update-alternatives --set iptables /usr/sbin/iptables-legacy && \
update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy
```

**結果**:
```
-- iptables modules --
Chain INPUT (policy ACCEPT)              ← iptables: OK ★
target     prot opt source    destination

NordVPN接続中: Japan... (試行 1/3)
NordVPN接続成功: Japan                   ← VPN 接続: OK ★
```

**1回目の試行で接続成功。** iptables-legacy への切り替えが決定的な修正であった。

### 3.5 補足: Playwright の networkidle タイムアウト（後続の問題）

VPN 接続成功後、スクレイピングサイトへのログインで別の問題が発覚した。

**症状**:
```
netkeibaログイン中にエラー: Timeout 30000ms exceeded.
  await self._page.wait_for_load_state("networkidle")
競馬ブックログイン中にエラー: Page.wait_for_selector: Timeout 30000ms exceeded.
```

**原因**: Playwright の `wait_until="networkidle"` は「ネットワークリクエストが500ms以上発生しない状態」を待つが、広告・トラッキングスクリプトの常時通信により到達不可能であった。

**修正**: 全箇所で `"networkidle"` を `"load"` に変更。`"load"` は HTML と依存リソースの読み込み完了を待つもので、サードパーティスクリプトの影響を受けない。

---

## 4. トラブルシューティング

### 4.1 診断チェックリスト

NordVPN 接続に失敗した場合、以下の順序で診断する。`entrypoint.sh` の起動ログに診断情報が出力される。

| # | チェック項目 | ログの確認箇所 | 期待値 |
|---|---|---|---|
| 1 | TUN デバイス | `=== TUN device setup ===` | `already exists` または `created` |
| 2 | NordVPN デーモン | `NordVPN daemon is ready` | attempt 数が表示される |
| 3 | DNS 解決 | `-- DNS resolution test --` | `nordvpn.com` のIPアドレスが表示される |
| 4 | インターネット疎通 | `Internet: OK` | `ping 8.8.8.8` が成功 |
| 5 | **iptables** | `-- iptables modules --` | `Chain INPUT (policy ACCEPT)` |
| 6 | NordVPN 設定 | `=== NordVPN settings ===` | `Technology: OPENVPN`, `Protocol: TCP` |

### 4.2 よくある問題と対処法

#### iptables エラー: `Could not fetch rule set generation id`

```
# Warning: iptables-legacy tables present, use iptables-legacy to see them
iptables v1.8.10 (nf_tables): Could not fetch rule set generation id: Invalid argument
```

**原因**: コンテナ内の iptables が nf_tables バックエンドを使用しているが、ホストカーネルは iptables-legacy を使用している。

**対処**: `Dockerfile.scraper` で iptables-legacy に切り替える。
```dockerfile
update-alternatives --set iptables /usr/sbin/iptables-legacy
update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy
```

#### NordLynx (WireGuard) 接続エラー

```
We couldn't connect you to the VPN.
```
（設定が `Technology: NORDLYNX` の場合）

**原因**: NordLynx は WireGuard カーネルモジュールに依存するが、Docker コンテナからはホストのカーネルモジュールにアクセスできない。

**対処**: `entrypoint.sh` で OpenVPN に切り替える。
```bash
nordvpn set technology openvpn
```

#### TUN デバイスが存在しない

```
/dev/net/tun: No such file or directory
```

**対処**: 
1. `docker-compose.yml` に `devices` を追加:
   ```yaml
   devices:
     - /dev/net/tun:/dev/net/tun
   ```
2. `entrypoint.sh` でフォールバック作成:
   ```bash
   mknod /dev/net/tun c 10 200
   ```

#### NET_ADMIN capability が不足

```
RTNETLINK answers: Operation not permitted
```

**対処**: `docker-compose.yml` に capability を追加:
```yaml
cap_add:
  - NET_ADMIN
  - NET_RAW
  - SYS_MODULE
```

#### Playwright `networkidle` タイムアウト

```
Timeout 30000ms exceeded.
  await self._page.wait_for_load_state("networkidle")
```

**原因**: 広告・トラッキングスクリプトのバックグラウンド通信により `networkidle` 状態に到達しない。VPN 環境特有ではなく、一般的なスクレイピングの問題である。

**対処**: `"networkidle"` を `"load"` に変更する。
```python
# 変更前
await page.goto(url, wait_until="networkidle")
await page.wait_for_load_state("networkidle")

# 変更後
await page.goto(url, wait_until="load")
await page.wait_for_load_state("load")
```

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

| テクノロジー | Docker 対応 | パフォーマンス | 安定性 |
|---|---|---|---|
| NordLynx (WireGuard) | **非対応**（カーネルモジュール必須） | 高速 | 高い |
| OpenVPN (UDP) | 対応 | 中程度 | ファイアウォールでブロックされる場合あり |
| **OpenVPN (TCP)** | **対応** | やや低速 | **最も安定**（HTTP と同じポートを使用） |

Docker コンテナ環境では NordLynx が使用不可であり、OpenVPN (TCP) が最も安定した選択肢である。

### 5.2 なぜ firewall と killswitch を off にしたか

NordVPN の firewall / killswitch 機能は、VPN 接続が切れた場合にすべてのネットワーク通信をブロックする安全機能である。しかし Docker コンテナ環境では以下の問題を引き起こす:

- **firewall on**: Docker 内部ネットワーク（`db` サービスへの通信）がブロックされる
- **killswitch on**: VPN 切断時に PostgreSQL への接続も遮断される

スクレイピングの用途では IP 変更が目的であり、通信の秘匿性が目的ではないため、これらを off にしている。

### 5.3 なぜ ubuntu:24.04 を選択したか

| ベースイメージ | NordVPN CLI 対応 | Playwright 対応 | イメージサイズ |
|---|---|---|---|
| `python:3.12-slim` | △（手動インストール必要） | ○ | 小 |
| **`ubuntu:24.04`** | **○（公式 deb パッケージ）** | **○** | 中 |
| `debian:bookworm` | △ | ○ | 中 |

NordVPN CLI は Ubuntu/Debian 向けの公式 deb パッケージを提供しており、`ubuntu:24.04` が最も素直にインストールできる。

---

## 6. 教訓のまとめ

今回の試行錯誤から得られた教訓:

1. **iptables のバックエンド不一致は Docker 環境で頻発する問題である。** Ubuntu 24.04 以降は nf_tables がデフォルトだが、多くの Docker ホスト（NAS、WSL2、古いカーネル）は iptables-legacy を使用している。VPN・ファイアウォール系のツールを Docker で使う場合は必ず確認すること。

2. **NordLynx (WireGuard) は Docker コンテナ内で動作しない。** WireGuard はカーネルモジュールに依存するため、コンテナから利用できない。OpenVPN を使用すること。

3. **診断情報を起動時に出力する設計が有効である。** `entrypoint.sh` で TUN デバイス・DNS・iptables 等の状態を出力することで、リモート環境（NAS 等）でのデバッグが大幅に容易になった。

4. **Playwright の `networkidle` は広告のあるサイトで使用しない。** VPN 接続の問題と混同しやすいが、サードパーティスクリプトの通信により到達不可能になる。`"load"` を使用すること。

---

## 7. 関連ドキュメント

- アーキテクチャ設計: [07-architecture.md](07-architecture.md)
- レート制限・エラー処理: [03-rate-errors.md](03-rate-errors.md)
- 運用手順: [05-operations.md](05-operations.md)
- 起動自動化: [../../operations/07-startup-automation.md](../../operations/07-startup-automation.md)
- NordVPN 公式 Docker ガイド: https://support.nordvpn.com/hc/ja/articles/20465811527057
