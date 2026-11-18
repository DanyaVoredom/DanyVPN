#!/bin/sh
set -eu
cd "${DANYVPN_DIR:-/opt/DanyVPN}"
check_services() {
    systemctl is-active --quiet danyvpn-web && systemctl is-active --quiet danyvpn
}

branch=$(git rev-parse --abbrev-ref HEAD)
if [ "$branch" != "prod" ]; then
    git checkout -q prod || exit 1
fi
git fetch -q origin prod
target=$(git rev-parse FETCH_HEAD)
stamp=data/applied-prod
applied=$(cat "$stamp" 2>/dev/null || :)
if [ "$(git rev-parse HEAD)" = "$target" ] && [ "$applied" = "$target" ]; then
    check_services
    exit $?
fi
git merge -q --ff-only "$target"
test "$(git rev-parse HEAD)" = "$target"
if [ -x .venv/bin/pip ]; then
    .venv/bin/pip install -q -r requirements.txt
fi
systemctl restart danyvpn-web danyvpn
check_services
mkdir -p data
pending=$(mktemp "$stamp.XXXXXX")
trap 'rm -f "$pending"' 0
printf '%s\n' "$target" > "$pending"
mv -f "$pending" "$stamp"
