"""Relate retried case targets, folded branch pairs and producer-local tags."""

import sys
from collections import Counter, defaultdict
from pathlib import Path

from collect import write
from project import compact


def blocks(path, phase):
    data = {}
    take = False
    with path.open() as f:
        for line in f:
            op, *x = line.split()
            if op == "case":
                take = int(x[0]) == phase
                if take:
                    i = int(x[1])
                    assert i not in data
                    stream = []
                    spans = defaultdict(dict)
                    data[i] = stream, spans
            elif op == "done":
                take = False
            elif take:
                if op in (
                    "begin",
                    "end",
                    "boundary",
                    "resolve",
                    "label",
                    "branch",
                    "arm",
                    "slot",
                    "obsolete",
                ):
                    stream.append((op, *x))
                if op in (
                    "begin",
                    "end",
                    "refined",
                    "visit",
                    "gate",
                    "region",
                    "scratch",
                ):
                    r = spans[int(x[0])]
                    assert op not in r
                    r[op] = x[1:]
                    r[op + "_at"] = len(stream)
    return data


def inspect(stream, x):
    start = int(x["begin"][3])
    label = int(x["begin"][4])
    end = int(x["end"][2])
    events = stream[x["begin_at"] : x["end_at"]]
    changed = Counter(
        tuple(map(int, e[1:]))
        for e in stream[x["end_at"] : x["refined_at"]]
        if e[0] == "obsolete"
    )
    patches = Counter()
    history = []
    bound = set()
    reasons = set()
    recipes = []
    marks = []
    log = []
    tags = set()
    cut = 0
    retry = 0
    removed = 0
    for kind, *v in events:
        if kind == "label" and v[0] != "retry":
            act, i, at = v
            if i == "-":
                log.append(("label", act))
                continue
            i, at = int(i), int(at)
            if act == "patch":
                patches[i, at] += 1
            log.append(
                ("label", act, i - (start if act == "patch" else label), at - start)
            )
        if kind == "boundary":
            act, i, at, _, _ = v
            log.append(("boundary", act, int(i) - label, int(at) - start))
        if kind == "branch":
            act, *numbers = v
            args = list(map(int, numbers))
            history.append((act, *(j - start for j in args)))
            if act == "bind":
                (t,) = args
                if not start <= t <= end:
                    reasons.add("external-bind")
                bound.add(t)
            if act == "retry":
                at, t = args
                retry += 1
                if not start <= t <= at < end:
                    reasons.add("external-jump")
                if t not in bound:
                    reasons.add("missing-bind")
            if act == "cut":
                test, skip, target = args
                cut += 1
                if test < start or test + 1 != skip or skip + 1 != target:
                    reasons.add("bad-cut")
                for j in (test, skip):
                    if not patches[j, target]:
                        reasons.add("missing-patch")
                    patches[j, target] -= 1
                    if changed[j, target]:
                        removed += 1
                        changed[j, target] -= 1
        if kind == "slot":
            _, act, _, _, width, site, _ = v
            if site != "effects/escape.rs":
                marks.append("other-site")
            if act not in ("insert", "get"):
                marks.append("update")
            recipes.append((act, int(width)))
        if kind == "arm":
            tag, k, extra = v
            group = [int(tag)] + [int(i) for i in extra[1:].split(",") if i]
            if any(not start <= i < end for i in group):
                marks.append("external-tag")
            if k == "0":
                marks.append("opaque")
            tags.update(group)
            recipes.append(("alternative", int(k), *(i - start for i in group)))
    if sum(changed.values()):
        reasons.add("changed")
    verdict = x["refined"][0]
    if verdict != "ok":
        reasons.add(verdict)
    if retry != events.count(("label", "retry", "-", "-")):
        reasons.add("retry-count")
    status, fixes = compact(log)
    return (
        {
            "status": "|".join(sorted(reasons)) or "ok",
            "binds": len(bound),
            "retry": retry,
            "cut": cut,
            "removed": removed,
            "unaccounted": sum(changed.values()),
            "arms": len(tags),
            "bodies": "|".join(sorted(set(marks)))
            or ("encoded" if recipes else "none"),
            "projected": status,
            "patches": fixes,
        },
        history,
        recipes,
    )


def compare(p):
    primary = blocks(p / "details.log", 2)
    check = blocks(p / "second.notes", 0)
    assert sorted(primary) == sorted(check) == list(range(43))
    rows = []
    for file, (stream, spans) in sorted(check.items()):
        _, old = primary[file]
        assert old.keys() == spans.keys()
        history = {}
        for i, item in sorted(spans.items()):
            for key in ("visit", "region", "scratch", "gate"):
                assert old[i][key] == item[key], (file, i, key, old[i][key], item[key])
            if item["region"][1] == "existing":
                continue
            meta, h, r = inspect(stream, item)
            history[i] = meta, h, r
            if item["scratch"][1] != "match":
                continue
            prior = int(item["scratch"][0])
            prev, ph, pr = history[prior]
            changes = "same" if h == ph else "different"
            payload = "same" if r == pr else "different"
            same = changes == "same" and meta["status"] == prev["status"] == "ok"
            rows.append(
                dict(
                    file=file,
                    i=i,
                    prior=prior,
                    prior_status=prev["status"],
                    prior_mask=spans[prior]["gate"][2],
                    prior_pending=int(spans[prior]["gate"][4])
                    - int(spans[prior]["gate"][5]),
                    prior_risk=spans[prior]["region"][4],
                    branches=changes,
                    payload=payload,
                    local=same,
                    **meta,
                )
            )
    assert len(rows) == 5100
    write(p / "refinement.csv", list(rows[0]), rows)


if __name__ == "__main__":
    compare(Path(sys.argv[1]))
