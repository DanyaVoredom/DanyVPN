#!/bin/bash
bgpath=$(systemctl show danyvpn-bg.slice -p ControlGroup --value)
bgcg=
if [ -n "$bgpath" ]; then
    bgcg=/sys/fs/cgroup$bgpath/cgroup.procs
fi
for pid in $(pgrep -x tesseract) $(pgrep -u vpncollector 2>/dev/null); do
    renice -n 19 -p "$pid" >/dev/null 2>&1
    ionice -c 3 -p "$pid" >/dev/null 2>&1
    if [ -n "$bgcg" ] && [ -w "$bgcg" ]; then
        echo "$pid" >"$bgcg" 2>/dev/null
    fi
done
systemctl start qoder-bg.slice >/dev/null 2>&1
qpath=$(systemctl show qoder-bg.slice -p ControlGroup --value)
qcg=
if [ -n "$qpath" ]; then
    qcg=/sys/fs/cgroup$qpath/cgroup.procs
fi
for pid in $(pgrep -f "/opt/QoderWork/"); do
    renice -n 19 -p "$pid" >/dev/null 2>&1
    ionice -c 3 -p "$pid" >/dev/null 2>&1
    if [ -n "$qcg" ] && [ -w "$qcg" ]; then
        echo "$pid" >"$qcg" 2>/dev/null
    fi
done
for pid in $(pgrep -f "/root/.cache/ms-playwright/.*/chrome" 2>/dev/null); do
    renice -n 19 -p "$pid" >/dev/null 2>&1
    ionice -c 3 -p "$pid" >/dev/null 2>&1
done
exit 0
