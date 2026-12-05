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
for match in "--sport 2097" "--dport 2097" "--sport 2111" "--sport 2112"; do
    iptables -t mangle -C FORWARD -p udp $match -j DSCP --set-dscp-class EF 2>/dev/null \
        || iptables -t mangle -A FORWARD -p udp $match -j DSCP --set-dscp-class EF
    iptables -t mangle -C OUTPUT -p udp $match -j DSCP --set-dscp-class EF 2>/dev/null \
        || iptables -t mangle -A OUTPUT -p udp $match -j DSCP --set-dscp-class EF
done
if ip link show ens3 >/dev/null 2>&1; then
    tc qdisc replace dev ens3 root handle 1: prio bands 2 \
        priomap 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1
    tc qdisc replace dev ens3 parent 1:1 handle 10: fq_codel target 2ms interval 50ms
    tc qdisc replace dev ens3 parent 1:2 handle 20: fq_codel
    tc filter replace dev ens3 parent 1: protocol ip prio 1 u32 \
        match ip tos 0xb8 0xff flowid 1:1
fi
exit 0
