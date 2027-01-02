"""Run compare.py WORKDIR TRIALS before after. Trial 0 warms each worker once."""
from contextlib import ExitStack
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns


TAGS = ["mtr", "sectional", "表", "mrow", "行", "mtd", "λ", "cafe\u0301",
        "注", "mrow!", "grid", "section", "表題", "café", "?", "列"]


def disjunction():
    total = 0
    for i in range(256):
        for j in range(16):
            tag = TAGS[j]
            hit = (tag == "mrow" or tag == "section" or tag == "mtd" or tag == "mtr"
                   or tag == "grid" or tag == "表" or tag == "行" or tag == "列"
                   or tag == "λ" or tag == "café")
            if hit:
                total += j + 1
    return total


def pattern():
    total = 0
    for i in range(256):
        for j in range(16):
            tag = TAGS[j]
            match tag:
                case "mrow" | "section" | "mtd" | "mtr" | "grid" | "表" | "行" | "列" | "λ" | "café":
                    hit = True
                case _:
                    hit = False
            if hit:
                total += j + 1
    return total


if sys.argv[1] == "python":
    run = {"disjunction": disjunction, "pattern": pattern}[sys.argv[2]]
    print("ready python", flush=True)
    for _ in sys.stdin:
        start = perf_counter_ns()
        result = run()
        print(perf_counter_ns() - start, result, flush=True)
    sys.exit(0)


node = r"""
const input = require('node:readline').createInterface({input: process.stdin});
const tags = JSON.parse(process.argv[2]);
function disjunction() {
    let total = 0;
    for (let i = 0; i < 256; ++i) {
        for (let j = 0; j < 16; ++j) {
            const tag = tags[j];
            const hit = tag === "mrow" || tag === "section" || tag === "mtd" || tag === "mtr"
                || tag === "grid" || tag === "表" || tag === "行" || tag === "列"
                || tag === "λ" || tag === "café";
            if (hit) total += j + 1;
        }
    }
    return total;
}
function pattern() {
    let total = 0;
    for (let i = 0; i < 256; ++i) {
        for (let j = 0; j < 16; ++j) {
            const tag = tags[j];
            let hit;
            switch (tag) {
                case "mrow": case "section": case "mtd": case "mtr": case "grid":
                case "表": case "行": case "列": case "λ": case "café":
                    hit = true;
                    break;
                default:
                    hit = false;
            }
            if (hit) total += j + 1;
        }
    }
    return total;
}
const run = {disjunction, pattern}[process.argv[1]];
console.log("ready node");
input.on("line", () => {
    const t = process.hrtime.bigint();
    const result = run();
    console.log((process.hrtime.bigint() - t).toString(), result);
});
"""

d = Path(sys.argv[1]).resolve()
trials = int(sys.argv[2])
versions = sys.argv[3:]
here = Path(__file__).resolve().parent
os.environ.update(YUAMI_CACHE="off", YULANG_CACHE="off")
os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})

# Hit positions are one-based. Script also returns unit for close, for and say.
answer = 256 * sum([1, 3, 4, 5, 6, 7, 11, 12, 14, 16])
data = json.dumps([list(f"{answer}\n".encode()), ["()"] * 3, []], separators=(",", ":")).encode()
digest = sha256(len(data).to_bytes(8, "little") + data).hexdigest()

w = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
w.writerow("case trial version engine ns answer check".split())
for name in ("disjunction", "pattern"):
    commands = {v: [d / ("worker-" + v), here / (name + ".yu")] for v in versions}
    commands["python"] = [sys.executable, "-B", __file__, "python", name]
    commands["node"] = ["node", "-e", node, name, json.dumps(TAGS)]
    with ExitStack() as stack:
        workers = {}
        for v, cmd in commands.items():
            p = stack.enter_context(subprocess.Popen(
                cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True))
            engine = "script" if v in versions else v
            ready = p.stdout.readline().split()
            if ready != ["ready", engine]:
                raise RuntimeError((name, v, ready))
            workers[v] = (p, engine)
        for trial in range(trials + 1):
            order = list(workers)
            if trial % 2:
                order.reverse()
            for v in order:
                p, engine = workers[v]
                print(1, file=p.stdin, flush=True)
                ns, result = p.stdout.readline().split()
                expected = digest if engine == "script" else str(answer)
                if result != expected:
                    raise ValueError((name, trial, v, result, expected))
                w.writerow([name, trial, v, engine, int(ns), answer, "ok"])
                sys.stdout.flush()
    for p, _ in workers.values():
        if p.returncode:
            raise subprocess.CalledProcessError(p.returncode, p.args)
