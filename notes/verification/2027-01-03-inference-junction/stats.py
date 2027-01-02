"""Summarize coverage on disjoint call intervals and whole-input differences."""

import csv
import sys
from collections import Counter
from pathlib import Path
from statistics import median

root = Path(sys.argv[1])


def read(name):
    with (root / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def total(rows, col):
    return sum(int(r[col]) for r in rows)


def counts(rows, *columns):
    return sorted(Counter(tuple(r[k] for k in columns) for r in rows).items())


def disjoint(label, items):
    totals = Counter()
    ends = {}
    for x in items:
        file = x["file"]
        i = int(x["i"])
        if ends.get(file, 0) > i:
            continue
        ends[file] = i + int(x["size"])
        totals.update(calls=1, work=int(x["work"]), body_ns=int(x["body_ns"]))
    print(
        label, "qualify", len(items), "outer", list(totals.items()), "files", len(ends)
    )


def report():
    regions = read("regions")
    for phase in ("1", "2"):
        current = [r for r in regions if r["phase"] == phase]
        assert total(current, "bodies") == 11311
        hits = [r for r in current if r["tape"] == "match"]
        print(
            "pass",
            phase,
            "matches",
            total(hits, "bodies"),
            "self ns",
            total(current, "ns"),
        )
        for k in ("control", "table"):
            c = Counter()
            for r in hits:
                c[r[k]] += int(r["bodies"])
            print(k, sorted(c.items()))
    direct = read("calls")
    assert all(r["phase"] == "2" for r in direct)
    assert [(int(r["file"]), int(r["i"])) for r in direct] == sorted(
        {(int(r["file"]), int(r["i"])) for r in direct}
    )
    for name in (
        "check_label",
        "for_in",
        "numbers",
        "select_row",
        "parse",
        "append",
        "incomplete",
    ):
        a = [r for r in direct if r["name"] == name]
        b = [r for r in a if r["tape"] == "match"]
        print(name, "obs", len(a), "matches", len(b), "self ns", total(b, "expand"))
        print(" labels", counts(b, "narrow", "wide", "control"))
        print(
            " slots",
            counts(b, "table", "mask"),
            "writes / read / after",
            total(b, "insert") + total(b, "overwrite"),
            total(b, "used"),
            total(b, "later"),
        )
    items = [r for r in direct if r["tape"] == "match" and int(r["enter"])]

    def valid(r):
        return (
            r["control"] in ("strict", "wide")
            and int(r["quiet"]) == int(r["enter"])
            and r["mixed"] == "0"
        )

    def no_pending(r):
        return r["pending"] == "0"

    disjoint("with conditions", items)
    items = [r for r in items if valid(r) and no_pending(r)]
    disjoint("internal labels incl joins", items)
    items = [
        r for r in items if r["table"] in ("none", "local") and int(r["mask"]) in (0, 2)
    ]
    disjoint("local closure accesses", items)
    items = [r for r in items if r["table"] == "none" and r["mask"] == "0"]
    disjoint("no closure access", items)
    items = [r for r in items if r["control"] == "strict"]
    disjoint("strict labels", items)
    disjoint("no named write", [r for r in items if r["writes"] == "-"])
    for phase in ("1", "2"):
        slots = [r for r in read("access") if r["phase"] == phase]
        writes = [r for r in slots if r["op"] in ("insert", "overwrite")]
        print(
            "pass",
            phase,
            "table ops",
            total(slots, "ops"),
            "writes",
            total(writes, "ops"),
            "observed",
            total(writes, "observed"),
        )
    for r in read("frames"):
        if r["phase"] == "2":
            print("visibility", r["op"], r["shared"], r["ops"], r["depth"])


def cost():
    before, after = read("base-alloc"), read("append-alloc")
    assert len(before) == len(after) == 86
    assert [r["case"] for r in before] == [r["case"] for r in after]
    for n in (0, 43):
        for k in ("events", "units"):
            a, b = [total(xs[n : n + 43], k) for xs in (before, after)]
            print("alloc", 1 + n // 43, k, a, b, b - a, f"{100 * (b / a - 1):+.3f}%")
    timings = read("timing")
    assert len(timings) == 172
    for kind in ("cpu", "wall"):
        pairs = []
        for sample in ("1", "2", "3"):
            rows = [r for r in timings if r["sample"] == sample]
            assert len(rows) == 43
            a, b = [
                total(rows, build + "_" + kind + "_ns") for build in ("base", "fixed")
            ]
            pairs.append(100 * (b / a - 1))
            print(kind, sample, a, b, f"{pairs[-1]:+.3f}%")
        print(
            kind,
            "median and range",
            f"{median(pairs):+.3f}% [{min(pairs):+.3f}%, {max(pairs):+.3f}%]",
        )


def finer():
    checks = read("refinement")
    assert len(checks) == 5100
    print("branch observations", counts(checks, "status", "branches", "local"))
    print("payload observations", counts(checks, "bodies", "payload"))
    print("projection", counts(checks, "projected"))
    by_id = {(x["file"], x["i"]): x for x in checks}
    hits = []
    for item in read("calls"):
        if item["tape"] != "match":
            continue
        r = by_id[item["file"], item["i"]]
        assert r["prior"] == item["prior"]
        hits.append(item | r)
    for name in ("check_label", "for_in", "numbers", "select_row", "parse", "append"):
        a = [r for r in hits if r["name"] == name]
        print(name, counts(a, "local", "status", "projected", "bodies", "payload"))
        print(
            "  retry / cut / removed / unaccounted",
            *[total(a, k) for k in ("retry", "cut", "removed", "unaccounted")],
        )

    def candidate(r):
        return (
            int(r["enter"]) > 0
            and r["local"] == "True"
            and r["projected"] == "same"
            and r["enter"] == r["quiet"]
            and r["mixed"] == r["outside"] == r["unbalanced"] == r["out_label"] == "0"
            and r["control"] not in ("events", "outer")
            and r["payload"] == "same"
            and r["bodies"] in ("none", "encoded")
            and r["table"] in ("none", "local")
            and int(r["mask"]) in (0, 2)
            and r["pending"] == "0"
        )

    chosen = [r for r in hits if candidate(r)]
    disjoint("projected, matching, local", chosen)
    chosen = [
        r
        for r in chosen
        if r["prior_pending"] == "0" and int(r["prior_mask"]) in (0, 2)
    ]
    disjoint("both side snapshots", chosen)
    no_writes = [r for r in chosen if r["writes"] == "-"]
    disjoint("no named write", no_writes)
    assert {(r["file"], r["i"]) for r in no_writes} == {
        (r["file"], r["i"]) for r in read("forecast") if r["outcome"] == "same"
    }
    no_access = [r for r in no_writes if r["table"] == "none"]
    disjoint("no table access", no_access)
    disjoint(
        "only label or alias bits on either side",
        [r for r in no_access if not (int(r["risk"]) | int(r["prior_risk"])) & ~160],
    )
    for_in = [x for x in chosen if x["name"] == "for_in"]
    print("for_in", counts(for_in, "insert", "used", "kinds"))
    for name in ("for_in", "check_label", "numbers", "select_row"):
        target = [r for r in chosen if r["name"] == name]
        disjoint(name, target)
        disjoint(name + " no named write", [r for r in target if r["writes"] == "-"])


def predictions():
    predictions = read("forecast")
    seen = {(r["file"], r["i"]): r for r in read("refinement")}
    for r in predictions:
        if r["outcome"] == "same":
            check = seen[r["file"], r["i"]]
            assert check["prior"] == r["prior"] and check["local"] == "True"
            assert r["later"] == "0"
    for n in (0, 1, 2, 3):
        selected = [r for r in predictions if int(r["previous"]) >= n]
        missed = [r for r in selected if r["outcome"] != "same"]
        print(
            "history",
            n,
            "predictions",
            len(selected),
            "miss",
            len(missed),
            counts(missed, "outcome"),
        )
        print(
            "  post hoc change in call tree",
            counts(missed, "delta"),
            "among hits",
            counts([r for r in selected if r["outcome"] == "same"], "delta"),
        )
        for name in (
            "for_in",
            "numbers",
            "check_label",
            "parse",
            "incomplete",
            "select_row",
        ):
            hits = [r for r in selected if r["name"] == name]
            print(" ", name, len(hits), counts(hits, "outcome"))
    print(
        "for_in differences",
        counts(
            [
                r
                for r in predictions
                if r["name"] == "for_in" and r["outcome"] != "same"
            ],
            "delta",
            "old",
            "new",
        ),
    )
    print(
        "same tree, missed",
        counts(
            [r for r in predictions if r["delta"] == "same" and r["outcome"] != "same"],
            "name",
            "outcome",
        ),
    )


def epochs():
    rows = read("forecast")
    for scope in ("all", "for_in", "numbers", "check_label", "incomplete"):
        a = [r for r in rows if scope == "all" or r["name"] == scope]
        for test in ("own", "any_save", "dep_save"):
            b = [r for r in a if r["own"] == r[test] == "0"]
            misses = [r for r in b if r["outcome"] != "same"]
            print(
                "exclude",
                scope,
                test,
                "tested",
                len(b),
                "miss",
                len(misses),
                "deps",
                total(b, "deps"),
                counts(misses, "delta"),
            )
    calls = {(r["file"], r["i"]): r for r in read("calls")}
    for test in ("own", "any_save", "dep_save"):
        subset = [r for r in rows if r["simple"] == "1" and r["own"] == r[test] == "0"]
        print(
            "simple retry",
            test,
            len(subset),
            counts(subset, "outcome"),
            "deps",
            total(subset, "deps"),
        )
        matched = [calls[r["file"], r["i"]] for r in subset if r["outcome"] == "same"]
        disjoint("conditional on match", matched)
    scope = [
        r for r in rows if r["name"] == "for_in" and r["own"] == r["dep_save"] == "0"
    ]
    print(
        "for_in stable",
        counts(scope, "file", "outcome"),
        counts(scope, "simple", "insert", "read"),
    )
    for candidates in (scope, [r for r in scope if r["simple"] == "1"]):
        matched = [
            calls[r["file"], r["i"]] for r in candidates if r["outcome"] == "same"
        ]
        disjoint("for_in conditional on match", matched)
    bad = [
        r for r in rows if r["own"] == r["dep_save"] == "0" and r["outcome"] != "same"
    ]
    print("miss after dependency check", counts(bad, "outcome"))
    for k in (1, 2, 3):
        b = [
            r
            for r in rows
            if int(r["previous"]) >= k and r["own"] == r["dep_save"] == "0"
        ]
        print("history + dependency", k, len(b), counts(b, "outcome"))


report()
cost()
finer()
predictions()
epochs()
