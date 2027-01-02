"""Check the trace counts and time each input in both worker launch orders."""
import csv
from pathlib import Path
from statistics import median
import sys

root = Path(sys.argv[1])


def read(name, ext="csv"):
    with (root / (name + "." + ext)).open() as f:
        return list(csv.DictReader(f, delimiter="\t" if ext == "tsv" else ","))


# Six misses per round try all ten keys. The others match a distinct key.
tests = (6 * 10 + sum(range(1,11))) * 256
assert {r["case"]: tuple(int(r[k]) for k in ("batches","tests","whole"))
        for r in read("sites")} == {"pattern": (0,0,tests), "disjunction": (4096,tests,0)}
for r in read("paths"):
    assert int(r["implicit"]) == 3*(int(r["tests"])-int(r["batches"]))
    assert int(r["keys"]) >= 2*int(r["sites"]) > 0

for case in ("pattern","disjunction"):
    for first, end in (("before",3),("after",32),("last",64)):
        data = read("tags-"+first,"tsv")
        assert len(data) == (end+1)*8
        times = {}
        for v in ("before","after","python","node"):
            rows = [r for r in data if r["case"] == case and r["version"] == v]
            assert [int(r["trial"]) for r in rows] == list(range(end+1))
            assert all(r["answer"] == "20224" and r["check"] == "ok" for r in rows)
            assert all(r["engine"] == (v if v in ("python","node") else "script") for r in rows)
            times[v] = [int(r["ns"])/1e6 for r in rows[1:]]
        rates = [100*(1-y/x) for x,y in zip(times["before"],times["after"],strict=True)]
        print(case, end, "median (ms)", *(f"{v} {median(xs):.5f} [{min(xs):.5f}, {max(xs):.5f}]"
                                         for v,xs in times.items()))
        print(case, end, "paired (%)", round(median(rates),2), sum(r>0 for r in rates),
              "wins, orders", *(round(median(rates[i::2]),2) for i in (0,1)))
