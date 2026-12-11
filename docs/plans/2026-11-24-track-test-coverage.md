# Track and enforce test coverage (#41)

## Context

`gulk-lib` has a healthy test suite (4 test files, ~1650 lines against 467 lines of source), but
there is **zero coverage tooling** in the repo: no `pytest-cov`, no `coverage`, no `.coveragerc`,
no `[tool.coverage.*]` section, and no coverage step in CI. Nothing stops a PR from adding
untested logic.

Today several modules have no direct tests at all — `game_config.validate_config()`,
`shuffle_deck.shuffle_deck()`, `build_deck.build_deck()`'s documented id-stability invariant,
and the `game_rounds.GAME_ROUNDS` table. Some are covered incidentally by the integration tests,
but nobody knows which, because coverage is never measured.

Goal: measure coverage on every CI run, surface it in the job log, and fail the build when it
drops below a floor — a ratchet that can only be raised deliberately.

## Approach

Add `pytest-cov` and drive enforcement from a new `make coverage` target that CI runs in place of
`make test`. Keep `make test` as the fast, un-instrumented inner dev loop.

### 1. Dependency — `packages/gulk-lib/pyproject.toml`

Add `pytest-cov>=7.0.0` to `[dependency-groups] dev`, then run `uv lock` from the workspace root
to regenerate `uv.lock` (CI uses `uv sync --locked` and will fail on a stale lock).

`>=` (a lower bound only) is the Python convention for this, and it matches every other entry in
the `dev` group — it's also what `uv add` writes by default. Unlike npm, the reproducibility
guarantee comes from `uv.lock`, which pins the exact resolved version; the specifier only bounds
what `uv lock` may pick. The npm `^7.0.0` equivalent would be `~=7.0` (or `>=7.0.0,<8`), but upper
bounds are discouraged in Python because they cause unresolvable conflicts, and Dependabot bumps
the lock anyway.

`pypi.org` and `files.pythonhosted.org` are already on the `.github/egress-firewall.yaml`
allowlist, so no firewall change is needed.

### 2. Coverage config — `packages/gulk-lib/pyproject.toml`

Add alongside the existing `[tool.pytest.ini_options]`:

```toml
[tool.coverage.run]
source_pkgs = ["gulk_lib"]
branch = true

[tool.coverage.report]
show_missing = true
skip_covered = true
exclude_also = [
  "if TYPE_CHECKING:",
  "raise NotImplementedError",
  "^\\s*\\.\\.\\.$",
]
```

`source_pkgs` (not `source`) is the right knob for the src layout: coverage resolves the package
by import name via the editable install that `uv sync` creates, so it works from any working
directory and is unaffected by `--import-mode=importlib`.

Deliberately **not** adding `--cov` to `addopts`: that would instrument every bare `pytest` run
and slow the snapshot/watch loop.

Deliberately **not** setting `fail_under` in config: the threshold belongs on the CLI so that a
developer running `uv run pytest tests/test_scoring.py` doesn't get a spurious failure.

### 3. Makefile — `packages/gulk-lib/Makefile`

Leave `test`, `check`, `update-snapshots`, `watch` as-is. Add:

```make
coverage:
	uv run pytest --cov --cov-report=term-missing --cov-fail-under=$(COVERAGE_MIN)
```

with `COVERAGE_MIN = <baseline>` defined at the top of the file, and `coverage` added to
`.PHONY`.

Where the baseline lives and what sets it: `COVERAGE_MIN` is a plain, hand-edited number in
`packages/gulk-lib/Makefile`, committed like any other code. Nothing computes it automatically.
The implementer sets the initial value once (step 5) from a measured run. After that it changes
only when someone edits it in a PR — typically raising it after adding tests. CI reads it through
`make coverage`, so the Makefile is the single source of truth for local runs and CI. Lowering it
is possible but shows up as an explicit, reviewable diff line.

### 4. CI — `.github/workflows/ci.yml`

Replace the `- run: make test` step (line 50) with `- run: make coverage`. Running both would
execute the suite twice for no benefit; `make coverage` runs the same tests plus the threshold.

Also publish the report to the job summary so the number is visible without opening the log.
Add a step right after `make coverage`:

```yaml
      - name: Coverage summary
        if: ${{ !cancelled() }}
        run: uv run coverage report --format=markdown >>"$GITHUB_STEP_SUMMARY"
```

`!cancelled()` makes it run even when `make coverage` fails the threshold, which is when the table
matters most. It reads the `.coverage` data file that the previous step left in
`packages/gulk-lib`, so the suite doesn't run again. (`coverage` comes in as a dependency of
`pytest-cov`.)

### 5. Set the floor (do this *after* steps 1–4 land locally)

1. Run `uv run pytest --cov --cov-report=term-missing` with no threshold to get the baseline.
2. Set `COVERAGE_MIN` to that number, rounded **down** to a whole percent. Don't write new tests
   or add `# pragma: no cover` in this change.
3. Record the gaps the report shows (files and line ranges under `Missing`) in the PR description,
   so follow-up issues can be filed from them.

### 6. Follow-up issues (after this lands)

Once coverage is merged, open one GitHub issue per gap the report shows, e.g. `validate_config()`,
`shuffle_deck()`, `build_deck()`'s id-stability invariant, and the dead `hello()` stub in
`src/gulk_lib/__init__.py`. Each issue should say that closing it means raising `COVERAGE_MIN`.
Closing gaps is out of scope for this plan.

### 7. Document — `packages/gulk-lib/CLAUDE.md`

Add `make coverage` to the Commands list, with a one-line note that CI enforces `COVERAGE_MIN`
and that raising it is the intended way to ratchet.

## Out of scope

`scripts/random_game.py` (232 lines) sits outside the package and outside the lint, typecheck, and
test perimeters entirely. Pulling it in is a separate concern — the active plan
`docs/plans/2026-11-19-gulk-lib-legal-actions.md` already proposes reworking it. Leave it out of
`source_pkgs` so it doesn't drag the number down.

No Codecov / external coverage service: it would require a new egress-firewall entry and a token,
and a local threshold already satisfies "track and enforce".

## Verification

From `packages/gulk-lib`:

1. `uv sync --locked` — succeeds, proving `uv.lock` was regenerated.
2. `make test` — still passes and is still fast (no coverage instrumentation).
3. `make coverage` — passes, prints a per-file `term-missing` table, and exits 0.
4. `make check` — still passes (no source or test changes expected).
5. Ratchet sanity check: temporarily bump `COVERAGE_MIN` above the real number and confirm
   `make coverage` fails with a non-zero exit, and that the `Coverage summary` step still writes the
   table; revert.
6. Regression sanity check: temporarily add an untested branch to a `src/gulk_lib` module and
   confirm it shows up in the `Missing` column; revert.
7. Confirm the `ci` workflow still lints clean under `actionlint` (run `actionlint` from the
   workspace root), then push and confirm the `check` job runs `make coverage` and reports the
   percentage.
