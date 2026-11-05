#!/bin/sh
set -eu
cd /opt/DanyVPN
branch=$(git rev-parse --abbrev-ref HEAD)
if [ "$branch" != "prod" ]; then
    git checkout -q prod || exit 1
fi
git fetch -q origin prod
local=$(git rev-parse HEAD)
remote=$(git rev-parse origin/prod)
if [ "$local" = "$remote" ]; then
    systemctl is-active --quiet danyvpn-web danyvpn
    exit $?
fi
git merge -q --ff-only origin/prod
systemctl restart danyvpn-web danyvpn
