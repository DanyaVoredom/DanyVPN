#!/bin/bash
cg=/sys/fs/cgroup/danyvpn-bg.slice/cgroup.procs
for pid in $(pgrep -x tesseract) $(pgrep -u vpncollector 2>/dev/null); do
    renice -n 19 -p "$pid" >/dev/null 2>&1
    ionice -c 3 -p "$pid" >/dev/null 2>&1
    if [ -w "$cg" ]; then
        echo "$pid" >"$cg" 2>/dev/null
    fi
done
exit 0
