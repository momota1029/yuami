#!/usr/bin/env bash
# One more series after the output checks. No concurrent measurements in this script.
set -euo pipefail
d=$(realpath "$1")
out=$(realpath "$2")
here=$(realpath "$(dirname "$0")")
cd "$d/old"
unset YUAMI_STANDARD_HEADERS YUAMI_CACHE YULANG_CACHE YUMARK_BODY_FONTS YUMARK_FONTS
export CPU=${CPU:-8}
date -u
uptime
v=notes/verification
sed -e 's/if tag == "repeat":/if tag == "last":/' -e 's/for trial in range(6):/for trial in range(17):/' \
    -e 's/\["before", "after", "typst"\]/["after", "before", "typst"]/' "$v/2027-01-02-bundled-print/measure.py" |
    timeout 120 python3 -B - "$d" time last > "$out/last.csv"
timeout 60 taskset -c "$CPU" python3 -B "$here/compare.py" "$d" 64 before after > "$out/tags-last.tsv"
timeout 75 taskset -c "$CPU" python3 -B "$v/2027-01-02-integer-operands/tables.py" "$d" > "$out/tables-last.csv"
for start in before after;do
    end=before
    if [[ "$start" == before ]];then end=after;fi
    sed '/^    with ExitStack() as stack:/i\    if case not in ("math","paper"): continue
    s/, 128)/, 32)/g
    s/if trials == 32:/if False:/' "$v/2027-01-02-selection-reads/process.py" |
        timeout 100 taskset -c "$CPU" python3 -B - "$d" "$start" "$end" > "$out/last-$start.csv"
done
date -u
uptime
