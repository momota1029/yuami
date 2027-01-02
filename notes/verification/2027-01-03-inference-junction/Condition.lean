import Std

/-!
The label table and ordered jump patches for a condition in script/junction.rs.
A fresh region is allocated before the test, then sealed with no exits.
Both the test and the continuation may access older labels, create new
ones, or fail. Neither may reference the extra region. Erasure leaves
instruction positions unchanged and renumbers all subsequent allocations.

Offers, value joins, escaped environments and effects are outside this model.
In particular, a source-level test needs separate evidence that choosing
the target of an operation cannot observe the erased condition.
-/
namespace Yuami.Condition

structure Region where
  closed : Bool := false
  exits : List Nat := []
  deriving DecidableEq

structure State where
  labels : List Region := []
  patches : List (Nat × Nat) := []
  deriving DecidableEq

inductive Op where
  | leave (pc : Nat)
  | close (target : Nat)
  deriving DecidableEq

inductive Event where
  | alloc
  | access (id : Nat) (op : Op)
  deriving DecidableEq

def step (s : State) : Event → Option State
  | .alloc => some { s with labels := s.labels ++ [{}] }
  | .access i op => do
    let r ← s.labels[i]?
    if r.closed then none else
      match op with
      | .leave pc =>
        some { s with labels := s.labels.set i { exits := r.exits ++ [pc] } }
      | .close target =>
        some { labels := s.labels.set i { closed := true }
               patches := s.patches ++ r.exits.map (fun pc => (pc, target)) }

def run (s : State) : List Event → Option State
  | [] => some s
  | e :: es => (step s e).bind (fun t => run t es)

def insert (k : Nat) (r : Region) (s : State) : State :=
  { s with labels := s.labels.insertIdx k r }

def bump (k i : Nat) := if i < k then i else i + 1

def rename (k : Nat) : Event → Event
  | .alloc => .alloc
  | .access i op => .access (bump k i) op

private theorem read_bump (xs : List Region) (k i : Nat) (x : Region) :
    (xs.insertIdx k x)[bump k i]? = xs[i]? := by
  unfold bump
  split
  · exact List.getElem?_insertIdx_of_lt (by assumption)
  · rw [List.getElem?_insertIdx_of_gt (by omega)]
    rfl

private theorem write_bump (xs : List Region) (k i : Nat) (x y : Region) :
    (xs.insertIdx k x).set (bump k i) y = (xs.set i y).insertIdx k x := by
  induction xs generalizing k i with
  | nil => cases k <;> simp [bump]
  | cons z zs ih =>
    cases k with
    | zero => simp [bump]
    | succ k =>
      cases i with
      | zero => rfl
      | succ i =>
        have h : bump (k+1) (i+1) = bump k i + 1 := by unfold bump; split <;> split <;> omega
        rw [h]
        exact congrArg (z :: ·) (ih k i)

private theorem seal_slot (xs : List Region) (k : Nat) (x y : Region) (h : k ≤ xs.length) :
    (xs.insertIdx k x).set k y = xs.insertIdx k y := by
  induction xs generalizing k with
  | nil => simp at h; subst k; rfl
  | cons z zs ih =>
    cases k with
    | zero => rfl
    | succ k => exact congrArg (z :: ·) (ih k (Nat.le_of_succ_le_succ h))

private theorem grow (xs : List Region) (k : Nat) (x y : Region) (h : k ≤ xs.length) :
    xs.insertIdx k x ++ [y] = (xs ++ [y]).insertIdx k x := by
  induction xs generalizing k with
  | nil => simp at h; subst k; rfl
  | cons z zs ih =>
    cases k with
    | zero => rfl
    | succ k => exact congrArg (z :: ·) (ih k (Nat.le_of_succ_le_succ h))

private theorem step_insert (s : State) (k : Nat) (r : Region) (e : Event)
    (h : k ≤ s.labels.length) :
    step (insert k r s) (rename k e) = (step s e).map (insert k r) := by
  cases e with
  | alloc => simp [step, insert, rename, grow _ _ _ _ h]
  | access i op =>
    simp only [step, rename, insert, read_bump]
    cases s.labels[i]? with
    | none => rfl
    | some x =>
      cases op <;> cases hx : x.closed <;> simp [hx, write_bump, insert]

private theorem size_step {s t : State} {e : Event} (ok : step s e = some t) :
    s.labels.length ≤ t.labels.length := by
  cases e with
  | alloc => simp [step] at ok; subst t; simp
  | access i op =>
    simp only [step, bind, Option.bind_eq_some_iff] at ok
    obtain ⟨x, _, hh⟩ := ok
    split at hh
    · contradiction
    · cases op <;> simp at hh <;> subst t <;> simp

private theorem size_run {s t : State} {es : List Event} (ok : run s es = some t) :
    s.labels.length ≤ t.labels.length := by
  induction es generalizing s with
  | nil => simp [run] at ok; subst t; exact Nat.le_refl _
  | cons e es ih =>
    obtain ⟨u, he, ht⟩ := Option.bind_eq_some_iff.mp ok
    exact Nat.le_trans (size_step he) (ih ht)

