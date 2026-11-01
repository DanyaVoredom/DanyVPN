#!/bin/sh
set -u
echo 1 > /proc/sys/net/ipv4/ip_forward 2>/dev/null || true
iptables -t nat -C PREROUTING -p tcp --dport 8443 -j DNAT --to-destination 10.10.10.2:8443 2>/dev/null \
    || iptables -t nat -A PREROUTING -p tcp --dport 8443 -j DNAT --to-destination 10.10.10.2:8443
iptables -t nat -C POSTROUTING -d 10.10.10.2 -p tcp --dport 8443 -j MASQUERADE 2>/dev/null \
    || iptables -t nat -A POSTROUTING -d 10.10.10.2 -p tcp --dport 8443 -j MASQUERADE
iptables -t nat -C PREROUTING -p tcp --dport 2096 -j DNAT --to-destination 10.10.10.2:2094 2>/dev/null \
    || iptables -t nat -A PREROUTING -p tcp --dport 2096 -j DNAT --to-destination 10.10.10.2:2094
iptables -t nat -C POSTROUTING -d 10.10.10.2 -p tcp --dport 2094 -j MASQUERADE 2>/dev/null \
    || iptables -t nat -A POSTROUTING -d 10.10.10.2 -p tcp --dport 2094 -j MASQUERADE
