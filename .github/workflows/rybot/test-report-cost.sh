#!/usr/bin/env bash
# Fixture tests for report-cost.sh. The gh_* wrappers are stubbed, so nothing
# touches the network.
# Usage: bash .github/workflows/rybot/test-report-cost.sh
set -euo pipefail
# shellcheck source=SCRIPTDIR/report-cost.sh
source "$(dirname "$0")/report-cost.sh"

failures=0
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

# check <name> <expected> <actual>
check() {
	if [ "$2" != "$3" ]; then
		printf 'FAIL: %s: expected %q, got %q\n' "$1" "$2" "$3"
		failures=$((failures + 1))
	fi
}

cli() { printf '{"type":"result","session_id":"%s","total_cost_usd":%s}\n' "$1" "$2"; }
sdk() { printf '{"type":"ResultMessage","message":{"session_id":"%s","total_cost_usd":%s}}\n' "$1" "$2"; }

cli a 0.5 >"$tmp/cli"
sdk b 0.25 >"$tmp/sdk"
check 'CLI result' 0.5 "$(sum_costs "$tmp/cli")"
check 'SDK result' 0.25 "$(sum_costs "$tmp/sdk")"
check 'two files' 0.75 "$(sum_costs "$tmp/cli" "$tmp/sdk")"
check 'missing file' 0.5 "$(sum_costs "$tmp/nope" "$tmp/cli")"
check 'no files' '' "$(sum_costs "$tmp/nope")"
{ echo garbage; echo 3; cli a 0.5; printf '{"type":"res'; } >"$tmp/bad"
check 'bad lines' 0.75 "$(sum_costs "$tmp/bad" "$tmp/sdk")"
cli c null >"$tmp/null"
check 'null cost' 0 "$(sum_costs "$tmp/null")"
{ cli a 0.25; cli a 0.5; } >"$tmp/repeat"
check 'cumulative within a session' 0.5 "$(sum_costs "$tmp/repeat")"

check 'rounding' "\$1.24" "$(format_cost 1.2351)"
check 'zero' "\$0.00" "$(format_cost 0)"
check 'tiny' "<\$0.01" "$(format_cost 0.0001)"

# comment <id> <author> <created at> <body> [issues|pulls]
comment() {
	jq -nc --arg url "${5:-issues}/$1" --arg who "$2" --arg at "$3" --arg body "$4" \
		'{url: $url, user: {login: $who}, created_at: $at, body: $body}'
}
array() { jq -sc .; }

GITHUB_REPOSITORY=o/r ISSUE_OR_PR_NUMBER=1 RUN_STARTED_AT=2026-01-01T12:00:00Z
export GITHUB_REPOSITORY ISSUE_OR_PR_NUMBER
before=2026-01-01T11:00:00Z early=2026-01-01T12:01:00Z late=2026-01-01T12:02:00Z

issue_comments=$({
	comment 1 rybot73 "$before" old
	comment 2 rybot73 "$early" mine
	comment 3 ryb73 "$late" theirs
} | array)
check 'newest rybot comment of this run' issues/2 \
	"$(find_target_comment "$RUN_STARTED_AT" <<<"$issue_comments" | jq -r .url)"
check 'no comment from this run' '' \
	"$(comment 1 rybot73 "$before" old | array | find_target_comment "$RUN_STARTED_AT")"

gh_list_comments() {
	echo "list $1" >>"$tmp/calls"
	[ "$fail" != list ] || return 1
	if [ "$1" = issues ]; then echo "$issue_comments"; else echo "$review_comments"; fi
}
gh_patch_comment() {
	echo "patch $1 $2" >>"$tmp/calls"
	[ "$fail" != patch ]
}
gh_post_comment() {
	echo "post $1" >>"$tmp/calls"
	[ "$fail" != post ]
}

# run_main <is_pr> <transcript>
run_main() {
	rm -rf "$tmp/run" "$tmp/calls"
	mkdir "$tmp/run"
	touch "$tmp/calls"
	[ -z "$2" ] || cp "$2" "$tmp/run/x-transcript.jsonl"
	status=0
	output=$(IS_PR=$1 RUNNER_TEMP="$tmp/run" main) || status=$?
	calls=$(<"$tmp/calls")
}

fail='' review_comments='[]'
footer="💰 Inference cost: \$0.50 (estimate) $MARKER"

run_main false "$tmp/cli"
check 'patches the target' $'list issues\npatch issues/2 mine\n\n---\n'"$footer" "$calls"

review_comments=$(comment 4 rybot73 "$late" reply pulls | array)
run_main true "$tmp/cli"
check 'patches a review comment' $'list issues\nlist pulls\npatch pulls/4 reply\n\n---\n'"$footer" "$calls"

issue_comments=$(comment 2 rybot73 "$early" "done $MARKER" | array)
run_main false "$tmp/cli"
check 'idempotent' 'list issues' "$calls"

issue_comments='[]'
run_main false "$tmp/cli"
check 'standalone comment' $'list issues\n'"post $footer" "$calls"

run_main false ''
check 'no transcripts, no calls' '' "$calls"
echo '{"type":"assistant"}' >"$tmp/noresult"
run_main false "$tmp/noresult"
check 'no results, no calls' '' "$calls"

# expect_warning <name>
expect_warning() {
	run_main false "$tmp/cli"
	check "$1: status" 0 "$status"
	[[ $output == *'::warning::'* ]] || check "$1: warning" '::warning::' "$output"
}
fail=list
expect_warning 'list fails'
fail=post
expect_warning 'post fails'
fail=patch issue_comments=$(comment 2 rybot73 "$early" mine | array)
expect_warning 'patch fails'

if [ "$failures" -gt 0 ]; then
	echo "$failures failure(s)"
	exit 1
fi
echo 'All report-cost tests passed'
