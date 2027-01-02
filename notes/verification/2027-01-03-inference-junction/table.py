"""Observe slot accesses to Effects.closures in a disposable archive."""

import re
import shutil
import sys
from collections import Counter
from pathlib import Path

root = Path(sys.argv[1]).resolve(strict=True)
assert not any((d / ".git").exists() for d in (root, *root.parents))
script = root / "crates/yu-core/src/effect/nominal/syntax/script"
effects = script / "effects.rs"
src = effects.read_text()
old = "    closures: HashMap<usize, Rc<[escape::Alternative]>>,"
assert src.count(old) == 1
assert src.count("mod escape;") == 1
src = src.replace(old, "    closures: table::Table,")
# Append the module declaration to keep line numbers of accesses in effects.rs.
for path in [effects, *(script / "effects").rglob("*.rs")]:
    text = path.read_text()
    uses = re.findall(r"\.closures\b\s*(?:\.\s*(\w+)|(\[))", text)
    assert len(uses) == len(re.findall(r"\.closures\b", text)), path
    calls = Counter(method or bracket for method, bracket in uses)
    # len is read only by the prior experiment's count snapshot.
    assert set(calls) <= {
        "get",
        "get_mut",
        "[",
        "insert",
        "extend",
        "contains_key",
        "len",
    }, (path, calls)

shutil.copyfile(Path(__file__).with_suffix(".rs"), script / "effects/table.rs")
effects.write_text(src + "\nmod table;\n")
