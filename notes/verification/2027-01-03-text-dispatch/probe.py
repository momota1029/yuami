"""Record prepared targets without altering the optimized CLI."""
from pathlib import Path
from runpy import run_path
import sys

guard = Path(__file__).resolve().parents[1] / "2027-01-02-vm-guard"
run_path(str(guard / "probe.py"))
root = Path(sys.argv[1]) / "crates/yu-core/src/recursive/branch"
vm = root / "vm.rs"
if "Step::Literals(ref plan)" not in vm.read_text():
    sys.exit(0)


def update(path, *pairs):
    s = path.read_text()
    for old, new in pairs:
        assert s.count(old) == 1, (old, s.count(old))
        s = s.replace(old, new)
    path.write_text(s)


update(vm,
       ("assert!(end < 1 << 31);", "assert!(end < 1 << 28); let mut folded = None;"),
       ("let bit = text.as_ref() == token;", """let bit = text.as_ref() == token;
                        assert_eq!(bit, rule.run(text, mode).fields.is_some());
                        *order.last_mut()? |= 1 << 28;"""),
       ("order.push(pc as u32);\n                hits[pc] += 1;", """if let Some(expected) = folded.take() {
                    assert_eq!(pc,expected);
                    assert!(matches!(step, Step::Unless{..}));
                } else {
                    order.push(pc as u32);
                    hits[pc] += 1;
                }"""),
       ("pc += width - 1;", """let start = pc - 1;
                                *order.last_mut()? |= 1 << 30;
                                for i in 0..(width - 1) / 4 {
                                    for offset in [1,3,4] {
                                        let j = start + 4*i + offset;
                                        hits[j] += 1;
                                        order.push(j as u32 | (1<<29));
                                    }
                                }
                                pc += width - 1;
                                // The old Stored::next_jump accounts for a following
                                // guard on the last result with no separate dispatch.
                                let last = plan.first as usize + (width - 1) / 4 * 3;
                                if matches!(steps.get(pc), Some(Step::Unless{test,..}) if *test == last) {
                                    folded = Some(pc);
                                }"""))
update(root / "vm/select.rs",
       ('Step::Unless{test,target} => writeln!', '''Step::Literals(p) => writeln!(log, "Literals r{} r{} {}", p.first, p.input,
                p.keys.iter().map(|k| text(&k.bytes[..k.len as usize])).collect::<Vec<_>>().join(" ")),
            Step::Unless{test,target} => writeln!'''))
update(root / "vm/select/literals.rs",
       ("    input: u32,", "    pub(super) input: u32,"),
       ("    keys: Box<[Key]>,", "    pub(super) keys: Box<[Key]>,"),
       ("struct Key {", "pub(super) struct Key {"),
       ("    len: u8,", "    pub(super) len: u8,"),
       ("    bytes: [u8; INLINE_BYTES],", "    pub(super) bytes: [u8; INLINE_BYTES],"))
