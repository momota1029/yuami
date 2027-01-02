#!/usr/bin/env bash
set -euo pipefail
here=$(realpath "$(dirname "$0")")
d=$(realpath "$1")
out=$(realpath "$2")
for first in before after;do
    other=after; n=3
    if [[ "$first" == after ]];then other=before;n=32;fi
    timeout 60 taskset -c "${CPU:-8}" python3 -B "$here/compare.py" "$d" "$n" "$first" "$other" > "$out/tags-$first.tsv"
done
