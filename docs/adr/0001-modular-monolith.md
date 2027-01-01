# ADR-0001: One modular brain, thin clients

## Status
Accepted (2027-01-01)

## Context
OpenSky is a single-user desktop agent that runs on the user's own machine:
one brain process, one or more clients (the macOS app, the Windows and Linux
clients), a Control Center page, MCP callers and a terminal all talking to the
same brain. The product has one user, one box and one task at a time. Options
considered were (a) a modular monolith in Python, (b) splitting capture, the
planner and the gate into separate services, (c) pushing planning into each
client.

The rule that matters most is that a command the model produces is checked in
code before anything happens. A separate service per concern would turn that
one check into a network round trip that can be skipped, timed out or fought
over, and would give each client its own copy of the rules.

## Decision
- Keep **one Python brain** (`src/opensky`): planner loop (`brain/`), code gate
  (`safety/`), app rules and policy, one SQLite file (`store.py`), workflows as
  ordinary tasks. Capture and input stay in the clients (`app/`, `clients/`).
- The brain is the only place that plans and decides; clients only capture and
  act. They speak one versioned contract, `protocol/opensky-protocol.v1.json`,
  over loopback.
- The Control Center is served by the brain as static HTML/CSS/JS with no
  build step and no new dependency.
- There is **one execution path**: planner lines, Live actions, MCP actions and
  workflow steps all go through the same `SafetyGate`. Workflows are tasks, not
  a second runner.
- Dependency direction inside the package: policy, planning and adapters
  (`brain`, `safety`, `decide`, `providers`, `audio`, `capture`, `act`) must
  not import the delivery side (`server`, `center`, `cli`, `mcp`).
  `tests/test_architecture.py` enforces this by reading the source.

## Consequences
- One process to start, stop, trust and package: the MSI/DMG ship a brain plus
  a client, nothing else.
- The safety rules live in exactly one place and are tested there.
- The inner modules are easy to unit test because they import nothing from the
  delivery side.
- Cost: the delivery side (`server/`, `center/`, `cli.py`) depends on a lot.
  `brain/loop.py`, `server/session.py` and `cli.py` are the hot spots; they were
  split along cohesive seams rather than torn apart (see the ownership notes in
  each file). A future horizontal split (services, per-client planning) would
  need this decision revisited rather than extended.
- Cost: the brain is a single event loop, so a slow model call blocks everything
  the brain serves. That is a known trade-off of one process, not an accident.
