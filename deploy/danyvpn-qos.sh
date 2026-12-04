#!/bin/bash
set -e
iface=$(ip -o link show | awk -F': ' '/gre-/ {print $2; exit}')
if [ -z "$iface" ]; then
    exit 0
fi
iface=${iface%%@*}
for dir in "-o" "-i"; do
    iptables -t mangle -C FORWARD $dir "$iface" -p tcp --tcp-flags SYN,RST SYN \
        -j TCPMSS --set-mss 1360 2>/dev/null \
        || iptables -t mangle -A FORWARD $dir "$iface" -p tcp --tcp-flags SYN,RST SYN \
        -j TCPMSS --set-mss 1360
done
iptables -t mangle -C OUTPUT -o "$iface" -p tcp --tcp-flags SYN,RST SYN \
    -j TCPMSS --set-mss 1360 2>/dev/null \
    || iptables -t mangle -A OUTPUT -o "$iface" -p tcp --tcp-flags SYN,RST SYN \
    -j TCPMSS --set-mss 1360
iptables -t mangle -C OUTPUT -p gre -j DSCP --set-dscp-class EF 2>/dev/null \
    || iptables -t mangle -A OUTPUT -p gre -j DSCP --set-dscp-class EF
for match in "--sport 2097" "--dport 2097"; do
    iptables -t mangle -C FORWARD -p udp $match -j DSCP --set-dscp-class EF 2>/dev/null \
        || iptables -t mangle -A FORWARD -p udp $match -j DSCP --set-dscp-class EF
done
exit 0
