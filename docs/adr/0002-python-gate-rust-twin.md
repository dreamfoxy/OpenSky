# ADR-0002: The gate's Rust twins, and when they go away

## Status
Accepted (2027-01-01)

## Context
The gate that decides whether a command may run is Python (`safety/gate.py`,
the deny/allow rules and line parsing). `clients/brain/` holds Rust crates —
`gate/` and `lines/` — that re-implement the same rules and the same command
line grammar. They exist because the Rust brain is being rebuilt one part at a
time; until it is finished, the Python brain is the one that runs.

Two copies of the safety rules are a real risk: a rule added to Python but not
to Rust (or the other way round) means one of the two brains allows something
the other refuses, and the user would never see it.

## Decision
- The **Python `safety/gate.py` is authoritative** until the Rust brain replaces
  it. A rule change starts there.
- Every change to the rules or the line grammar is mirrored in
  `clients/brain/gate` / `clients/brain/lines` in the same commit, and the
  parity tests (`tests/parity.rs`, `tests/act_parity.rs`,
  `tests/backtracking.rs`) run in CI as a required check. They are the reason
  the duplication has not drifted yet.
- The twins are a **migration state, not a second implementation**: they may not
  grow new features that the Python gate does not have.
- When the Rust brain becomes the default, this ADR is superseded and the Python
  gate is removed in the same release; the Rust crates do not get a third copy.

## Consequences
- Easier: the Rust brain can be validated against the current rules before it
  takes over, and the parity tests catch divergence.
- Harder: every rule change is a two-language change until retirement. That
  cost is real and bounded by the migration.
- Harder: a parity test that nobody runs is worthless — CI must build both
  crates and run their tests, and a failure there blocks the merge.
- Open: the retirement date. Whoever finishes the Rust brain writes the
  superseding ADR and deletes the Python gate; until then this one stands.
