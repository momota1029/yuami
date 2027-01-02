"""Compare the repeat after all correctness checks with the first series."""
import csv
from pathlib import Path
from statistics import median
import sys

root = Path(sys.argv[1])


def load(name):
    with (root / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def report(data, engines, metric, case, n, stride):
    times = {}
    for version in engines:
        rows = [r for r in data if r["case"] == case and r["version"] == version]
        assert [int(r["trial"]) for r in rows] == list(range(n))
        times[version] = [int(r[metric]) / int(r.get("calls",1)) / 1e6
                          for i,r in enumerate(rows) if i % stride]
    rates = [100*(1-y/x) for x,y in zip(times["before"], times["after"], strict=True)]
    print(case, metric, len(rates), *(f"{v} {median(xs):.5f} [{min(xs):.5f}, {max(xs):.5f}]"
                                      for v,xs in times.items()),
          f"{median(rates):+.2f}%",sum(r>0 for r in rates),"wins")


yu = ["before","after"]
for case in ["paper","math"]:
    fresh = load("last")
    wanted, = {r["pdf_sha256"] for r in load("wall") if r["case"] == case and r["version"] in yu}
    for row in fresh:
        if row["case"] == case and row["version"] in yu:
            assert row["cache_bytes"] == "0" and row["pdf_sha256"] == wanted
    digest, = {r["digest"] for r in load("from-before") if r["case"] == case}
    workers = []
    for start in yu:
        for row in load("last-"+start):
            if row["case"] == case:
                assert row["digest"] == digest
                row["trial"] = int(row["trial"]) + 33 * (start == "after")
                workers.append(row)
    for metric in ("wall_ns","cpu_ns"):
        report(fresh, yu+["typst"], metric, case, 17, 17)
        report(workers, yu, metric, case, 66, 33)
for case in ["tiers","rows"]:
    report(load("tables-last"), yu+["python","node"], "ns", case, 130, 65)
