import Reads

-- Use the previous study's Reads.lean via reproduce.sh.
-- A write at a key may change all answers for that key, even for misses.
-- Time starts just after the old pure computation. It must not wrap.
namespace Yuami.Versions
open Yuami.Reads

variable {Q A K P : Type} [DecidableEq K]

structure Write (K Q A : Type) where
  key : K
  answer : Q → A

-- A key's version is the time of its last write, or the old version.
def version (ts : K → Nat) (t : Nat) (k : K) : List (Write K Q A) → Nat
  | [] => ts k
  | w :: ws =>
    version (fun j => if w.key = j then t + 1 else ts j) (t + 1) k ws

def after (owner : Q → K) (old : Q → A) : List (Write K Q A) → Q → A
  | [] => old
  | w :: ws => after owner (fun q => if w.key = owner q then w.answer q else old q) ws

theorem before_iff (ts : K → Nat) (t cutoff : Nat) (le : cutoff ≤ t)
    (k : K) (ws : List (Write K Q A)) :
    version ts t k ws ≤ cutoff ↔ ts k ≤ cutoff ∧ ∀ w ∈ ws, w.key ≠ k := by
  induction ws generalizing ts t with
  | nil => simp [version]
  | cons w ws ih =>
    rw [version, ih _ _ (by omega), List.forall_mem_cons]
    by_cases h : w.key = k
    · simp [h, show ¬ t + 1 ≤ cutoff by omega]
    · simp [h]

theorem unchanged (owner : Q → K) (old : Q → A) (q : Q)
    (ws : List (Write K Q A)) (h : ∀ w ∈ ws, w.key ≠ owner q) :
    after owner old ws q = old q := by
  induction ws generalizing old with
  | nil => rfl
  | cons w ws ih =>
    rw [List.forall_mem_cons] at h
    rw [after, ih _ h.2, ite_eq_right h.1]

-- Only keys reached on the old path are tested. The path itself may be
-- data dependent. The tree and the owner function must be unchanged.
theorem replay_versions (owner : Q → K) (old : Q → A) (tree : Tree Q A P)
    (ts : K → Nat) (t : Nat) (ws : List (Write K Q A))
    (fresh : ∀ pair ∈ (run old tree).1, version ts t (owner pair.1) ws ≤ t) :
    run (after owner old ws) tree = run old tree := by
  apply replay
  intro pair hp
  have h := ((before_iff ts t t (Nat.le_refl _) _ ws).mp (fresh pair hp)).2
  exact (unchanged owner old pair.1 ws h).trans (recorded old tree pair hp)

-- Testing only the parent misses the change of a child's answer.
private def exampleTree : Tree Nat Bool Bool :=
  .ask 0 fun b => if b then .ask 1 Tree.done else .done false

example : let ws : List (Write Nat Nat Bool) := [⟨1, fun _ => false⟩]
    version (fun _ => 0) 0 0 ws = 0 ∧ version (fun _ => 0) 0 1 ws = 1 ∧
      (run (after id (fun _ => true) ws) exampleTree).2 ≠
      (run (fun _ => true) exampleTree).2 := by decide +kernel

#print axioms before_iff
#print axioms unchanged
#print axioms replay_versions

end Yuami.Versions
