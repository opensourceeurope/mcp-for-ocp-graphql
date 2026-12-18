#!/usr/bin/env bash
# Stop hook: blocks the stop once so the agent checks docs and .claude/.github automation
# against what this branch changed, and against what the session taught it.
#
# Diffs against origin/main, not main: a local main is often stale and lists files the
# branch never touched. The gate fires once per distinct working-tree state, keyed by a
# hash of the diff and of the untracked files' contents, stored in the worktree's git
# dir, so a turn that changed nothing passes. The stop that follows the gate
# (stop_hook_active) records the state the agent left, so the fixes it made during the
# gate do not fire the gate again.

set -u

input=$(cat 2>/dev/null || true)
stop_active=$(printf '%s' "$input" | jq -r '.stop_hook_active // false' 2>/dev/null || echo false)

project=$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)
[ -z "$project" ] && exit 0

base=origin/main
git -C "$project" rev-parse -q --verify "$base" >/dev/null || base=main

g() { git -C "$project" "$@" 2>/dev/null; }

# --name-only and ls-files print one path per line and do not quote spaces, unlike
# git status --porcelain.
changed=$(
  { g diff --name-only "$base"...HEAD; g diff --name-only HEAD; g ls-files -o --exclude-standard; } \
    | grep -E '^(mcp_for_ocp_graphql/|\.opencrane/|scripts/|plugins/|\.github/|\.claude/|docs/|README\.md|AGENTS\.md)' \
    | sort -u
)
[ -z "$changed" ] && exit 0

stamp="$(g rev-parse --absolute-git-dir)/wrap-up-gate.stamp"
state=$(
  {
    g diff "$base"...HEAD
    g diff HEAD
    g ls-files -o --exclude-standard
    (cd "$project" && git ls-files -o --exclude-standard | git hash-object --stdin-paths) 2>/dev/null
  } | git hash-object --stdin
)

if [ "$stop_active" = "true" ]; then
  printf '%s\n' "$state" > "$stamp"
  exit 0
fi
[ -f "$stamp" ] && [ "$(cat "$stamp")" = "$state" ] && exit 0

files=$(printf '%s\n' "$changed" | head -10 | paste -sd ' ' -)
more=$(( $(printf '%s\n' "$changed" | wc -l) - 10 ))
[ "$more" -gt 0 ] && files="$files (+$more more)"

reason="Wrap-up gate. Changed vs $base: $files
Check README.md, AGENTS.md, docs/, the plugin skill, .claude/skills, .claude/hooks and .github/workflows against this diff and this session's learnings, and fix any drift. Then reply with one line: Docs: ...; automation: ..."

# The stamp is written only once the block is emitted, so a jq failure cannot silence
# the gate for this state.
out=$(jq -n --arg r "$reason" '{ decision: "block", reason: $r }') || exit 0
printf '%s\n' "$state" > "$stamp"
printf '%s\n' "$out"
