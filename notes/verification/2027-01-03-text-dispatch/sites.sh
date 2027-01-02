#!/usr/bin/env bash
set -euo pipefail
here=$(realpath "$(dirname "$0")")
d=$(realpath "$1")
out="$d/trace-new"
for case in pattern disjunction;do
    TRACE_STEPS="$out/$case.trace" YUAMI_CACHE=off timeout 60 "$d/dev/debug/yuami" run --depth 65536 "$here/$case.yu" > "$out/$case.out"
    test "$(cat "$out/$case.out")" = 20224
done
python3 -B - "$out" <<'PY'
from pathlib import Path
import struct
import sys
d = Path(sys.argv[1])
print("case,batches,tests,whole")
for name in ("pattern", "disjunction"):
    order = [pc for pc, in struct.iter_unpack("<I", (d/f"{name}.pc").read_bytes())]
    batches, implicit, whole = [sum((pc >> i) & 1 for pc in order) for i in (30,29,28)]
    assert implicit % 3 == 0
    print(name,batches,batches+implicit//3,whole,sep=",")
PY
