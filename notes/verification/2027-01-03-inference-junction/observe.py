"""Align tape records with ordered control and closure-table accesses."""

import sys
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path

from collect import SK, write
from extract import detail, records
from project import compact

HOT = {
    "numbers",
    "check_label",
    "for_in",
    "select_row",
    "parse",
    "incomplete",
    "append",
}
EVENTS = {"slot", "boundary", "resolve", "label"}
OPERATIONS = {"or", "and", "finish", "query"}
WRITES = {"insert", "overwrite"}


def load(src, raw=None):
    blocks = {}
    target = None
    with src.open() as f:
        for line in f:
            op, *xs = line.split()
            if raw and op in ("body", "shape", "case", "done", "visit", "region"):
                raw.write(line)
            if op == "case":
                target = int(xs[0]), int(xs[1])
                assert target not in blocks
                stream = []
                spans = defaultdict(dict)
                blocks[target] = (stream, spans)
            elif op == "done":
                target = None
            elif target is None:
                continue
            elif op in EVENTS or op == "frame":
                stream.append((op, *xs))
            elif op in ("begin", "end", "gate", "scratch", "audit", "origin"):
                item = spans[int(xs[0])]
                assert op not in item
                item[op] = xs[1:]
                if op in ("begin", "end"):
                    item[op + "_at"] = len(stream)
    return blocks


def tally(stream):
    # The last access to a specific version is enough to tell if any
    # read occurs after this call. Mutable borrows count as reads.
    last = {}
    until = {}
    for j in reversed(range(len(stream))):
        e = stream[j]
        if e[0] != "slot":
            continue
        key = e[1], e[3]
        if e[2] in WRITES:
            until[j] = last.pop(key, -1)
        else:
            last.setdefault(key, j)
    return until


def inspect(item, stream, until):
    _driver, table, cell, pc, label, depth, count = map(int, item["begin"])
    addr, top, _after, n, level, size = map(int, item["end"])
    start, stop = item["begin_at"], item["end_at"]
    narrow, wide, mask, _, sends, before = item["gate"]
    counts = Counter()
    kinds = set()
    sites = set()
    log = []
    access = []
    for j in range(start, stop):
        op, *x = stream[j]
        if op == "slot":
            t, act, i, kind, width, file, line = x
            here = int(t) == table
            local = here and cell <= int(i) < top
            counts["foreign"] += int(not here)
            where = "new" if local else "old"
            if act in WRITES:
                counts[act] += 1
                counts["outer_write"] += int(not local)
                counts["used"] += int(until[j] >= 0)
                counts["later"] += int(until[j] >= stop)
                kinds.add(kind + "." + width)
                sites.add(file + "@" + line)
            else:
                counts["mut"] += int(act == "get_mut")
                counts[where + "_read"] += 1
                counts["absent"] += int(kind == "absent")
            access.append(
                (
                    act,
                    where,
                    int(i) - cell if local else int(i),
                    kind,
                    width,
                    file,
                    line,
                )
            )
        elif op == "label":
            action, i, at = x
            counts["joins"] += int(action == "join")
            counts["patches"] += int(action == "patch")
            if i == "-":
                log.append((op, action))
                continue
            rel = int(i) - (pc if action == "patch" else label)
            if rel < 0:
                counts["out_label"] += 1
            log.append((op, action, rel, int(at) - pc))
        elif op == "boundary":
            how, i, at, k, d = x
            counts[how] += 1
            dest = int(i) - label
            if how in OPERATIONS:
                counts["outside"] += int(dest < 0)
            log.append((op, how, dest, int(at) - pc, int(k) - cell, int(d) - depth))
        elif op == "resolve":
            i, at, end, begin, first, value = map(int, x)
            log.append(
                (
                    op,
                    i - label,
                    at - pc,
                    end - pc,
                    begin - pc,
                    first - cell,
                    value - cell,
                )
            )
            counts["resolved"] += 1
    counts["moved"] = int(addr != table)
    counts["unbalanced"] = int(level != depth)
    counts["unexplained"] = int(size - count != counts["insert"])
    props = {
        "narrow": narrow,
        "wide": wide,
        "mask": int(mask),
        "pending": int(sends) - int(before),
        "labels": n - label,
        "added": size - count,
        "kinds": "|".join(sorted(kinds)) or "-",
        "sites": "|".join(sorted(sites)) or "-",
    }
    for k in (
        "enter",
        "quiet",
        "offers",
        "result",
        "query",
        "outside",
        "mixed",
        "resolved",
        "unbalanced",
        "out_label",
        "joins",
        "patches",
        "insert",
        "overwrite",
        "mut",
        "later",
        "used",
        "new_read",
        "old_read",
        "absent",
        "outer_write",
        "foreign",
        "moved",
        "unexplained",
    ):
        props[k] = counts[k]
    return props, log, access


