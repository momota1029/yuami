#!/usr/bin/env bash
set -euo pipefail
d=$(realpath "$1")
cd "$d/old"
for version in before after;do
    mkdir "$d/access-$version"
    for f in notes/verification/{2027-01-01-vm-literals/rows,2027-01-02-integer-operands/tiers}.yu;do
        YUAMI_CACHE=off "$d/$version" run --depth 65536 "$f" > "$d/access-$version/$(basename "$f" .yu).out"
    done
done
