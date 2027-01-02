"""Distinguish retries, discarded branch pairs, and packed alternative bodies."""

import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve(strict=True)
assert not any((p / ".git").exists() for p in (root, *root.parents))
s = root / "crates/yu-core/src/effect/nominal/syntax/script"


def change(file, x, y):
    p = s / file
    text = p.read_text()
    assert text.count(x) == 1, x
    p.write_text(text.replace(x, y))


def append(file, y):
    with (s / file).open("a") as f:
        f.write("\n" + y + "\n")


# Add side observations. The first observer is still run unchanged.
change(
    "control.rs",
    "        if let Some(arm) = &plan.unit {",
    """        if let Some(arm) = &plan.unit {
            if relocate::watch(){eprintln!("branch bind {}",self.steps.len())}""",
)
change(
    "control.rs",
    "                self.steps.truncate(test);",
    """                if relocate::watch(){eprintln!("branch cut {test} {skip} {target}")}
                self.steps.truncate(test);""",
)
change(
    "expression.rs",
    "                self.steps.push(Step::Jump(*target));",
    """                if relocate::watch(){eprintln!("branch retry {} {}",self.steps.len(),*target)}
                self.steps.push(Step::Jump(*target));""",
)
change(
    "relocate/audit.rs",
    "        let wide=if let Some",
    """        let result=suffix::refined(d,b,events);
        eprintln!("refined {} {}", t.id,result.err().unwrap_or("ok"));
        let wide=if let Some""",
)
# Scan final instructions. A separate ordered log will check the scope of
# every retry and validate which branch patches were removed in a cut.
sf = "relocate/suffix.rs"
txt = (s / sf).read_text()
fn = txt[txt.index("pub(super) fn permissive(") :]
fn = fn.replace("fn permissive(", "fn refined(")
fn = fn.replace(
    '        if op == "blocked" {',
    """        if op=="retry" {continue}
        if id==usize::MAX{return Err(op)}
        if op == "blocked" {""",
)
fn = fn.replace(
    '                _ => return Err("changed-patch"),',
    """                _ if expected.is_empty() => {
                    eprintln!("obsolete {id} {}",b.pc+pc);
                }
                _ => return Err("changed-patch"),""",
)
assert "obsolete" in fn
append(sf, fn)
change(
    "effects/table.rs",
    "    super::super::relocate::touch(op, slot, kind, n, file, loc.line(), table);",
    """    super::super::relocate::touch(op, slot, kind, n, file, loc.line(), table);
    if super::super::relocate::watch() && let Some(xs)=arms {
        for arm in xs.iter(){
            super::super::relocate::alternative(arm.tag,&arm.other,&arm.body);
        }
    }""",
)
append("relocate.rs", Path(__file__).with_suffix(".rs").read_text())
# Check that the same instruction survives at the same PC at return.
a = "relocate/audit.rs"
change(a, "struct Observer {", "struct Observer {\n    retries:Vec<(usize,usize)>,")
change(a, "struct Start {", "struct Start {\n    attempt:usize,")
change(
    a,
    "        o.stack.push(Start {",
    "        o.stack.push(Start {\n            attempt:o.retries.len(),",
)
append(
    a,
    """pub(in super::super) fn retry(pc:usize,target:usize) {
    OBS.with_borrow_mut(|o|{
        if !o.stack.is_empty(){o.retries.push((pc,target))}
    })
}""",
)
change(
    "expression.rs",
    'eprintln!("branch retry {} {}",self.steps.len(),*target)',
    'relocate::audit::retry(self.steps.len(),*target); eprintln!("branch retry {} {}",self.steps.len(),*target)',
)
change(
    a,
    "let result=suffix::refined(d,b,events);",
    """let result=if o.retries[s.attempt..].iter().all(|&(at,to)| matches!(
            d.steps.get(at),Some(Step::Jump(t)) if *t==to)){
            suffix::refined(d,b,events)
        } else {Err("changed-retry")};""",
)
