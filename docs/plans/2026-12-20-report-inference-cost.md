# Plan: report total inference cost in rybot's comment (issue #33)

## Context

Each rybot run spends money on inference, but the total is never shown. The data already exists and is thrown away:

- `claude -p --output-format stream-json` (modes `answer`/`implement`/`revise`, and the `plan-publish` step of `plan`) ends with a wire-format event `{"type":"result","total_cost_usd":N,...}`. It is piped to the Actions log only (`rybot.yml`, "Run agent" step, `agent()` function).
- `claude-plan` (plan mode) already writes `$RUNNER_TEMP/plan-transcript.jsonl`. Its `ResultMessage` records use the SDK envelope `{"query":..,"type":"ResultMessage","message":{"total_cost_usd":N,...}}`. A plan run has several queries: planning, the Haiku filename query, and the plan-publish `claude -p`. All of them must be summed.

Goal: after every run, including failed ones, the summed cost shows up in the rybot comment on the issue or PR.

Previous plan attempts hit the $1 budget. This plan is deliberately compact.

## Approach

### 1. Persist the `claude -p` streams (`rybot.yml`, "Run agent")
- Change `agent()` to `... --verbose | tee -a "$RUNNER_TEMP/agent-stream.jsonl"`. The plan-publish call and the non-plan call then append to one file. `tee -a` creates the file if needed.
- Do not extract the cost inline. Under `set -e`/pipefail a failed run would skip it, and failed runs are when you still want the number.
- Leave the `claude-plan` pipeline alone. It already produces `plan-transcript.jsonl`.

### 2. New script `.github/workflows/rybot/report-cost.sh`
Follows the `route.sh` / `test-route.sh` pattern: functions plus a `main` guarded by `BASH_SOURCE == $0`, so tests can `source` it.

- `sum_costs <file>...` reads JSONL and skips missing files and unparseable lines. Use `jq -R 'fromjson? | ...'` so a truncated last line can't abort the run. It selects `.type=="result"` → `.total_cost_usd`, and `.type=="ResultMessage"` → `.message.total_cost_usd`. It treats null as 0 and sums with jq. It prints e.g. `0.0123` (or `0` if nothing was found).
- `format_cost` renders the value as `$X.XX`. Use `awk`/`printf`, and show `<$0.01` for tiny nonzero values.
- `main` runs in this order:
  1. Compute the total from `$RUNNER_TEMP/plan-transcript.jsonl` and `$RUNNER_TEMP/agent-stream.jsonl`. If both are missing or the total is 0 and there are no result records, exit 0 without commenting.
  2. Find the target comment: the newest comment authored by `rybot73` and created at or after the run's start (passed via the `RUN_STARTED_AT` env var, see step 3). Query issue comments (`gh api repos/$REPO/issues/$N/comments --paginate`). For PRs also query review-thread comments (`pulls/$N/comments`), because `revise` replies there.
  3. If found, `PATCH` its body, appending `\n\n---\n💰 Inference cost: $X.XX`. Skip if the body already contains the marker, which makes reruns idempotent.
  4. If not found, post a standalone comment `💰 Inference cost for this run: $X.XX` with `gh issue comment`.
  5. Always `exit 0` on API errors, with an `::warning::`, so cost reporting never fails a run.
- Patching the last comment from the same run covers the ❌ failure notice (see step 3), the plan link comment, and the PR link comment.

### 3. New workflow step in `rybot.yml`
Add it after "Failure notice", so failed runs get the cost appended to the ❌ notice:

```yaml
- name: Report inference cost
  if: always() && steps.route.outputs.skip == 'false'
  env:
    GH_TOKEN: ${{ secrets.RYBOT_PAT }}
    RUN_STARTED_AT: ${{ github.run_started_at }}   # verify the context name; else capture date at job start
  run: bash "$WORKFLOW_REF_DIR/report-cost.sh"
```

Notes:
- The route step may skip. If the route step failed, `steps.route.outputs.skip` is empty, so the step is skipped. This is acceptable.
- If `github.run_started_at` isn't available in the `github` context for this event, add a first-step `date -u +%FT%TZ >> $GITHUB_ENV` instead. The comparison is on ISO timestamps, which `jq` handles with string comparison.
- The "Acknowledge" and "Remove acknowledgement" steps are unaffected.

### 4. Tests
- New `.github/workflows/rybot/test-report-cost.sh`, mirroring `test-route.sh`. It sources `report-cost.sh` and uses small fixture JSONL written to a temp dir. Cases:
  - a CLI `result` line only
  - an SDK `ResultMessage` line only
  - a mix across two files, summed correctly
  - a missing file
  - a garbage or truncated line is ignored
  - a null cost is treated as 0
  - `format_cost` rounding and the tiny-value case
- Add `bash .github/workflows/rybot/test-report-cost.sh` to the "rybot tests" step in `.github/workflows/ci.yml`.
- The scripts must be clean under `shellcheck` (CI runs it on every tracked `*.sh`), and the YAML under `actionlint`.

### 5. Docs
- Add a one-line mention in `system.md`? Not needed, because the agent doesn't write the cost. Skip it.
- The root `CLAUDE.md` architecture blurb for rybot needs no change.

## Out of scope / caveats
- `tools/claude-scripts` is a submodule of another repo, so no changes there. `claude-pretty` could print cost too, but it already does (`rendering.py:145`).
- With the optional LiteLLM proxy to a non-Anthropic upstream, `total_cost_usd` comes from Claude Code's built-in price table or may be 0/unknown. The comment will then show that figure. Consider showing "n/a" when there are zero result records, and mention in the comment that the figure is an estimate.
- **Blocker for rybot implementing this itself:** the rybot PAT cannot push `.github/workflows/**`, and the workflow-file change in `rybot.yml` plus `ci.yml` must be committed by a human (ryb73). The scripts under `.github/workflows/rybot/` may not be pushable either, since they live in the same protected path. Suggest rybot prepares the change as a patch in the PR description, or ryb73 applies it.

## Verification
1. `bash .github/workflows/rybot/test-report-cost.sh` and `bash .github/workflows/rybot/test-route.sh`: both pass.
2. `git ls-files -z '*.sh' | xargs -0 shellcheck` and `actionlint`: clean.
3. Dry run locally: run `sum_costs` against `tools/claude-scripts/tests/fixtures/plan-run.jsonl`. It should print about 0.99, the fixture's `total_cost_usd`.
4. End to end: after merging, comment `@rybot73 <question>` on a test issue and check that the answer comment ends with `💰 Inference cost: $…`. Repeat with `plan` mode (several queries summed) and with a forced failure to confirm the ❌ notice gets the footer.