def summary(p):
    with (p / "raw.log").open("w") as raw:
        blocks = load(p / "details.log", raw)
    groups = defaultdict(Counter)
    activities = defaultdict(Counter)
    frames = defaultdict(Counter)
    direct = []
    data = {
        k: list(v) for k, v in groupby(records(p), lambda r: (r["phase"], r["file"]))
    }
    assert len(blocks) == 86
    for key in sorted(blocks):
        phase, _file = key
        block = data.pop(key, [])
        list(detail(block))
        stream, spans = blocks.pop(key)
        assert len(spans) == len(block)
        until = tally(stream)
        for j, e in enumerate(stream):
            if e[0] == "slot":
                _, _t, act, i, kind, width, path, line = e
                activities[phase, act, kind, width, path, line].update(
                    ops=1, observed=int(until.get(j, -1) >= 0)
                )
            if e[0] == "frame":
                _, act, k, rc = e
                frames[phase, act, int(rc) > 1].update(ops=1, depth=int(k))
        history = {}
        for r in block:
            i = r["i"]
            x = spans[i]
            if r["route"] in ("dag", "reuse"):
                continue
            a, log, access = inspect(x, stream, until)
            history[i] = (a, log, access)
            tape = dict(zip(SK, x["scratch"], strict=True))
            assert int(tape["prior"]) == r["prior"]
            if not r["prior"]:
                same = table = "cold"
            else:
                prev, old, before = history[r["prior"]]
                if log != old:
                    same = "events"
                elif (
                    a["unbalanced"]
                    or prev["unbalanced"]
                    or a["outside"]
                    or prev["outside"]
                ):
                    same = "outer"
                elif a["narrow"] == prev["narrow"] == "ok":
                    same = "strict"
                elif a["wide"] == prev["wide"] == "ok":
                    same = "wide"
                else:
                    same = "blocked"
                if access != before:
                    table = "different"
                elif any(
                    z[k]
                    for z in (a, prev)
                    for k in (
                        "mut",
                        "foreign",
                        "moved",
                        "outer_write",
                        "overwrite",
                        "unexplained",
                    )
                ):
                    table = "complex"
                elif not access:
                    table = "none"
                elif a["old_read"]:
                    table = "outer"
                elif a["later"] or prev["later"]:
                    table = "live"
                else:
                    table = "local"
            a["erasure"], a["repaired"] = compact(log)
            accepted = tape["status"] == "match"
            row = {
                k: r[k]
                for k in (
                    "phase",
                    "file",
                    "i",
                    "name",
                    "start",
                    "prior",
                    "size",
                    "work",
                    "expand",
                    "body_ns",
                    "risk",
                )
            }
            row.update(
                tape=tape["status"],
                writes=tape["writes"],
                control=same,
                table=table,
                **a,
            )
            if phase == 2 and (r["name"] in HOT or (accepted and a["enter"])):
                direct.append(row)
            group = r["name"] if r["name"] in HOT else "other"
            key = (
                phase,
                group,
                tape["status"],
                a["narrow"],
                a["wide"],
                same,
                table,
                a["mask"],
            )
            groups[key].update(
                bodies=1, ns=r["expand"], quiet=a["quiet"], later=a["later"]
            )
    assert not data and not blocks

    def emit(name, counter, keys, values):
        write(
            p / name,
            keys + values,
            (dict(zip(keys, k, strict=True)) | s for k, s in sorted(counter.items())),
        )

    emit(
        "regions.csv",
        groups,
        ["phase", "name", "tape", "strict", "wide", "control", "table", "mask"],
        ["bodies", "ns", "quiet", "later"],
    )
    emit(
        "access.csv",
        activities,
        ["phase", "op", "kind", "width", "path", "line"],
        ["ops", "observed"],
    )
    emit("frames.csv", frames, ["phase", "op", "shared"], ["ops", "depth"])
    write(p / "calls.csv", list(direct[0]), direct)


def controls(p):
    blocks = load(p / "events.details")
    tests = (p / "base.focus").read_text().splitlines()
    assert len(blocks) == len(tests)
    rows = []
    for (_, file), (stream, spans) in sorted(blocks.items()):
        if file < 36:
            continue
        c = Counter(e[1] for e in stream if e[0] == "boundary")
        points = []
        for e in stream:
            if e[0] == "boundary" and e[1] in OPERATIONS:
                points.append(e[1] + "@" + e[2])
        traces = [
            inspect(s, stream, tally(stream))[0] for s in spans.values() if "gate" in s
        ]
        row = {
            "name": tests[file].split(".yu ")[0],
            "calls": len(traces),
            "outside": sum(int(r["outside"] > 0) for r in traces),
            "queries": "|".join(points) or "-",
        }
        for k in [
            "enter",
            "quiet",
            "result",
            "offers",
            "query",
            "or",
            "and",
            "finish",
            "mixed",
        ]:
            row[k] = c[k]
        rows.append(row)
    write(p / "controls.csv", list(rows[0]), rows)


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    summary(folder)
    controls(folder)
