//! Disposable probe for the type alternatives carried by an opaque slot.
//! Record a mutable borrow before the caller can change its contents.
use super::{Data, HashMap, Rc, escape::Alternative};
use std::ops::{Deref, Index};

type Arms = Rc<[Alternative]>;

#[derive(Default)]
pub(super) struct Table(HashMap<usize, Arms>);

impl Table {
    #[track_caller]
    pub(super) fn insert(&mut self, i: usize, arms: Arms) -> Option<Arms> {
        let op = if self.0.contains_key(&i) {
            "overwrite"
        } else {
            "insert"
        };
        record(std::ptr::from_ref(self) as usize, op, i, Some(&arms));
        self.0.insert(i, arms)
    }

    #[track_caller]
    pub(super) fn extend(&mut self, updates: Vec<(usize, Arms)>) {
        for (i, arms) in updates {
            self.insert(i, arms);
        }
    }

    #[track_caller]
    pub(super) fn get(&self, i: &usize) -> Option<&Arms> {
        let arms = self.0.get(i);
        record(std::ptr::from_ref(self) as usize, "get", *i, arms);
        arms
    }

    #[track_caller]
    pub(super) fn get_mut(&mut self, i: &usize) -> Option<&mut Arms> {
        let table = std::ptr::from_ref(self) as usize;
        let arms = self.0.get_mut(i);
        record(table, "get_mut", *i, arms.as_deref());
        arms
    }

    #[track_caller]
    pub(super) fn contains_key(&self, i: &usize) -> bool {
        let arms = self.0.get(i);
        record(std::ptr::from_ref(self) as usize, "contains", *i, arms);
        arms.is_some()
    }
}

impl Index<&usize> for Table {
    type Output = Arms;

    #[track_caller]
    fn index(&self, i: &usize) -> &Arms {
        let arms = &self.0[i];
        record(std::ptr::from_ref(self) as usize, "index", *i, Some(arms));
        arms
    }
}

// The older label observer reads the map length outside the access log.
// No mutable fallback. New mutation paths must choose a reporting policy.
impl Deref for Table {
    type Target = HashMap<usize, Arms>;

    fn deref(&self) -> &Self::Target {
        &self.0
    }
}

#[track_caller]
fn record(table: usize, op: &'static str, slot: usize, arms: Option<&Arms>) {
    let loc = std::panic::Location::caller();
    let file = loc.file().rsplit("/script/").next().unwrap();
    let (kind, n) = match arms {
        None => ("absent", 0),
        Some(xs) if xs.is_empty() => ("empty", 0),
        Some(xs) => {
            let first = shape(&xs[0].body);
            let same = xs[1..].iter().all(|x| shape(&x.body) == first);
            (if same { first } else { "mixed" }, xs.len())
        }
    };
    super::super::relocate::touch(op, slot, kind, n, file, loc.line(), table);
}

fn shape(body: &Data) -> &'static str {
    match body {
        Data::Tuple(xs) if xs.is_empty() => "unit",
        Data::Tuple(_) => "tuple",
        Data::Record(..) => "record",
        Data::Symbol(_, None) => "symbol0",
        Data::Symbol(..) => "symbol",
        Data::Scalar(..) => "scalar",
        Data::Inferred(..) => "inferred",
        Data::Variant(..) => "variant",
        Data::Choice(_) => "choice",
        Data::Closure(_) => "closure",
        Data::Callback(_) => "callback",
        Data::Lambda(..) => "lambda",
        Data::Function(_) => "function",
        Data::List(_) | Data::Segments(_) => "list",
        Data::Sequence(_) => "sequence",
        _ => "other",
    }
}