theorem run_insert (s : State) (k : Nat) (r : Region) (es : List Event)
    (h : k ≤ s.labels.length) :
    run (insert k r s) (es.map (rename k)) = (run s es).map (insert k r) := by
  induction es generalizing s with
  | nil => rfl
  | cons e es ih =>
    simp only [List.map_cons, run, step_insert s k r e h]
    cases he : step s e with
    | none => rfl
    | some t => exact ih t (Nat.le_trans h (size_step he))

-- The only permitted access to k closes the still-empty region.
private theorem close_empty (s : State) (k pc : Nat) (h : k ≤ s.labels.length) :
    step (insert k {} s) (.access k (.close pc)) =
      some (insert k { closed := true } s) := by
  simp [step, insert, List.getElem?_insertIdx_self, h, seal_slot _ _ _ _ h]

private theorem run_append (s : State) (xs ys : List Event) :
    run s (xs ++ ys) = (run s xs).bind (fun t => run t ys) := by
  induction xs generalizing s with
  | nil => rfl
  | cons x xs ih => simp [run, ih, Option.bind_assoc]

-- Partial inverse on a recorded trace. A reference to k at any point
-- in the test or continuation is grounds for rejecting this erasure.
def compact (k : Nat) : List Event → Option (List Event)
  | [] => some []
  | .alloc :: es => (compact k es).map (.alloc :: ·)
  | .access i op :: es =>
    if i = k then none
    else (compact k es).map (.access (if i < k then i else i - 1) op :: ·)

theorem restore {k : Nat} {es saved : List Event} (h : compact k es = some saved) :
    saved.map (rename k) = es := by
  induction es generalizing saved with
  | nil => simp [compact] at h; subst saved; rfl
  | cons e es ih =>
    cases e with
    | alloc =>
      obtain ⟨tail, ht, rfl⟩ := Option.map_eq_some_iff.mp h
      simp [rename, ih ht]
    | access i op =>
      simp only [compact] at h
      split at h
      · contradiction
      · obtain ⟨tail, ht, rfl⟩ := Option.map_eq_some_iff.mp h
        have eq : bump k (if i < k then i else i - 1) = i := by
          unfold bump
          split <;> first | omega | split <;> omega
        simp [rename, ih ht, eq]

-- Running with the extra region agrees even on failure. In the success
-- case the entire patch list is identical, including order and duplicates.
theorem erase_condition (s : State) (pc : Nat) {test rest t r : List Event}
    (ht : compact s.labels.length test = some t)
    (hr : compact s.labels.length rest = some r) :
    run s (.alloc :: (test ++ .access s.labels.length (.close pc) :: rest)) =
      (run s (t ++ r)).map (insert s.labels.length { closed := true }) := by
  have fresh : step s .alloc = some (insert s.labels.length {} s) := by
    simp [step, insert, List.insertIdx_length_self]
  rw [← restore ht, ← restore hr]
  rw [run, fresh, Option.bind_some, run_append, run_append,
      run_insert s _ _ _ (Nat.le_refl _)]
  cases h : run s t with
  | none => rfl
  | some u =>
    have hk := size_run h
    simp only [Option.map_some, Option.bind_some, run, close_empty u _ pc hk]
    exact run_insert u _ _ _ hk

-- The test allocates a nested label and leaves to both it and a
-- pre-existing outer label. A later close must keep both destinations.
private def nested : List Event :=
  [.alloc, .access 2 (.leave 6), .access 0 (.leave 8), .access 2 (.close 9)]

example : compact 1 nested =
    some [.alloc, .access 1 (.leave 6), .access 0 (.leave 8), .access 1 (.close 9)] := by
  decide +kernel
example : (run { labels := [{ exits := [3] }] }
    (.alloc :: (nested ++ [.access 1 (.close 10), .access 0 (.close 11)]))).map State.patches =
    some [(6, 9), (3, 11), (8, 11)] := by decide +kernel

-- A leave to the fresh condition cannot be dropped. Its close emits
-- a jump patch that would be lost by silently discarding both events.
example : compact 0 [.access 0 (.leave 7)] = none := by decide +kernel
example : (run {} [.alloc, .access 0 (.leave 7), .access 0 (.close 9)]).map State.patches
    ≠ (run {} []).map State.patches := by decide +kernel

-- A stale reference in the continuation could select a different label.
example : compact 0 [.alloc, .access 0 (.close 10)] = none := by decide +kernel
example : run {} [.alloc, .access 0 (.close 9), .alloc, .access 0 (.close 10)] = none ∧
    (run {} [.alloc, .access 0 (.close 10)]).isSome := by decide +kernel

#print axioms run_insert
#print axioms restore
#print axioms erase_condition

end Yuami.Condition
