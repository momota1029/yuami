//! The screen is the registry for delayed actions. Only their IDs cross
//! the host boundary. A normal button always has a nominal input tag.
use crate::{
    App, Frame, Pending,
    screen::{self, Node},
};
use serde_json::{Map, Value, json};

impl Node {
    pub(super) fn trigger_id(&self) -> Option<&str> {
        match self {
            Self::Button {
                id, action, args, ..
            } if action == "press" && args.is_empty() => Some(id),
            _ => None,
        }
    }
}

impl Frame {
    pub(super) fn press_keys(&self) -> impl Iterator<Item = &str> {
        screen::walk(&self.screen).filter_map(Node::trigger_id)
    }

    pub(super) fn press_schema(&self) -> Option<Value> {
        let keys: Vec<_> = self.press_keys().collect();
        (!keys.is_empty()).then(|| {
            json!({
                "name": "press",
                "description": "Press a trigger on the current screen by its ID.",
                "inputSchema": {
                    "type": "object",
                    "properties": {"key": {"type": "string", "enum": keys}},
                    "required": ["key"],
                    "additionalProperties": false
                }
            })
        })
    }
}

impl App {
    pub(super) fn prepare_press_call(
        &self,
        values: &Map<String, Value>,
    ) -> Result<Pending, String> {
        let key = values
            .get("key")
            .and_then(Value::as_str)
            .ok_or("press: expected str for key")?;
        if values.len() != 1 {
            return Err("press: unexpected input field".into());
        }
        if !self.frame.press_keys().any(|id| id == key) {
            return Err(format!("no trigger {key:?} on this screen"));
        }
        self.prepare_press(key)
    }

    // Both callers verified the ID against the installed screen. The
    // event pass may have drawn some controls before updating the state.
    pub(super) fn prepare_press(&self, key: &str) -> Result<Pending, String> {
        let mut next = self
            .program
            .run("@press", vec![key.to_owned()], &self.frame.state)?;
        if next.state != self.frame.state {
            let redraw = self.program.run("", Vec::new(), &next.state)?;
            if redraw.state != next.state {
                return Err("redraw would overwrite the updated state".into());
            }
            next = redraw;
        }
        self.pending(next, None)
    }
}
