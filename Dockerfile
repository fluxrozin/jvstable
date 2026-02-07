# スクレイピング用Dockerイメージ
# 64bit Python環境でPlaywrightとNordVPNを使用
# 参考: https://support.nordvpn.com/hc/ja/articles/20465811527057-How-to-build-the-NordVPN-Docker-image

FROM ubuntu:24.04

# システムパッケージとNordVPN CLIのインストール
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        wget \
        curl \
        apt-transport-https \
        ca-certificates \
        gnupg \
        iptables \
        iproute2 \
        iputils-ping \
        kmod \
        dnsutils \
        python3 \
        python3-pip \
        python3-venv \
        python3-dev \
        build-essential && \
    wget -qO /etc/apt/trusted.gpg.d/nordvpn_public.asc https://repo.nordvpn.com/gpg/nordvpn_public.asc && \
    echo "deb https://repo.nordvpn.com/deb/nordvpn/debian stable main" > /etc/apt/sources.list.d/nordvpn.list && \
    apt-get update && \
    apt-get install -y --no-install-recommends nordvpn && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/* && \
    # iptablesをlegacyモードに切り替え（Docker ホストカーネルとの互換性確保）
    # Ubuntu 24.04のデフォルト(nf_tables)はDocker環境で動作しないことがある
    update-alternatives --set iptables /usr/sbin/iptables-legacy && \
    update-alternatives --set ip6tables /usr/sbin/ip6tables-legacy

# Playwrightの依存関係
RUN apt-get update && apt-get install -y --no-install-recommends \
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libdbus-1-3 \
    libxkbcommon0 \
    libxcomposite1 \
    libxdamage1 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libasound2t64 \
    && apt-get clean && \
    rm -rf /var/lib/apt/lists/*

# 作業ディレクトリの設定
WORKDIR /app

# Python仮想環境の作成
RUN python3 -m venv /app/venv
ENV PATH="/app/venv/bin:$PATH"

# プロジェクトコードのコピー
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/

# Python依存関係のインストール
RUN pip install --no-cache-dir uv && \
    uv pip install -e .

# Playwrightブラウザのインストール
RUN playwright install chromium && \
    playwright install-deps chromium

# ログディレクトリの作成
RUN mkdir -p /app/logs

# エントリーポイントスクリプトのコピー（CRLF→LF変換）
COPY entrypoint.sh /app/entrypoint.sh
RUN sed -i 's/\r$//' /app/entrypoint.sh && chmod +x /app/entrypoint.sh

ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["python3", "-m", "jvstable.cli.scrape"]
