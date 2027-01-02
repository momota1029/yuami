#!/usr/bin/env bash
set -euo pipefail
dir=$(cd "$(dirname "$0")" && pwd)
cd "$(git -C "$dir" rev-parse --show-toplevel)"
mode=${1:-verify}
[[ $mode == verify || $mode == run ]]
df -h "${TMPDIR:-/tmp}"
P=$(mktemp -d "${TMPDIR:-/tmp}/yu-junction.XXXXXXXX")
P=$(cd "$P" && pwd)
trap 'rm -r -- "$P"' EXIT
trap 'exit 1' HUP INT TERM
export CARGO_TARGET_DIR="$P/build" CARGO_BUILD_JOBS=6 RUST_MIN_STACK=33554432 LC_ALL=C.UTF-8
export YUAMI_CACHE=off YULANG_CACHE=off YUAMI_WORKLOAD="$P/inputs"
unset YUAMI_STANDARD_HEADERS YU_READY_DETAIL YU_POLL YU_CUT YU_CUT_LOG YU_RETAIN YU_SIGNAL YU_BINDERS YU_ORIGIN YU_BOUNDARY YU_WITNESS YU_LIFETIME YU_EXPAND YU_LABEL YU_TRIAL YU_FLOW_LOG
ulimit -s 32768
ulimit -c 0
N=notes/verification
cpu=${CPU_MAIN:-10}
rev=baa60d510bc41a51e72db896aaf18d17fbf577c0
X=$N/2027-01-02-inference-expand
R=$N/2027-01-02-inference-relocate
L=$N/2027-01-02-inference-labels
B=$N/2027-01-02-inference-prefix
export PYTHONPATH="$PWD/$R:$PWD/$X"
unset YU_READS
D=notes/verification/2027-01-03-inference-junction
J=notes/verification/2027-01-03-inference-reads
export PYTHONPATH="$PYTHONPATH:$PWD/$J"

