#!/bin/bash
set -e
iface=$(ip -o link show | awk -F': ' '/gre-/ {print $2; exit}')
if [ -z "$iface" ]; then
    exit 0
fi
iface=${iface%%@*}
ip tunnel change "$iface" tos inherit 2>/dev/null || true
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
for port in 2097 2111 2112; do
    for chain in FORWARD OUTPUT; do
        for flag in --sport --dport; do
            iptables -t mangle -C "$chain" -p udp "$flag" "$port" \
                -j DSCP --set-dscp-class EF 2>/dev/null \
                || iptables -t mangle -A "$chain" -p udp "$flag" "$port" \
                -j DSCP --set-dscp-class EF
        done
    done
done
# Caddy-only Docker ports; direct public access is not needed. Host ports 8000/8088/8089
# are not Docker, so they need INPUT rules with the same source allowlist.
if iptables -S DOCKER-USER >/dev/null 2>&1; then
    for port in 8085 8095; do
        iptables -C DOCKER-USER -p tcp -m conntrack --ctorigdstport "$port" \
            -j DROP 2>/dev/null \
            || iptables -I DOCKER-USER 1 -p tcp -m conntrack --ctorigdstport "$port" -j DROP
    done
    for src in 172.16.0.0/12 10.10.10.1 185.105.117.230; do
        iptables -C DOCKER-USER -s "$src" -j ACCEPT 2>/dev/null \
            || iptables -I DOCKER-USER 1 -s "$src" -j ACCEPT
    done
    for port in 8000 8088 8089; do
        iptables -C INPUT -p tcp --dport "$port" -j DROP 2>/dev/null \
            || iptables -I INPUT 1 -p tcp --dport "$port" -j DROP
        for src in 127.0.0.1 10.10.10.1 185.105.117.230; do
            iptables -C INPUT -p tcp --dport "$port" -s "$src" -j ACCEPT 2>/dev/null \
                || iptables -I INPUT 1 -p tcp --dport "$port" -s "$src" -j ACCEPT
        done
    done
fi
if ip link show ens3 >/dev/null 2>&1; then
    if ! tc qdisc show dev ens3 | grep -q "qdisc prio 1:" \
        || ! tc qdisc show dev ens3 | grep -q "fq_codel 10:" \
        || ! tc filter show dev ens3 parent 1: | grep -q "flowid 1:1"; then
        tc qdisc replace dev ens3 root handle 1: prio bands 2 \
            priomap 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1
        tc qdisc replace dev ens3 parent 1:1 handle 10: fq_codel target 2ms interval 50ms
        tc qdisc replace dev ens3 parent 1:2 handle 20: fq_codel
        tc filter replace dev ens3 parent 1: protocol ip prio 1 u32 \
            match ip tos 0xb8 0xff flowid 1:1
    fi
fi
exit 0
