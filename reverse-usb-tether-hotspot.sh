#!/usr/bin/env bash

#	Author	: Nishikant Kanunje
#	Date	: 26/11/2026
#	Purpose	: Creates reverse tunnel from PC to Android to share internet (Hotspot only)

set -euo pipefail

sing_box_exe=$(command -v sing-box.exe)
sing_box_dir="$(cygpath -m "$(dirname "$sing_box_exe")")"

tun_if="$(jq -r '.inbounds[0].interface_name' "$sing_box_dir/phone.json" | tr -d '\r')"

# Push config every run; push binary only if missing on device
adb push "$sing_box_dir/phone.json" //data/local/tmp/phone.json >/dev/null
if ! adb shell 'test -x /data/local/tmp/sing-box'; then
    adb push "$sing_box_dir/sing-box" //data/local/tmp/sing-box >/dev/null
    adb shell "su -c 'chmod +x /data/local/tmp/sing-box'"
fi

cleanup() {
    set +e
    [[ -n "${PC_PID:-}" ]] && kill "$PC_PID" 2>/dev/null
    adb reverse --remove tcp:1080 2>/dev/null
    adb shell "su -c '
ip rule del iif wlan2 lookup 100 pref 100
ip route flush table 100
iptables -t nat -D POSTROUTING -o $tun_if -j MASQUERADE
iptables -D FORWARD -i wlan2 -o $tun_if -j ACCEPT
iptables -D FORWARD -i $tun_if -o wlan2 -m state --state RELATED,ESTABLISHED -j ACCEPT
pkill -x sing-box
'" 2>/dev/null
}
trap cleanup EXIT

# 2. Forward phone port 1080 to PC port 1080 over USB
adb reverse tcp:1080 tcp:1080

# 3. Start SOCKS5 proxy on Windows PC
sing-box.exe run -c "$sing_box_dir/pc.json" &
PC_PID=$!

# 4. Start sing-box in background on phone to create TUN interface
adb shell "su -c 'nohup /data/local/tmp/sing-box run -c /data/local/tmp/phone.json >/dev/null 2>&1 &'"
sleep 2

# 5. Route hotspot interface (wlan2) -> TUN interface
adb shell "su -c '
sysctl -w net.ipv4.ip_forward=1 net.ipv4.conf.all.rp_filter=0 net.ipv4.conf.$tun_if.rp_filter=0
ip rule add iif wlan2 lookup 100 pref 100
ip route add default dev $tun_if table 100
iptables -t nat -A POSTROUTING -o $tun_if -j MASQUERADE
iptables -I FORWARD -i wlan2 -o $tun_if -j ACCEPT
iptables -I FORWARD -i $tun_if -o wlan2 -m state --state RELATED,ESTABLISHED -j ACCEPT
'"

echo "Hotspot routed through PC ($tun_if)! Press Enter to stop and clean up..."
read -r