for f in "$dir"/*.sh;do bash -n "$f";done
rustfmt --edition 2024 --config skip_children=true --check "$dir"/*.rs
(cd lean && lean --trust=0 -DwarningAsError=true "$dir/Condition.lean")
cp "$J/Reads.lean" "$P/"
(
    cd lean
    lean --trust=0 -DwarningAsError=true --root="$P" -o "$P/Reads.olean" "$P/Reads.lean"
    LEAN_PATH="$P" lean --trust=0 -DwarningAsError=true "$dir/Versions.lean"
)
mkdir "$P"/{src,trace,bench}
if [[ $mode == run ]];then
    for copy in src trace;do git archive "$rev"|tar xf - -C "$P/$copy";done
else
    git archive "$rev" crates/yu-core/src |tar xf - -C "$P/trace"
fi
python3 -B "$N/2026-12-31-main-inference/programs.py" "$P/inputs"
cp "$N/2026-12-31-propagation/compare.py" "$P/bench/"
python3 -B "$N/2027-01-02-inference-ready/worker.py" | python3 -B "$B/compare.py" flatten >"$P/bench/probe.rs"
python3 -B "$N/2027-01-01-inference-reuse/allocation.py" "$P"
bash "$J/cases.sh" "$P"
bash "$D/cases.sh" "$P"
instrument() {
    for x in "$X" "$R" "$L";do python3 -B "$x/install.py" "$P/trace";done
    for x in scratch install late origins;do python3 -B "$J/$x.py" "$P/trace";done
    python3 -B "$D/table.py" "$P/trace"
    python3 -B "$D/instrument.py" "$P/trace"
}
instrument

append_trial() {
    rm -r -- "$P/trace/crates/yu-core/src"
    git archive "$rev" crates/yu-core/src |tar xf - -C "$P/trace"
    python3 -B "$D/append.py" "$P/trace"
}

outputs=(forecast.csv refinement.csv regions.csv access.csv frames.csv calls.csv controls.csv timing.csv base-alloc.csv append-alloc.csv)
if [[ $mode == verify ]];then
    python3 -B "$D/refine.py" "$P/trace"
    append_trial
    for f in "${outputs[@]}";do cp "$dir/$f" "$P/";done
    python3 -B "$dir/stats.py" "$P" >"$P/summary.txt"
    cmp "$dir/summary.txt" "$P/summary.txt"
    cp "$dir"/base.{report,focus} "$P/"
    (cd "$P";grep -v '  base.check$' "$dir/checks.txt" |sha256sum -c -)
    python3 -B - "$dir" <<'PY'
from pathlib import Path
import sys
for f in Path(sys.argv[1]).glob("*.py"):
    compile(f.read_text(),str(f),"exec")
PY
    exit
fi

if [[ -n ${OUTPUT_DIR:-} ]]; then
    mkdir "$OUTPUT_DIR"
    OUTPUT_DIR=$(cd "$OUTPUT_DIR" && pwd)
fi

build() (
    local name=$1
    if [[ $name == base ]];then cd "$P/src";else cd "$P/trace";fi
    local extra=()
    if [[ $name == refine ]];then
        extra=(--config 'profile.release.package.yu-core.opt-level=0' --config 'profile.release.package.yu-core.codegen-units=64')
    fi
    timeout 900 cargo build --release --locked -j6 -p yu-core --lib --features syntax "${extra[@]}"
    python3 -B "$P/bench/compare.py" --link "$P/build/release" "$P/bench/$name"
    if [[ $name != refine ]];then
        timeout 150 "$P/bench/$name" --check >"$P/$name.check"
        cmp "$P/base.check" "$P/$name.check"
    fi
    cd "$P/src"
    if [[ $name == append || $name == base ]];then
        python3 -B "$P/alloc/compare.py" --link "$P/build/release" "$P/alloc/$name"
    fi
    tests=("$P"/cases/*.yu "$P"/extra/*.yu "$P"/widen/*.yu "$P"/context/*.yu "$P"/boundary/*.yu)
    [[ ${#tests[@]} == 48 ]]
    timeout 120 "$P/bench/$name" --report "${tests[@]}" >"$P/$name.report" 2>"$P/$name.rep-log"
    cmp "$P/base.report" "$P/$name.report"
    YU_EXPAND=events timeout 120 "$P/bench/$name" --focus "${tests[@]}" >"$P/$name.focus" 2>"$P/$name.details"
    cmp "$P/base.focus" "$P/$name.focus"
)
allocations() (
    local exe=$1
    cd "$P/src"
    source "$N/2027-01-01-inference-cold/paths.sh"
    taskset -c "$cpu" timeout 150 "$P/alloc/$exe" "${files[@]}" "${files[@]}" >"$P/$exe-alloc.csv"
)
build base
allocations base
build events
(
    cd "$P/src"
    for kind in events clock;do
        YU_EXPAND=$kind taskset -c "$cpu" timeout 150 "$P/bench/events" --sample \
            >"$P/$kind.time" 2>"$P/$kind.log"
    done
    mv "$P/events.log" "$P/details.log"
    python3 -B "$dir/observe.py" "$P"
)
append_trial
build append
allocations append
(cd "$P/src";taskset -c "$cpu" timeout 180 "$P/bench/base" --pair "$P/bench/append" >"$P/pair.jsonl")
python3 -B "$L/pair.py" "$P"
rm -r -- "$P/trace/crates/yu-core/src"
git archive "$rev" crates/yu-core/src |tar xf - -C "$P/trace"
instrument
python3 -B "$D/refine.py" "$P/trace"
build refine
(
    cd "$P/src"
    source "$N/2027-01-01-inference-cold/paths.sh"
    timeout 180 "$P/bench/base" --focus "${files[@]}" >"$P/first.focus" 2>"$P/first.notes"
    YU_EXPAND=events timeout 240 "$P/bench/refine" --focus "${files[@]}" >"$P/second.focus" 2>"$P/second.notes"
    cmp "$P/first.focus" "$P/second.focus"
)
python3 -B "$dir/relate.py" "$P"
python3 -B "$dir/forecast.py" "$P"
python3 -B "$dir/stats.py" "$P" | tee "$P/summary.txt"
(cd "$P";sha256sum base.check base.focus base.report >checks.txt)
if [[ -n ${OUTPUT_DIR:-} ]];then
    for f in "${outputs[@]}" base.focus base.report checks.txt summary.txt;do cp "$P/$f" "$OUTPUT_DIR/";done
fi
