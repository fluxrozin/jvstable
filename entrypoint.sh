#!/bin/sh
set -e

# --- TUNデバイスの確認・作成 ---
echo "=== TUN device setup ==="
if [ ! -c /dev/net/tun ]; then
  echo "Creating /dev/net/tun..."
  mkdir -p /dev/net
  mknod /dev/net/tun c 10 200
  chmod 600 /dev/net/tun
  echo "/dev/net/tun created"
else
  echo "/dev/net/tun already exists"
fi

# TUNカーネルモジュールのロード試行（失敗しても続行）
modprobe tun 2>/dev/null && echo "tun module loaded" || echo "tun module: already loaded or modprobe unavailable (OK)"

# --- NordVPNデーモンの起動 ---
echo "=== Starting NordVPN daemon ==="
mkdir -p /run/nordvpn
/etc/init.d/nordvpn start

# デーモンの起動を待機
echo "Waiting for NordVPN daemon to initialize..."
for i in $(seq 1 30); do
  if nordvpn status > /dev/null 2>&1; then
    echo "NordVPN daemon is ready (attempt $i)"
    break
  fi
  echo "Waiting... ($i/30)"
  sleep 2
done

# --- ネットワーク診断 ---
echo "=== Network diagnostics ==="
echo "-- ip link (tun devices) --"
ip link show 2>/dev/null || echo "ip command not available"
echo "-- DNS resolution test --"
nslookup nordvpn.com 2>/dev/null || echo "nslookup not available, trying ping..."
ping -c 1 -W 3 8.8.8.8 2>/dev/null && echo "Internet: OK (ping 8.8.8.8)" || echo "Internet: UNREACHABLE (ping 8.8.8.8 failed)"
echo "-- iptables modules --"
iptables -L -n 2>&1 | head -3 || echo "iptables not working"

# --- NordVPN設定 ---
# Docker環境ではNordLynx (WireGuard) がカーネルモジュール不足で動作しないため
# OpenVPN (TCP) を使用する
echo "=== Configuring NordVPN ==="
nordvpn set technology openvpn || true
nordvpn set protocol tcp || true
nordvpn set firewall off || true
nordvpn set killswitch off || true
nordvpn set analytics off || true

echo "=== NordVPN settings ==="
nordvpn settings || true

echo "=== Starting application ==="
exec "$@"
