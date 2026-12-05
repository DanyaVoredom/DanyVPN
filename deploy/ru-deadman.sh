#!/bin/bash
set -u
# shellcheck source=/dev/null
. /etc/danyvpn-alert.env
state_file=/run/danyvpn-deadman.state
url=https://danyvpn.cloudpub.ru/healthz
ok=0
for _ in 1 2 3; do
    code=$(curl -s -o /dev/null -m 10 -w "%{http_code}" "$url" 2>/dev/null || true)
    if [ "$code" = "200" ]; then
        ok=1
        break
    fi
    sleep 10
done
prev=$(cat "$state_file" 2>/dev/null || echo ok)
send() {
    curl -s -m 10 --resolve "api.telegram.org:443:${TG_RESOLVE:-149.154.167.220}" \
        "https://api.telegram.org/bot${TG_TOKEN}/sendMessage" \
        --data-urlencode "chat_id=${TG_CHAT}" --data-urlencode "text=$1" \
        >/dev/null 2>&1 || true
}
if [ "$ok" = "1" ]; then
    if [ "$prev" = "fail" ]; then
        send "DanyVPN: cloudpub снова отвечает"
    fi
    echo ok >"$state_file"
else
    if [ "$prev" != "fail" ]; then
        send "DanyVPN: cloudpub health не отвечает 3 раза подряд"
    fi
    echo fail >"$state_file"
fi
