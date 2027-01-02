"""Try copying a shared visibility stack and appending in one allocation."""

import re
import sys
from pathlib import Path

root = Path(sys.argv[1]).resolve(strict=True)
assert not any((p / ".git").exists() for p in (root, *root.parents))
source = root / "crates/yu-core/src/effect/nominal/syntax/script/effects/callback.rs"
text = source.read_text()
point = "impl<T: Clone> SharedStack<T> {"
assert text.count(point) == 1
text = text.replace(
    point,
    point
    + """
    // A freshly cloned Vec may have no room for the delimiter. Copy
    // the prefix directly into the final buffer when it is shared.
    fn push(&mut self, x: T) {
        let current = self.0.get_or_insert_with(Default::default);
        if let Some(stack) = Rc::get_mut(current) {
            stack.push(x);
            return;
        }
        let mut stack = Vec::with_capacity(current.len() + 1);
        stack.extend_from_slice(current);
        stack.push(x);
        *current = Rc::new(stack);
    }
""",
)
text, n = re.subn(r"(\.(?:frames|guards))\s*\.edit\(\)\s*\.push\(", r"\1.push(", text)
assert n == 8, n
source.write_text(text)
