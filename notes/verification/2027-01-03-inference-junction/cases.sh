#!/usr/bin/env bash
# Conditions (§5.9), callback permissions (§5.4), loop transfers (§3c.2).
# Keep repeated applications at a fixed call site inside via or go.
set -euo pipefail
d=${1:?scratch directory}/boundary
mkdir -p "$d"

cat >"$d/plain-test.yu" <<'YU'
my pick (x: int) = if x > 0: x+1 else: 0
my via n = pick (n+0)
say: (via 0, via 1, via 0, via 3, via 5)
YU
cat >"$d/nested-test.yu" <<'YU'
my pick (x: int) =
    if not (x == 0 or x == 1): builtin::abort "invalid label"
    if x == 1 and not (x == 0): 3 else: 4
my via n = pick (n+0)
say: (via 0, via 1, via 0, via 1, via 1)
YU

# A local offer, universal choice and non-local return from the test.
cat >"$d/local-test.yu" <<'YU'
our pick (n: int) = if junction::or(): n else: 0
our both (n: int) = if junction::and(): n else: 0
our finish (n: int) = if junction::ret false: n else: 0
my via n = (pick (n+0), both (n+0), finish (n+0))
say: (via 1, via 2, via 3)
YU

# Changing only permission changes whether choose targets inner or its caller.
cat >"$d/outer-offer.yu" <<'YU'
our inner f = if f(): false else: true
our choose () = junction::or()
our via () = inner choose
my go () = if via(): 7 else: 8
say: (go(), go(), go())
YU
sed '1s/inner f/inner (f: () -> [junction] bool)/' "$d/outer-offer.yu" >"$d/inner-offer.yu"
# Unhandled junction after the repeated successful calls.
sed '$a via()' "$d/outer-offer.yu" >"$d/unhandled-offer.yu"

cat >"$d/mixed-test.yu" <<'YU'
our hit () = if (catch junction::or(): junction::or(), k -> k false): 1 else: 2
our miss () = if (catch junction::or(): junction::or(), k if false -> k false): 1 else: 2
my via () = (hit(), miss())
say: (via(), via(), via())
YU

# Re-entering the same instruction must drop the pending choice on redo.
cat >"$d/retry-choice.yu" <<'YU'
my go () =
    my $n = 0
    for i in 1..1:
        if ({ my x = any [1,2]; &n = $n + 1; if $n == 1: redo; false }): say 7
    $n
say: (go(), go(), go())
YU
cat >"$d/stop-loop.yu" <<'YU'
my go (limit: int) =
    my $n = 0
    for i in 0..<5:
        if i == limit: last
        if i == 1: next
        &n = $n + i
    $n
my via n = go (n+0)
say: (via 1, via 3, via 2, via 4)
YU
# A delayed consumer forces a type error after multiple complete traversals.
sed '$d' "$d/stop-loop.yu" >"$d/wrong-loop.yu"
cat >>"$d/wrong-loop.yu" <<'YU'
say: (via 1, via 3, via 2)
my value: str = via 4
value
YU

# The condition result is pure, but its selected branch contains a closure.
cat >"$d/captured-test.yu" <<'YU'
my go (n: int) =
    my add x = x+n
    my sub_n x = x-n
    my f = if n > 1: add else: sub_n
    f 10
my via n = go (n+0)
say: (via 1, via 3, via 2, via 0)
YU
# A skipped operand must still be checked.
cat >"$d/dead-test.yu" <<'YU'
if true or 42: 1 else: 0
YU
