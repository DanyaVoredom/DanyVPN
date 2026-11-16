#!/bin/sh
LIMIT=3000
n=$(ss -Htan state established '( sport = :8000 )' 2>/dev/null | wc -l)
[ "$n" -le "$LIMIT" ] && exit 0
logger -t shiroapi-guard "backend connections $n, restarting shiroapi"
systemctl restart shiroapi
