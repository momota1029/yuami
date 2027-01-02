// Intern only the observable, ordered encoded contents. Top-level tags
// are compared with Eq. Unsupported values never produce an equality key.
thread_local! {
    static BODIES:RefCell<Vec<(Option<Tag>,Vec<Atom>)>>=RefCell::default();
}
pub(super) fn alternative(tag: usize, other: &[usize], v: &Data) {
    let mut xs = Vec::new();
    let mut enc = Encode { out: &mut xs };
    let (key, result) = match v {
        Data::Symbol(label, body) => {
            enc.bit(body.is_some());
            (
                Some(label.clone()),
                body.as_deref().map_or(Ok(()), |x| enc.data(x, &mut 512)),
            )
        }
        _ => (None, enc.data(v, &mut 512)),
    };
    let k = if result.is_err() {
        0
    } else {
        BODIES.with_borrow_mut(|pool| {
            let pair = (key, xs);
            if let Some(i) = pool.iter().position(|x| x == &pair) {
                i + 1
            } else if pool.len() >= 4096 {
                0
            } else {
                pool.push(pair);
                pool.len()
            }
        })
    };
    let rest = other
        .iter()
        .map(usize::to_string)
        .collect::<Vec<_>>()
        .join(",");
    eprintln!("arm {tag} {k} -{rest}");
}
