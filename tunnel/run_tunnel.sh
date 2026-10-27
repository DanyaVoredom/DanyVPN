#!/bin/bash
set -u
ENV_FILE=/opt/DanyVPN/.env
LOG=/opt/DanyVPN/tunnel/cf.log
URL_FILE=/opt/DanyVPN/tunnel/cf.url
CF=/usr/local/bin/cloudflared

publish() {
    local url="$1" host
    [ -z "$url" ] && return
    host="${url#https://}"
    [ "$(cat "$URL_FILE" 2>/dev/null)" = "$url" ] && return
    printf '%s\n' "$url" > "$URL_FILE"
    sed -i -E "s#^VPN_HOST=.*#VPN_HOST=${host}#; s#^VPN_TLS_NAME=.*#VPN_TLS_NAME=${host}#" "$ENV_FILE"
    systemctl restart danyvpn-web.service
}

while true; do
    : > "$LOG"
    "$CF" tunnel --url http://127.0.0.1:18087 --no-autoupdate >>"$LOG" 2>&1 &
    CF_PID=$!
    URL=""
    for _ in $(seq 1 60); do
        sleep 2
        URL=$(grep -oE "https://[a-z0-9-]+\.trycloudflare\.com" "$LOG" | head -1)
        [ -n "$URL" ] && break
        kill -0 "$CF_PID" 2>/dev/null || break
    done
    if [ -n "$URL" ]; then
        publish "$URL"
        OK=0
        for _ in $(seq 1 20); do
            CODE=$(curl -s -o /dev/null -w "%{http_code}" --max-time 5 "$URL/healthz")
            if [ "$CODE" = "200" ]; then OK=1; break; fi
            sleep 3
        done
        if [ "$OK" != "1" ]; then
            kill "$CF_PID" 2>/dev/null
            wait "$CF_PID" 2>/dev/null
            sleep 3
            continue
        fi
    fi
    wait "$CF_PID"
    sleep 5
done
