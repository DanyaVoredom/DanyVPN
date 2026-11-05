#!/bin/sh
set -eu
cd /opt/DanyVPN
git fetch -q origin prod
local=$(git rev-parse HEAD)
remote=$(git rev-parse origin/prod)
if [ "$local" = "$remote" ]; then
    exit 0
fi
git merge -q --ff-only origin/prod
systemctl restart danyvpn-web danyvpn
