# Plan: Readable Claude output for the rybot implementation step (#72)

## Context

In `.github/workflows/rybot.yml`, the "Run agent" step handles `plan` and the other modes differently:

- **plan** runs `claude-plan ... | tee $RUNNER_TEMP/plan-transcript.jsonl | claude-pretty`. The log is readable, and the raw JSONL is uploaded as the `plan-transcript` artifact.
- **implement / revise / answer**, and the `plan-publish` pass, go through the `agent()` shell function (`claude -p --output-format stream-json --verbose`). Its raw JSON goes straight to the Actions log, with no prettifier and no artifact. This is what the issue complains about.

Investigation found a blocker. `claude-pretty` (`tools/claude-scripts`, `claude_scripts/pretty.py` and `parsing.py`) accepts only the envelope that `claude-plan` writes: `{"query":..., "type":"<SDK class name>", "message":{...}}`.

The `claude` CLI's stream-json is shaped differently: `{"type":"system"|"assistant"|"user"|"result", ...}`. The explorer fed sample lines of these shapes to `claude-pretty`. Every line failed with `unknown record type 'system'`, the raw lines were echoed, and it exited 1.

The issue says to assume `claude-scripts` gets a compatible prettifier. So the plan has two parts: a `claude-scripts` change (upstream, submodule) and a workflow change here.

## Part 1: `claude-scripts` (separate repo, `tools/` submodule)

This work happens in the claude-scripts repo, not in this PR's diff. This PR only bumps the submodule pointer once the upstream change is merged.

1. Add a CLI stream-json adapter. Put it in a new module such as `src/claude_scripts/cli_stream.py`. It converts each line of `claude -p --output-format stream-json --verbose` into the SDK dataclass records that `parse_record` and `render_message_pretty` already handle:
   - `system` (`init`) becomes `SystemMessage`.
   - `assistant` becomes `AssistantMessage`, with content blocks mapped to `TextBlock`, `ThinkingBlock` and `ToolUseBlock`.
   - `user` becomes `UserMessage`, with `tool_result` blocks mapped to `ToolResultBlock`.
   - `result` becomes `ResultMessage`.
   - Unknown fields should be tolerated. The existing pydantic models use `extra="forbid"`, so the adapter should drop or map extras, not pass them through.
2. Make `claude-pretty` auto-detect the format per line in `pretty.render_lines`. A record with a top-level `query` key and a class-name `type` is the existing envelope. A record whose `type` is one of the lowercase CLI types is routed through the adapter. Also add an explicit `--format {auto,envelope,cli}` flag, defaulting to `auto`. The workflow then needs no flag.
3. Keep the existing failure behavior: non-JSON lines are echoed, and bad records are echoed with a non-zero exit.
4. Add a fixture, `tests/fixtures/cli-stream-run.jsonl`, with a real captured run that includes tool use, tool results and a result line. Add tests that cover the following:
   - Rendering succeeds with exit 0.
   - Envelope input still renders exactly as before.
   - A mixed or unknown line fails gracefully.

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
4. **Bump the `tools/` submodule** to the claude-scripts commit that has the adapter. No `uv` dependency changes are needed, because the step already runs `uv run --no-sync --project tools/claude-scripts`.
5. **Docs.** If CLAUDE.md or the rybot docs mention transcripts, update them briefly. Otherwise no changes.

## Verification

- claude-scripts: run its test suite. For a manual check, run `claude-pretty tests/fixtures/cli-stream-run.jsonl`, which should give readable output and exit 0. Also confirm that `claude-pretty tests/fixtures/plan-run.jsonl` is unchanged.
- Workflow, locally: run `actionlint` and a YAML parse on `rybot.yml`. Then simulate `agent()` by replacing `claude` with `cat cli-stream-run.jsonl`. Confirm that the transcript file gets the raw lines, that stdout is pretty, and that a failing prettifier only emits the warning without failing the step. Also confirm that a failing `claude` still fails the step.
- End to end: after merge, @-mention rybot73 on a throwaway issue in implement mode. The log should be readable, and the `agent-transcripts` artifact should contain the raw JSONL. Plan mode should show two transcripts.

## Open risk

The `claude-scripts` adapter must land first. Until the submodule is bumped, the new `claude-pretty` call would fail on every line. The wrapper would then emit a warning and the raw lines would still appear (as they do today), so the failure is non-fatal. Sequencing the submodule bump before or with this change avoids that.
