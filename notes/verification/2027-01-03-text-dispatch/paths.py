"""Expand each consumed prefix, checking operands, dispatch order and taken guards."""
import csv
from hashlib import sha256
from pathlib import Path
import struct
import sys

root = Path(sys.argv[1])
out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow("case dispatch sites keys batches tests implicit separate_guard whole edges pc_sha256 edge_sha256 pdf_sha256".split())
for case in ("math", "paper"):
    def data(side, ext):
        return (root / f"trace-{side}" / f"{case}.{ext}").read_bytes()

    for suffix in ("out", "pdf", "edges"):
        assert data("old", suffix) == data("new", suffix)
    before, after = [data(side,"trace").decode().splitlines() for side in ("old", "new")]
    assert before[0] == after[0] == f"session {len(before)-1}"
    before, after = before[1:], after[1:]
    sites = {}
    for i, (a,b) in enumerate(zip(before, after, strict=True)):
        if a == b:
            continue
        n, typ, dest, src, *keys = b.split()
        assert typ == "Literals" and len(keys) >= 2
        assert a == f"{n} Binary {dest} TextEq {src} {keys[0]}"
        for j, key in enumerate(keys[1:],1):
            prev, at = int(dest[1:]) + 3*(j-1), i + 4*j
            def code(delta):
                return before[at+delta].split(" ",1)[1]
            assert code(-3) == f"Assign r{prev+1} r{prev} true false"
            assert code(-2).startswith(f"Unless r{prev+1} ")
            assert code(-1) == f"Binary r{prev+2} TextEq {src} {key}"
            assert code(0) == f"Assign r{prev+3} r{prev+1} true r{prev+2}"
        sites[i] = len(keys)
    control = data("old","pc")
    dispatch = batches = implicit = whole = separate = 0
    mask = 2**28 - 1
    for (a,), (b,) in zip(struct.iter_unpack("<I",control),
                          struct.iter_unpack("<I",data("new","pc")), strict=True):
        assert a == b & (mask | 1<<31)
        dispatch += int(a < 1<<31)
        pc = b & mask
        if b & 1<<30:
            assert pc in sites
            head = pc
            batches += 1
        if b & 1<<29:
            assert 0 < pc-head <= 4*(sites[head]-1) and (pc-head)%4 != 2
            implicit += 1
            if (pc-head)%4 == 0 and pc+1 < len(before):
                dest = before[pc].split()[2]
                if before[pc+1].split()[1:3] == ["Unless",dest]:
                    separate += 1
        if b & 1<<28:
            assert before[pc].endswith(" Other")
            whole += 1
    assert implicit % 3 == 0
    out.writerow([case,dispatch,len(sites),sum(sites.values()),batches,batches+implicit//3,
                  implicit,separate,whole,len(data("old","edges"))//24,
                  *(sha256(data("old",key)).hexdigest() for key in ("pc","edges","pdf"))])
