use super::*;
use crate::recursive::branch::{Links, Tape, handlers::Kind};

fn program(last: &str) -> Program {
    let bit = |b| Expr::Literal(Value::Bit(b));
    let eq = |s: &str| {
        Expr::Binary(
            Op::TextEq,
            Box::new(Expr::Read(1)),
            Box::new(Expr::Literal(Value::Text(s.into()))),
        )
    };
    let branch = |i, y, n| Expr::Branch(Box::new(Expr::Read(i)), Box::new(y), Box::new(n));
    let mut bindings = vec![
        Expr::Literal(Value::Text("x".into())),
        eq("é"),
        branch(2, bit(false), bit(true)),
        eq("a\0"),
        branch(3, Expr::Read(4), bit(true)),
        branch(5, bit(false), bit(true)),
        eq(last),
        branch(6, Expr::Read(7), bit(true)),
        bit(true),
    ];
    bindings.extend((2..=8).map(Expr::Read));
    Program::prepare_script(
        vec![Function {
            bindings,
            body: bit(false),
        }],
        Links::default(),
        None,
    )
    .unwrap()
    .link()
    .unwrap()
}

fn private(i: usize) -> bool {
    i < 9
}

fn raw(p: &Program) -> Vec<Step> {
    let mut steps = vec![Step::Eval(0), Step::Eval(8)];
    // Pre-fill skipped comparisons so even an accidental extra write is visible.
    steps.extend((1..8).map(|to| Step::Set { to, from: 8 }));
    steps.extend([
        Step::Jump(10),
        Step::Eval(1),
        Step::Eval(2),
        Step::Unless {
            test: 2,
            target: 14,
        },
        Step::Eval(3),
        Step::Eval(4),
        Step::Eval(5),
        Step::Unless {
            test: 5,
            target: 18,
        },
        Step::Eval(6),
        Step::Eval(7),
    ]);
    steps.extend((9..16).map(Step::Eval));
    assert!(p.check_steps(&mut steps, |_| Kind::Scalar));
    steps
}

#[test]
fn every_entry_keeps_short_circuit_writes_and_observations() {
    for last in ["", "é", "e\u{301}", "雨雪風月ab"] {
        each_storage(program(last), |mut p| {
            let mut original = raw(&p);
            let mut tape = Tape::prepare(&p, original.clone(), private);
            assert!(matches!(tape.read()[10], Step::Literals(_)));
            for input in ["", "é", "e\u{301}", "a", "a\0", "雨雪風月ab", "other"] {
                assert!(p.rebind_text(0, &[input.into()]));
                for entry in 10..=19 {
                    tape.get_mut()[9] = Step::Jump(entry);
                    original[9] = Step::Jump(entry);
                    let observe = |steps: &[Step]| {
                        let mut writes = Vec::new();
                        let end = p.run_script(
                            steps,
                            1,
                            None,
                            None,
                            |_, _| None,
                            |i, v| {
                                writes.push((i, v.clone()));
                                Some(())
                            },
                        );
                        assert!(matches!(end, Some(Exit::Return(_))));
                        writes
                    };
                    let writes = observe(&original);
                    assert_eq!(observe(&tape.read()), writes);
                    let expected: Vec<_> = writes
                        .into_iter()
                        .filter_map(|(i, v)| (!private(i?)).then_some(v))
                        .collect();
                    assert_eq!(
                        blocks::run(&p, &tape, private),
                        expected,
                        "{input} / {entry}"
                    );
                }
            }
            assert!(p.replay_assignments(&tape.read(), private).is_some());
            assert!(
                p.replay_assignments(&tape.read(), |i| private(i) && i != 3)
                    .is_none()
            );
        });
    }
}

#[test]
fn changed_literal_and_public_or_unrelated_instructions_are_barriers() {
    each_storage(program("last"), |mut p| {
        let original = raw(&p);
        for pc in 11..=14 {
            let mut altered = original.clone();
            altered[pc] = Step::Jump(pc + 1);
            p.group_selections(&mut altered, private);
            assert!(matches!(altered[10], Step::Binary(_)));
        }
        for public in 2..=4 {
            let mut altered = original.clone();
            p.group_selections(&mut altered, |i| private(i) && i != public);
            assert!(matches!(altered[10], Step::Binary(_)));
        }
        let tape = Tape::prepare(&p, original, private);
        assert_eq!(
            blocks::run(&p, &tape, private).last(),
            Some(&Value::Bit(false))
        );
        let pos = p.image().public() + 3;
        p.executable.0.bodies.code_mut(pos).unwrap()[1] = I::Push(Value::Text("x".into()));
        assert_eq!(
            blocks::run(&p, &tape, private).last(),
            Some(&Value::Bit(true))
        );
        assert!(p.replay_assignments(&tape.read(), private).is_some());
    });
}

#[test]
fn fallback_precedes_writes_and_choices_restore_the_consumed_prefix() {
    use super::super::super::{Atom, LiveTag};
    use crate::effect::nominal::Key;
    each_storage(program("last"), |p| {
        let tape = Tape::prepare(&p, raw(&p), private);
        let steps = tape.read();
        let Step::Literals(plan) = &steps[10] else {
            panic!()
        };
        let mut cells = vec![Slot::scalar(Value::Bit(true)); 9];
        let mut choices = Choices::default();
        cells[0] = Slot::Atom(Atom {
            value: Value::Text("x".into()),
            tag: Some(LiveTag::new(Key { owner: 7, tag: 1 })),
        });
        assert_eq!(plan.execute(p.image(), &mut cells, &mut choices, 9), None);
        cells[0] = Slot::scalar(Value::Text("x".into()));
        assert_eq!(plan.execute(p.image(), &mut cells, &mut choices, 8), None);
        assert_eq!(
            plan.execute(p.image(), &mut cells[..7], &mut choices, 9),
            None
        );
        let untouched = |xs: &[Slot]| {
            xs[1..8]
                .iter()
                .all(|s| matches!(s.atom().unwrap().value, Value::Bit(true)))
        };
        assert!(untouched(&cells));
        for (s, width) in [("é", 1), ("a\0", 5), ("last", 9), ("x", 9)] {
            cells[0] = Slot::scalar(Value::Text(s.into()));
            choices.offer(0..9, 1, 8, true, 9, Default::default());
            assert_eq!(
                plan.execute(p.image(), &mut cells, &mut choices, 9),
                Some(width)
            );
            assert!(choices.resolve(9, true, &mut cells).is_none());
            assert!(untouched(&cells));
        }
    })
}
