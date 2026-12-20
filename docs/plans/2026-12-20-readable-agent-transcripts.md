# Plan: Readable Claude output for the rybot implementation step (#72)

## Context

In `.github/workflows/rybot.yml`, the "Run agent" step handles `plan` and the other modes differently:

- **plan** runs `claude-plan ... | tee $RUNNER_TEMP/plan-transcript.jsonl | claude-pretty`. The log is readable, and the raw JSONL is uploaded as the `plan-transcript` artifact.
- **implement / revise / answer**, and the `plan-publish` pass, go through the `agent()` shell function (`claude -p --output-format stream-json --verbose`). Its raw JSON goes straight to the Actions log, with no prettifier and no artifact. This is what the issue complains about.

Investigation found a blocker. `claude-pretty` (`tools/claude-scripts`, `claude_scripts/pretty.py` and `parsing.py`) accepts only the envelope that `claude-plan` writes: `{"query":..., "type":"<SDK class name>", "message":{...}}`.

The `claude` CLI's stream-json is shaped differently: `{"type":"system"|"assistant"|"user"|"result", ...}`. The explorer fed sample lines of these shapes to `claude-pretty`. Every line failed with `unknown record type 'system'`, the raw lines were echoed, and it exited 1.

The issue says to assume `claude-scripts` gets a compatible prettifier. That upstream change has now landed (Part 1). What remains is a submodule bump and a workflow change here (Part 2).

## Part 1: `claude-scripts` (done upstream)

The upstream change has landed in the claude-scripts repo as commit `b3dc31c` ("pretty: Support claude code cli jsonl output"). No further claude-scripts work is needed. What it does:

- `parsing.py` gains `detect_format` and `parse_cli_record`. These convert the CLI's `system`/`assistant`/`user`/`result` lines into the SDK records that `render_message_pretty` already handles.
- `pretty.render_lines` detects the format per line, so `claude-pretty` takes both the `claude-plan` envelope and raw `claude -p --output-format stream-json` output. There is no `--format` flag. Auto-detect is the only mode, so the workflow needs no flag.
- Failure behavior is unchanged: non-JSON lines are echoed, and bad records are echoed with a non-zero exit.
- It adds the fixture `tests/fixtures/cli-stream-run.jsonl`, `tests/test_cli_format.py` and golden snapshots.

This PR only needs to bump the `tools/claude-scripts` submodule pointer (currently `6d7a603`) to `b3dc31c` or later. See Part 2, step 4.

## Part 2: this repo (`gulk-py`)

Edit `.github/workflows/rybot.yml`, "Run agent" step (lines ~233-288).

1. **Change `agent()` to tee and prettify.** Give it a second argument, a transcript basename:
   ```bash
   agent() {  # $1 = max budget, $2 = transcript name
     claude -p --permission-mode bypassPermissions \
       --append-system-prompt "$(cat "$WORKFLOW_REF_DIR/system.md")" \
       --disallowedTools WebFetch,WebSearch --max-budget-usd "$1" \
       --output-format stream-json --verbose \
       | tee "$RUNNER_TEMP/$2-transcript.jsonl" \
       | { uv run --no-sync --project tools/claude-scripts claude-pretty \
           || { echo "::warning::claude-pretty failed; see transcript artifact"; cat >/dev/null; }; }
   }
   ```
   - It reuses the pattern already used for plan. Under the default `pipefail`, a `claude` failure still fails the step. A prettifier failure only warns and drains stdin, so `tee` and `claude` don't die of SIGPIPE.
   - Because `agent()` is a function in a pipeline, `build_prompt ... | agent ...` still works as written. Stdin passes through to `claude`.
2. **Update the call sites:**
   - `plan-publish`: `agent "$RYBOT_PUBLISH_MAX_BUDGET_USD" plan-publish`. Plan mode then writes `plan-transcript.jsonl` and `plan-publish-transcript.jsonl`.
   - Other modes: `agent "$RYBOT_MAX_BUDGET_USD" "$MODE"`, which writes `implement-transcript.jsonl`, `revise-transcript.jsonl` and so on.
3. **Generalize the artifact upload.** Replace "Upload plan transcript" (gated on `mode == 'plan'`) with a step that runs on `always() && steps.route.outputs.skip == 'false'`. It uploads `${{ runner.temp }}/*-transcript.jsonl` under the name `agent-transcripts`, keeping `if-no-files-found: ignore`.
   - Reuse the existing pinned `actions/upload-artifact` SHA (v7.0.2). No new action is added, so the CLAUDE.md pinning rule is already met.
   - Update the "Render it locally with `claude-pretty ...`" comment. It now works for both transcript kinds, because of auto-detect.
   - Check whether anything else references the `plan-transcript` artifact name (docs, `rybot/system.md`, prompts). Grep before renaming. If something does, update it, or keep `plan-transcript` for plan mode.
4. **Bump the `tools/` submodule** from `6d7a603` to `b3dc31c` (the claude-scripts commit that has CLI stream-json support), or a later commit on its main branch. No `uv` dependency changes are needed, because the step already runs `uv run --no-sync --project tools/claude-scripts`.
5. **Docs.** If CLAUDE.md or the rybot docs mention transcripts, update them briefly. Otherwise no changes.

## Verification

- claude-scripts: its tests already ship with `b3dc31c`. After the submodule bump, run `claude-pretty tools/claude-scripts/tests/fixtures/cli-stream-run.jsonl` as a sanity check. It should give readable output and exit 0.
- Workflow, locally: run `actionlint` and a YAML parse on `rybot.yml`. Then simulate `agent()` by replacing `claude` with `cat cli-stream-run.jsonl`. Confirm that the transcript file gets the raw lines, that stdout is pretty, and that a failing prettifier only emits the warning without failing the step. Also confirm that a failing `claude` still fails the step.
- End to end: after merge, @-mention rybot73 on a throwaway issue in implement mode. The log should be readable, and the `agent-transcripts` artifact should contain the raw JSONL. Plan mode should show two transcripts.

## Open risk

The submodule bump must be in the same PR as the `rybot.yml` change. With the old submodule, the new `claude-pretty` call would fail on every line. The wrapper would then emit a warning and the raw lines would still appear (as they do today), so the failure is non-fatal. Because the upstream change has already landed, the bump can ship together with the workflow edit.
