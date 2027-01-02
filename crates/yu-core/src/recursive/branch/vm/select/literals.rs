//! A left-associated disjunction of comparisons against one stable cell.
//! Only consume the prefix up to the first hit. All gates in that prefix
//! fall through, so the original VM still takes every nonlocal jump.
use super::{
    Assignment, Binary, Choices, INLINE_BYTES, Image, Inputs, Op, Slot, Source, Step, Value,
};

#[derive(Clone, PartialEq, Eq)]
pub(crate) struct Literals {
    pub(in crate::recursive::branch::vm) first: u32,
    input: u32,
    keys: Box<[Key]>,
}

#[derive(Clone, Copy, PartialEq, Eq)]
struct Key {
    len: u8,
    bytes: [u8; INLINE_BYTES],
}

impl Literals {
    pub(super) fn prepare(steps: &mut [Step]) {
        let mut pc = 0;
        while pc < steps.len() {
            if let Step::Binary(head) = steps[pc]
                && let Some(plan) = Self::read(head, &steps[pc + 1..])
            {
                let width = plan.width();
                steps[pc] = Step::Literals(plan);
                pc += width;
            } else {
                pc += 1;
            }
        }
    }

    fn width(&self) -> usize {
        1 + 4 * (self.keys.len() - 1)
    }

    // The checked short instructions already guarantee private outputs,
    // an unmodified literal and an input strictly before the output.
    fn read(head: Binary, suffix: &[Step]) -> Option<Self> {
        let (input, first) = key(head)?;
        let mut keys = Vec::new();
        let mut prev = head.to;
        for group in suffix.chunks_exact(4) {
            let [
                Step::Assign(invert),
                Step::Unless { test, .. },
                Step::Binary(eq),
                Step::Assign(merge),
            ] = group
            else {
                break;
            };
            let Some((cell, candidate)) = key(*eq) else {
                break;
            };
            let Some(last) = prev.checked_add(3) else {
                break;
            };
            if cell != input
                || eq.to != prev + 2
                || *test != (prev + 1) as usize
                || *invert
                    != (Assignment {
                        to: prev + 1,
                        test: Some(prev),
                        sources: [Source::Bit(true), Source::Bit(false)],
                    })
                || *merge
                    != (Assignment {
                        to: last,
                        test: Some(prev + 1),
                        sources: [Source::Bit(true), Source::Cell(prev + 2)],
                    })
            {
                break;
            }
            if keys.is_empty() {
                keys.push(first);
            }
            keys.push(candidate);
            prev = last;
        }
        (!keys.is_empty()).then(|| Self {
            first: head.to,
            input,
            keys: keys.into_boxed_slice(),
        })
    }

    // All checks precede the first write. A shortened session, tagged
    // operand or edited image can still evaluate the original initializer.
    pub(in crate::recursive::branch::vm) fn execute(
        &self,
        image: &Image,
        cells: &mut [Slot],
        choices: &mut Choices,
        remaining: usize,
    ) -> Option<usize> {
        if self.width() > remaining || !image.bodies.binary_literals_intact() {
            return None;
        }
        let Value::Text(text) = Source::Cell(self.input).scalar(image, cells)? else {
            return None;
        };
        let found = self.keys.iter().position(|key| {
            text.len() == key.len as usize && text.as_bytes() == &key.bytes[..text.len()]
        });
        let last = found.unwrap_or(self.keys.len() - 1);
        let start = self.first as usize;
        let end = start + 1 + 3 * last;
        let dest = &mut choices.write_prefix(cells, start..end)?[start..];

        // Literal.or_exact. Each extra test reached has a true gate,
        // and the merge copies the result of that test.
        dest[0].write_bit(found == Some(0));
        for (i, triple) in dest[1..].chunks_exact_mut(3).enumerate() {
            let bit = found == Some(i + 1);
            triple[0].write_bit(true);
            triple[1].write_bit(bit);
            triple[2].write_bit(bit);
        }
        Some(1 + 4 * last)
    }

    #[cfg(test)]
    pub(super) fn replay(&self, suffix: &[Step]) -> Option<Binary> {
        let Key { len, bytes } = *self.keys.first()?;
        let head = Binary {
            to: self.first,
            inputs: Inputs::TextEq {
                left: self.input,
                len,
                bytes,
            },
            op: Op::TextEq,
        };
        let prefix = suffix.get(..self.width() - 1)?;
        (Self::read(head, prefix)? == *self).then_some(head)
    }
}

fn key(op: Binary) -> Option<(u32, Key)> {
    let Binary {
        inputs: Inputs::TextEq { left, len, bytes },
        op: Op::TextEq,
        ..
    } = op
    else {
        return None;
    };
    Some((left, Key { len, bytes }))
}
