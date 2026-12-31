#!/usr/bin/env bash
# Sums the run's inference cost from the agent transcripts and adds it to
# rybot's comment on the issue or PR.
#
# Executed by the workflow: reads RUNNER_TEMP, GITHUB_REPOSITORY,
# ISSUE_OR_PR_NUMBER, IS_PR and RUN_STARTED_AT. Sourced by
# test-report-cost.sh. Cost reporting never fails the run.
set -euo pipefail

MARKER='<!-- rybot-cost -->'

# sum_costs <file>...
# Prints the total cost in USD, or nothing if there are no result records.
# total_cost_usd is cumulative within a session, so each session counts once.
sum_costs() {
	local file
	for file in "$@"; do
		if [ -f "$file" ]; then
			# The extra newline keeps a truncated last line out of the next file.
			cat "$file"
			echo
		fi
	done | jq -rRn '
		[ inputs | fromjson? | objects
		  | if .type == "result" then .
		    elif .type == "ResultMessage" then .message
		    else empty end
		  | {session: .session_id, cost: (.total_cost_usd // 0)} ]
		| if length == 0 then empty else
		    ([.[] | select(.session != null)] | group_by(.session) | map(map(.cost) | max))
		    + [.[] | select(.session == null) | .cost]
		    | add
		  end'
}

# format_cost <usd>
format_cost() {
	LC_ALL=C awk -v c="$1" 'BEGIN {
		if (c > 0 && c < 0.01) print "<$0.01"
		else printf "$%.2f\n", c
	}'
}

# find_target_comment <run started at>
# Reads an array of comments on stdin. Prints the newest one rybot73 created
# during this run, or nothing.
find_target_comment() {
	jq -c --arg since "$1" '
		[ .[] | select(.user.login == "rybot73" and .created_at >= $since) ]
		| sort_by(.created_at) | last // empty'
}

# gh_list_comments <issues|pulls>
gh_list_comments() {
	gh api "repos/$GITHUB_REPOSITORY/$1/$ISSUE_OR_PR_NUMBER/comments?per_page=100" --paginate
}

# gh_patch_comment <comment API url> <body>
gh_patch_comment() {
	gh api -X PATCH "$1" -f body="$2" --silent
}

# gh_post_comment <body>
gh_post_comment() {
	gh issue comment "$ISSUE_OR_PR_NUMBER" --repo "$GITHUB_REPOSITORY" --body "$1"
}

warn() {
	echo "::warning::cost reporting: $1"
}

main() {
	local total cost comments page target url body

	total=$(sum_costs "$RUNNER_TEMP"/*-transcript.jsonl) || { warn "couldn't read transcripts"; return 0; }
	[ -n "$total" ] || return 0
	cost="Inference cost: $(format_cost "$total") (estimate)"
	echo "$cost"

	comments=$(gh_list_comments issues) || { warn "couldn't list comments"; return 0; }
	if [ "$IS_PR" = true ]; then
		page=$(gh_list_comments pulls) || { warn "couldn't list review comments"; return 0; }
		comments+=$'\n'$page
	fi
	# --paginate can print one array per page.
	target=$(jq -s 'add // []' <<<"$comments" | find_target_comment "$RUN_STARTED_AT") ||
		{ warn "couldn't parse comments"; return 0; }

	if [ -z "$target" ]; then
		gh_post_comment "💰 $cost $MARKER" || warn "couldn't post comment"
		return 0
	fi
	url=$(jq -r .url <<<"$target")
	body=$(jq -r .body <<<"$target")
	[[ $body != *"$MARKER"* ]] || return 0
	gh_patch_comment "$url" "$body"$'\n\n---\n'"💰 $cost $MARKER" || warn "couldn't edit comment"
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
	main
fi
