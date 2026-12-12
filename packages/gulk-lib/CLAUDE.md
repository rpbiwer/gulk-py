## What this is

Gulk is a trick-taking card game. The gulk-lib package contains event and state definitions as well as game logic.

## Commands

Relevant commands:

- `make test` — run the test suite
- `make coverage` — run the test suite with coverage; fails below `COVERAGE_MIN` (set in `Makefile`, enforced in CI). Raise `COVERAGE_MIN` when coverage improves to ratchet the floor.
- `make check` — run all static checks
- `make update-snapshots` — regenerate inline snapshots for tests

## Serialization

`codec.py` is the JSON wire boundary (`encode_event`/`decode_event`/`encode_state`/`decode_state`). `events.py` and `cards.py` are `msgspec.Struct` tagged unions (`type` / `kind` tags); other state types stay plain dataclasses. On the wire, suits are `S/H/D/C` letters and ranks are strings.
