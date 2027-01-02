"""Instrument a private source tree after the reads and table observers."""

import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve(strict=True)
assert not any((p / ".git").exists() for p in (root, *root.parents))
s = root / "crates/yu-core/src/effect/nominal/syntax/script"


def edit(file, a, b, n=1):
    f = s / file
    t = f.read_text()
    assert t.count(a) == n, (file, a, t.count(a))
    f.write_text(t.replace(a, b))


def append(file, t):
    with (s / file).open("a") as f:
        f.write("\n" + t + "\n")


append(
    "effects.rs",
    """impl Effects {
    pub(super) fn table_pos(&self)->usize { std::ptr::from_ref(&self.closures) as usize }
}""",
)
append(
    "relocate.rs",
    """
thread_local! {
    static WATCH:bool = std::env::var("YU_EXPAND").as_deref()==Ok("events");
    static ADDRESSES:RefCell<HashMap<usize,usize>>=RefCell::default();
}
pub(super) fn watch()->bool {WATCH.with(|v|*v)}
fn table(addr:usize)->usize {
    ADDRESSES.with_borrow_mut(|t|{let next=t.len()+1;*t.entry(addr).or_insert(next)})
}
pub(super) fn touch(op:&'static str, slot:usize, kind:&'static str, n:usize, file:&'static str, line:u32, addr:usize) {
    if watch(){ eprintln!("slot {} {op} {slot} {kind} {n} {file} {line}", table(addr)); }
}
pub(super) fn point(d:&Driver<'_>,op:&str,id:usize){
    if watch(){
        eprintln!("boundary {op} {id} {} {} {}",d.steps.len(),d.cells.len(),d.conditions.len());
    }
}
""",
)
a = "relocate/audit.rs"
edit(
    a,
    "let key = super::LOG.with_borrow(|h| h.stack.last().unwrap().0);",
    """let key = super::LOG.with_borrow(|h| h.stack.last().unwrap().0);
    eprintln!("begin {id} {} {} {} {} {} {} {}",
        key.0,table(d.effects.table_pos()),d.cells.len(),d.steps.len(),d.labels.len(),d.conditions.len(),d.effects.label_side()[1]);""",
)
edit(
    a,
    "        let b = &t.begin;\n        let old = s.prior.as_ref();",
    """        let b = &t.begin;\n        let old = s.prior.as_ref();
        eprintln!("end {} {} {} {} {} {} {}", t.id, table(d.effects.table_pos()), d.cells.len(),
        d.steps.len(),d.labels.len(),d.conditions.len(),d.effects.label_side()[1]);""",
)
edit(
    a,
    "            o.events.push((kind, id, pc))",
    """            eprintln!("label {kind} {id} {pc}");
            o.events.push((kind, id, pc))""",
)
edit(
    a,
    "            o.events.push((reason, usize::MAX, usize::MAX))",
    """            eprintln!("label {reason} - -");
            o.events.push((reason, usize::MAX, usize::MAX))""",
)
# Keep the original strict check. Independently try allowing forward
# branch patches and local joins, without inferring labels from the result.
suffix = "relocate/suffix.rs"
t = (s / suffix).read_text()
fun = t[t.index("pub(super) fn check(") :]
assert "if expected.pop_front()" in fun and 'return Err("nonunit")' in fun
append(
    suffix,
    fun.replace("fn check(", "fn permissive(")
    .replace(
        "if expected.pop_front() != Some((at, pc))",
        "if at >= pc || (!expected.is_empty() && expected.pop_front() != Some((at,pc)))",
    )
    .replace('return Err("nonunit")', "()"),
)
edit(
    a,
    "        let label = labels.as_ref()",
    """        let wide=if let Some((why, _, _)) = events.iter().find(|(_, id, _)| *id == usize::MAX) {
            Err(*why)
        } else {
            suffix::permissive(d,b,events)
        };
        let label = labels.as_ref()""",
)
edit(
    a,
    "        let captured = (|| {",
    """        let mut differences=0u32;
        for (k,(a,b)) in side.0.iter().chain(&side.1).zip(s.side.0.iter().chain(&s.side.1)).enumerate(){
            if a!=b {differences |= 1<<k;}
        }
        eprintln!("gate {} {label} {} {differences} {} {} {}",t.id,wide.err().unwrap_or("ok"),d.conditions.len(),d.effects.pending(),b.sends);
        let captured = (|| {""",
)
j = "junction.rs"
block = 'crate::effect::nominal::syntax::script::relocate::audit::block("junction");'
edit(
    j,
    block + "\n        let id = self.conditions[index].id;",
    """        let id=self.conditions[index].id;
        relocate::point(self,match action {Action::Finish=>"finish",Action::Offer(true)=>"or",Action::Offer(false)=>"and"},id);
        relocate::audit::block("operation");""",
)
edit(
    j,
    block + "\n            self.labels[id].closed = true;",
    """            if boundary.offers.is_empty(){
                relocate::audit::record("close",id,self.steps.len());
            }else{relocate::audit::block("offers")}
            self.labels[id].closed = true;""",
)
edit(
    j,
    "        let outer = env.condition.replace(id);",
    """        relocate::point(self,"enter",id);
        let outer = env.condition.replace(id);""",
)
edit(
    j,
    "        let value = run(self, env)?;",
    """        let value = run(self, env)?;
        relocate::point(self,"pop",id);""",
)
edit(
    j,
    "        let result = if self.labels[id].result.is_some() {",
    """        relocate::point(self, if self.labels[id].result.is_some() {"result"}
            else if !boundary.offers.is_empty() {"offers"} else {"quiet"}, id);
        let result = if self.labels[id].result.is_some() {""",
)
edit(
    j,
    "            *target = end;",
    """            *target = end;
            if relocate::watch(){eprintln!("resolve {id} {offer} {end} {start} {first} {value}")}""",
)
edit(
    j,
    "            let v =\n                self.library_condition",
    """            relocate::point(self, "mixed", 0);
            let v =
                self.library_condition""",
)
edit(
    j,
    "let start = self.conditions[index].start;",
    """let start = self.conditions[index].start;
        relocate::point(self, "query", self.conditions[index].id);""",
)
cb = "effects/callback.rs"
for method in ("enter_condition", "leave_condition", "push", "pop"):
    anchor = '::audit::visible("' + method + '", false);'
    edit(
        cb,
        anchor,
        anchor
        + """
        if super::super::relocate::watch(){
            let count=self.frames.0.as_ref().map_or(0,Rc::strong_count);
            eprintln!("frame """
        + method
        + """ {} {count}", self.frames.len());
        }""",
    )
