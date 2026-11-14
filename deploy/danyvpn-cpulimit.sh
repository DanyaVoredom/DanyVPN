#!/bin/bash
for pid in $(pgrep -x tesseract) $(pgrep -u vpncollector 2>/dev/null); do
    renice -n 19 -p "$pid" >/dev/null 2>&1
    ionice -c 3 -p "$pid" >/dev/null 2>&1
done
exit 0
