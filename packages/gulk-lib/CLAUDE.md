## What this is

Gulk is a trick-taking card game. The gulk-lib package contains event and state definitions as well as game logic.

## Commands

Relevant commands:

- `make test` — run the test suite
- `make coverage` — run the test suite with coverage; fails below `COVERAGE_MIN` (set in `Makefile`, enforced in CI). Raise `COVERAGE_MIN` when coverage improves to ratchet the floor.
- `make check` — run all static checks
- `make update-snapshots` — regenerate inline snapshots for tests
