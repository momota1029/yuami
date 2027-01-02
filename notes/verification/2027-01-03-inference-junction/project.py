"""Execute the allocation, leave and close projection of a local trace."""


def compact(log):
    labels = [e[1:] for e in log if e[0] == "label"]
    quiet = {e[2] for e in log if e[:2] == ("boundary", "quiet")}
    if not quiet:
        return "none", 0
    if any(
        e[0] == "boundary"
        and e[1] in ("or", "and", "finish", "query")
        and e[2] in quiet
        for e in log
    ):
        return "target", 0
    if any(len(data) != 3 for data in labels):
        return "blocked", 0
    events = [(kind, i, pc) for kind, i, pc in labels if kind != "patch"]
    for kind, i, _ in events:
        if i in quiet and kind not in ("open", "close"):
            return "used", 0
    mapped = {}
    for kind, i, _ in events:
        if kind == "open" and i not in quiet:
            mapped[i] = len(mapped)
    original = [e for e in events if e[0] in ("open", "close", "leave")]
    if any(i not in mapped and i not in quiet for _, i, _ in original):
        return "outer", 0
    reduced = [(kind, mapped[i], pc) for kind, i, pc in original if i not in quiet]

    def run(xs):
        regions = []
        patches = []
        for kind, i, pc in xs:
            if kind == "open":
                if i != len(regions):
                    return
                regions.append([])
            elif not 0 <= i < len(regions) or regions[i] is None:
                return
            elif kind == "leave":
                regions[i].append(pc)
            else:
                patches.extend((p, pc) for p in regions[i])
                regions[i] = None
        if any(r is not None for r in regions):
            return
        return regions, patches

    before = run(original)
    after = run(reduced)
    if not before or not after:
        return "incomplete", 0
    if len(before[0]) != len(after[0]) + len(quiet):
        return "missing", 0
    assert before[1] == after[1]
    return "same", len(before[1])
