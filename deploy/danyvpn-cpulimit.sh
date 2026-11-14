#!/bin/bash
cgpath=$(systemctl show danyvpn-bg.slice -p ControlGroup --value)
cg=
if [ -n "$cgpath" ]; then
    cg=/sys/fs/cgroup$cgpath/cgroup.procs
fi
for pid in $(pgrep -x tesseract) $(pgrep -u vpncollector 2>/dev/null); do
    renice -n 19 -p "$pid" >/dev/null 2>&1
    ionice -c 3 -p "$pid" >/dev/null 2>&1
    if [ -n "$cg" ] && [ -w "$cg" ]; then
        echo "$pid" >"$cg" 2>/dev/null
    fi
done
exit 0
