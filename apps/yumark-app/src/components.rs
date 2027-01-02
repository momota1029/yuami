//! YC1 wraps the usual screen packet. Its state consists of triples in
//! (kind, id) order, including components absent from the current screen.
use crate::Frame;

pub(super) fn validate(state: &[String]) -> Result<(), String> {
    let mut slots = state.chunks_exact(3);
    let mut previous = None;
    for entry in &mut slots {
        let key = (&entry[0], &entry[1]);
        if key.0.is_empty() || key.1.is_empty() || previous.is_some_and(|old| old >= key) {
            return Err("expected distinct component keys in order".into());
        }
        previous = Some(key);
    }
    if !slots.remainder().is_empty() {
        return Err("incomplete component state".into());
    }
    Ok(())
}

impl Frame {
    pub(super) fn preserves(&self, old: &Frame) -> bool {
        self.components == old.components && self.preserves_state(&old.state)
    }

    // A new control can first appear on a redraw or reload. Only insertion
    // is allowed then. Every prior key must keep its exact saved value.
    pub(super) fn preserves_state(&self, old: &[String]) -> bool {
        if self.state == old {
            return true;
        }
        if !self.components || !old.len().is_multiple_of(3) {
            return false;
        }
        let mut slots = self.state.chunks_exact(3);
        old.chunks_exact(3)
            .all(|entry| slots.any(|new| new == entry))
    }
}
