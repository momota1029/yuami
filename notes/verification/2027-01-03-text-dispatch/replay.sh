#!/usr/bin/env bash
# From repository root on Linux. The destination must not exist.
set -euo pipefail
here=$(realpath "$(dirname "$0")")
mkdir -- "${1:?new output directory}"
out=$(realpath "$1")
d=$(mktemp -d "$out/build.XXXXXXXX")
trap 'rm -r -- "$d"' EXIT
trap 'exit 1' HUP INT TERM
export LC_ALL=C PYTHONDONTWRITEBYTECODE=1 CPU=${CPU:-8}
export CARGO_INCREMENTAL=0 GIT_CEILING_DIRECTORIES="$d"
unset LONG_CASES RESTART YUAMI_BUILD_PROFILE YUAMI_STANDARD_HEADERS YUMARK_BODY_FONTS YUMARK_FONTS
unset YUAMI_CACHE YULANG_CACHE CARGO_PROFILE_RELEASE_DEBUG CFLAGS RUSTFLAGS
ulimit -c 0
ulimit -s 65536
base=baa60d510bc41a51e72db896aaf18d17fbf577c0
for tree in old new probe; do
    mkdir "$d/$tree"
    git archive "$base" | tar xf - -C "$d/$tree"
done
# Recover the measured implementation without later edits or test-only additions.
change=$(git log -1 --diff-filter=A --format=%H -- notes/verification/2027-01-03-text-dispatch/plan.md)
test -n "$change"
branch=crates/yu-core/src/recursive/branch
git diff "$change^" "$change" -- "$branch/vm.rs" "$branch/recognizer.rs" \
    "$branch/vm/select.rs" "$branch/vm/select/literals.rs" \
    crates/yu-core/src/effect/nominal/syntax/script/flow/strict_exit_replay.rs | git -C "$d/new" apply -
git -C "$d/new" apply -R "$here/replay-check.patch"
v=notes/verification
reduction="$v/2027-01-02-print-reduction"
last="$v/2027-01-01-vm-literals"
reads="$v/2027-01-02-selection-reads"
prev="$v/2027-01-02-print-initializers"
dispatch="$v/2027-01-02-vm-scalar-dispatch"
reload="$v/2027-01-02-print-reload"
prior="$v/2027-01-02-print-transfers"
cd "$d/old"
python3 -B "$v/2027-01-02-print-dispatch/worker.py" "$d/old"
node web/playground/scripts/yumark-fonts.mjs "$d/fonts" > "$out/fonts.log" 2>&1
if [[ -f "$d/fonts/STIXTwoMath-Regular.otf" ]]; then mv "$d/fonts/STIXTwoMath-Regular.otf" "$d"; fi
test "$(find "$d/fonts" -name '*.otf' | wc -l)" -eq 8
mkdir "$d/input"
python3 -B - "$d/input" <<'PY'
from pathlib import Path
from runpy import run_path
import sys
run_path("notes/verification/2026-12-30-typesetting-costs/pages.py")["sources"](Path(sys.argv[1]))
PY
for version in before after; do
    src=old
    export CARGO_TARGET_DIR="$d/build" CARGO_BUILD_JOBS=7
    if [[ "$version" == after ]]; then
        src=new
        export CARGO_TARGET_DIR="$d/release-new" CARGO_BUILD_JOBS=7
    fi
    (
        cd "$d/$src"
        YUAMI_STANDARD_HEADERS="$d/$version.headers" bash scripts/release/build-checked.sh --bin yulang
        cp "$CARGO_TARGET_DIR/release/yuami" "$d/$version"
        bash "$d/old/$last/link.sh" "$CARGO_TARGET_DIR/release" "$d/worker-$version"
    ) > "$out/$version.log" 2>&1
    bash "$here/trace.sh" "$d" "$src"
    sed 's/dwarf,8192/dwarf,256/' "$prev/profile.py" | timeout 90 python3 -B - "$d" "$version" > "$out/profile-$version.log"
    sed "s/timeout 48/timeout 105/;s/--branch-sim=no/--branch-sim=yes/" "$prev/instructions.sh" | bash -s -- "$d" "$version"
    bash "$dispatch/calls.sh" "$d" "$version"
done
python3 -B "$here/paths.py" "$d" > "$out/paths.csv"
bash "$here/sites.sh" "$d" > "$out/sites.csv"
ln -s before.headers "$d/standard.headers"
python3 -B "$reduction/sizes.py" "$d" "$out" > "$out/sizes.csv"
python3 -B "$v/2027-01-02-bundled-print/records.py" "$d" > "$out/records.csv"
python3 -B "$prev/decode.py" "$d" before after > "$out/cpu.csv"
python3 -B "$dispatch/counts.py" "$d" before after > "$out/counts.csv"
python3 -B "$dispatch/edges.py" "$d" before after > "$out/edges.csv"
python3 -B "$here/costs.py" "$d" > "$out/costs.csv"
bash "$prior/times.sh" "$d" "$out" pilot
bash "$here/tables.sh" "$d"
bash "$here/tags.sh" "$d" "$out"
bash "$v/2027-01-02-vm-guard/bit/times.sh" "$d" "$out"
python3 -B "$reduction/cases.py" "$d" before after > "$out/reduction.tsv"
python3 -B "$prior/cases.py" "$d" before after > "$out/math.tsv"
mkdir "$d/complete"
cp "$d/fonts"/*.otf "$d/complete/"
for name in lmsans10-bold lmsans{8,9,10,12,17}-regular lmroman{9,12,17}-regular lmroman12-bold; do
    cp "$(kpsewhich "$name.otf")" "$d/complete/"
done
python3 -B "$reduction/anchors.py" "$d" before after > "$out/positions.tsv"
bash "$reads/outputs.sh" "$d" "$out"
python3 -B "$reload/accents.py" "$d" before after > "$out/accents.tsv"
sed 's|dir="$d/build/release"|dir="$d/release-new/release"|' "$reload/live.sh" | bash -s -- "$d"
(cd "$d/new"; bash "$v/2027-01-01-print-restore/check-bundled.sh" "$CARGO_TARGET_DIR" "$d"; "$d/article-tests" --test-threads=1)
bash "$here/again.sh" "$d" "$out"
bash "$here/check.sh" "$out" "$d"
