/-! One stable text input, private Boolean outputs in consecutive cells.
    Stop just before the first extension whose gate would skip its test.
    The ordinary evaluator retains all jumps and writes in that suffix. -/
namespace Literal

structure Result where
  writes : List Bool
  value : Bool
  rest : List String

def prepend (bits : List Bool) (r : Result) : Result :=
  { r with writes := bits ++ r.writes }

def sequential (s : String) (previous : Bool) : List String → Result
  | [] => ⟨[], previous, []⟩
  | t :: ts =>
    let gate := !previous
    if gate then
      let test := s == t
      let merged := if gate then test else true
      prepend [gate, test, merged] (sequential s merged ts)
    else ⟨[], previous, t :: ts⟩

-- findIdx returns the length if every remaining literal misses.
def batch (s : String) (ts : List String) : Result :=
  let n := ts.findIdx (s == ·)
  let misses := (List.replicate n [true, false, false]).flatten
  if n < ts.length then ⟨misses ++ [true, true, true], true, ts.drop (n+1)⟩
  else ⟨misses, false, []⟩

theorem tail_exact (s : String) (ts : List String) :
    batch s ts = sequential s false ts := by
  induction ts with
  | nil => rfl
  | cons t ts ih =>
    cases e : s == t with
    | true =>
      cases ts <;> simp [batch, sequential, List.findIdx_cons, e, prepend]
    | false =>
      simp only [sequential, Bool.not_false, ite_true, e, ← ih]
      simp [batch, List.findIdx_cons, e, List.replicate_succ, prepend]
      split <;> rfl

theorem or_exact (s first : String) (ts : List String) :
    (if s == first then Result.mk [true] true ts else prepend [false] (batch s ts)) =
      prepend [s == first] (sequential s (s == first) ts) := by
  cases e : s == first with
  | true => cases ts <;> rfl
  | false => rw [tail_exact]; rfl

-- For a single whole token the two cuts are the input endpoints.
theorem whole_token {α : Type} (token input : List α) :
    (List.IsPrefix token input ∧ token.length = input.length) ↔ token = input := by
  exact ⟨fun h => h.1.eq_of_length h.2, by rintro rfl; exact ⟨List.prefix_rfl, rfl⟩⟩

#print axioms tail_exact
#print axioms or_exact
#print axioms whole_token
end Literal
