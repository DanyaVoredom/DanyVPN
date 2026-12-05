#!/bin/bash
set -euo pipefail
# shellcheck source=/dev/null
. /opt/DanyVPN/.env
host=${BACKUP_REMOTE%%:*}
dir=${BACKUP_REMOTE#*:}
key=${BACKUP_SSH_KEY:?}
known=/opt/DanyVPN/deploy/ru_known_hosts
tmp=$(mktemp -d /tmp/danyvpn-restore.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
latest=$(ssh -i "$key" -o BatchMode=yes -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile="$known" "$host" \
    "ls -t '$dir'/offsite-*.gpg 2>/dev/null | head -1")
if [ -z "$latest" ]; then
    echo "no encrypted offsite backup"
    exit 1
fi
scp -q -i "$key" -o BatchMode=yes -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile="$known" "$host:$latest" "$tmp/archive.gpg"
gpg --batch --yes --decrypt --output "$tmp/archive.tar.gz" "$tmp/archive.gpg"
mkdir "$tmp/out"
tar -xzf "$tmp/archive.tar.gz" -C "$tmp/out"
for db in "$tmp"/out/*.db; do
    sqlite3 "$db" "pragma integrity_check;" | grep -qx ok
done
date -u +%Y-%m-%dT%H:%M:%SZ > /opt/DanyVPN/data/restore_test.ok
echo "restore test ok: $latest"
