"""One-step forecasts on a trace of full checks, never skipping children."""

import sys
from collections import defaultdict
from pathlib import Path

import observe
import relate
from collect import write
from visits import joined


def shared(stream):
    tables = {}
    drivers = {}
    for e in stream:
        if e[0] == "begin":
            yield (
                e[0],
                e[1],
                drivers.setdefault(e[2], len(drivers)),
                tables.setdefault(e[3], len(tables)),
                *e[4:],
            )
        if e[0] == "end":
            yield (e[0], e[1], tables.setdefault(e[2], len(tables)), *e[3:])
        if e[0] == "slot":
            yield (e[0], tables.setdefault(e[1], len(tables)), *e[2:])
        if e[0] in ("boundary", "resolve", "label"):
            yield e


def previous_ok(x, a, meta):
    # Only consult the completed call. No lookahead for subsequent reads.
    return (
        x["region"][1] == "ok"
        and meta["status"] == "ok"
        and meta["projected"] == "same"
        and meta["bodies"] in ("none", "encoded")
        and a["enter"] == a["quiet"] > 0
        and a["mask"] in (0, 2)
        and not any(
            a[k]
            for k in (
                "pending",
                "outside",
                "mixed",
                "unbalanced",
                "out_label",
                "mut",
                "foreign",
                "moved",
                "outer_write",
                "overwrite",
                "unexplained",
                "old_read",
            )
        )
    )


def check_tail(stream, item):
    events = stream[item["begin_at"] : item["end_at"]]
    end = int(item["end"][2])
    beyond = [
        e for e in events if e[0] == "label" and e[-1] != "-" and int(e[-1]) > end
    ]
    a, b, t = str(end - 1), str(end), str(end + 1)
    assert beyond == [("label", "patch", a, t), ("label", "patch", b, t)]
    assert events[-4:-1] == [*beyond, ("branch", "cut", a, b, t)]


def contrast(spans, size, prior, i):
    # Post hoc only. Probe the first change in the preorder tree of calls.
    def token(start, offset):
        step = spans[start + offset]["visit"]
        parent = int(step[0]) - start if offset else 0
        return parent, step[1:7], step[7:10]

    for offset in range(min(size[prior], size[i])):
        pa, ka, ra = token(prior, offset)
        pb, kb, rb = token(i, offset)
        if (pa, ka) != (pb, kb):
            return "shape", offset
        if ra != rb:
            return ("route" if ra[1] != rb[1] else "decision"), offset
    if size[prior] != size[i]:
        return "length", min(size[prior], size[i])
    return "same", 0


def invalidations(stream, spans, size):
    # One increment per completed save / attempt to specialize. No
    # information from descendants of the current prediction is used.
    last = defaultdict(int)
    latest = 0
    result = {}

    def key(i):
        return spans[i]["begin"][0], spans[i]["visit"][1]

    for pos, e in enumerate(stream, 1):
        if e[0] == "end":
            i = int(e[1])
            visit = spans[i]["visit"]
            if visit[7] == "save" or visit[8] == "prepare":
                latest = last[key(i)] = pos
        if e[0] != "begin":
            continue
        i = int(e[1])
        prior = int(spans[i]["scratch"][0])
        if not prior:
            continue
        old = spans[prior]
        assert old["end_at"] < pos
        deps = {key(j) for j in range(prior, prior + size[prior])}
        assert all(
            spans[j]["end_at"] <= old["end_at"]
            for j in range(prior, prior + size[prior])
        )
        # Replaying the old interval would also forgo any of its own saves.
        own = any(
            spans[j]["visit"][7] == "save" or spans[j]["visit"][8] == "prepare"
            for j in range(prior, prior + size[prior])
        )
        result[i] = {
            "own": int(own),
            "any_save": int(latest > old["end_at"]),
            "dep_save": int(any(last[k] > old["end_at"] for k in deps)),
            "deps": len(deps),
        }
    return result


def forecast(p):
    old = relate.blocks(p / "details.log", 2)
    new = relate.blocks(p / "second.notes", 0)
    names = {(r["file"], r["i"]): r["name"] for r in joined(p) if r["phase"] == 2}
    rows = []
    for file, (stream, spans) in sorted(new.items()):
        first, _ = old[file]
        size = {i: 1 for i in spans}
        for i in sorted(spans, reverse=True):
            parent = int(spans[i]["visit"][0])
            if parent:
                size[parent] += size[i]
        assert list(shared(first)) == list(shared(stream))
        state = invalidations(stream, spans, size)
        until = observe.tally(stream)
        history = {}
        # All calls, not just the hot names or eventual matches.
        for i, item in sorted(spans.items()):
            if item["region"][1] == "existing":
                continue
            prior, answer, fixed, mapped, shifted, _, writes = item["scratch"]
            prior = int(prior)
            a, log, slots = observe.inspect(item, stream, until)
            meta, branch, contents = relate.inspect(stream, item)
            if answer == "match" and meta["status"] == "outside-pc":
                check_tail(stream, item)
            eligible = previous_ok(item, a, meta)
            obs = log, slots, branch, contents
            streak = 0
            # The entry plan supplies the previous ID and named writes.
            # A failed plan is a miss, even if knowable before expansion.
            if prior and writes == "-" and history[prior][0]:
                assert spans[prior]["end_at"] <= item["begin_at"]
                _, prev, n, *_ = history[prior]
                if answer != "match":
                    outcome = answer
                elif not eligible:
                    outcome = "not-local"
                elif obs != prev:
                    outcome = "trace"
                else:
                    outcome = "same"
                    streak = n + 1
                delta, offset = contrast(spans, size, prior, i)

                def sample(
                    start, delta=delta, offset=offset, size=size, spans=spans, file=file
                ):
                    if delta == "same" or offset >= size[start]:
                        return "-"
                    r = spans[start + offset]["visit"]
                    return "/".join((names[file, start + offset], r[8], r[11], r[12]))

                rows.append(
                    {
                        "file": file,
                        "i": i,
                        "name": names[file, i],
                        "prior": prior,
                        "previous": n,
                        "simple": int(history[prior][5]),
                        "insert": history[prior][3],
                        "read": history[prior][4],
                        "fixed": fixed,
                        "mapped": mapped,
                        "shifted": shifted,
                        "same_depth": int(item["begin"][5] == spans[prior]["begin"][5]),
                        "delta": delta,
                        "offset": offset,
                        "old": sample(prior),
                        "new": sample(i),
                        "size": size[i],
                        **state[i],
                        "outcome": outcome,
                        "later": a["later"] if streak else "-",
                    }
                )
            simple = (
                meta["retry"] == meta["binds"] == 1
                and a["new_read"] == 0
                and (
                    not a["insert"] or (a["insert"] == 1 and a["kinds"] == "symbol0.1")
                )
            )
            history[i] = eligible, obs, streak, a["insert"], a["used"], simple
    write(p / "forecast.csv", list(rows[0]), rows)


if __name__ == "__main__":
    forecast(Path(sys.argv[1]))
