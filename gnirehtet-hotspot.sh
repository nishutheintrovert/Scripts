#!/usr/bin/env bash

#	Author	: Nishikant Kanunje
#	Date	: 26/11/2026
#	Purpose	: Enables internet sharing from gnirehtet's tunnel to hotspot dhcp

set -euo pipefail

tun_if="$(adb shell 'ip -o -4 addr show' | awk '/10\.0\.0\.2\// {print $2; exit}' | tr -d '\r')"

if [[ -z "$tun_if" ]]; then
    echo "Error: Gnirehtet TUN interface (10.0.0.2) not found. Start gnirehtet first." >&2
    exit 1
fi

cleanup() {
    set +e
    adb shell "su -c '
ip rule del iif wlan2 lookup 100 pref 100
ip route flush table 100
iptables -t nat -D POSTROUTING -o $tun_if -j MASQUERADE
iptables -D FORWARD -i wlan2 -o $tun_if -j ACCEPT
iptables -D FORWARD -i $tun_if -o wlan2 -m state --state RELATED,ESTABLISHED -j ACCEPT
'" 2>/dev/null
}
trap cleanup EXIT
trap 'exit 0' INT TERM

adb shell "su -c '
sysctl -w net.ipv4.ip_forward=1 net.ipv4.conf.all.rp_filter=0 net.ipv4.conf.$tun_if.rp_filter=0
ip rule add iif wlan2 lookup 100 pref 100
ip route add default dev $tun_if table 100
iptables -t nat -A POSTROUTING -o $tun_if -j MASQUERADE
iptables -I FORWARD -i wlan2 -o $tun_if -j ACCEPT
iptables -I FORWARD -i $tun_if -o wlan2 -m state --state RELATED,ESTABLISHED -j ACCEPT
'"

echo "Hotspot routed through Gnirehtet ($tun_if). Press Enter or Ctrl+C to stop..."
read -r
