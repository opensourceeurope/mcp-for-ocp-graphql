#!/usr/bin/env bash
# Stop hook: blocks the stop once so the agent checks docs and .claude/.github automation
# against what this branch changed, and against what the session taught it.
#
# Diffs against origin/main, not main: a local main is often stale and lists files the
# branch never touched. The gate fires once per distinct working-tree state, keyed by a
# hash of the diff in the worktree's git dir, so a turn that changed nothing passes.
# stop_hook_active lets the stop after the gate through, which prevents a stop loop.

set -u

input=$(cat 2>/dev/null || true)
stop_active=$(printf '%s' "$input" | jq -r '.stop_hook_active // false' 2>/dev/null || echo false)
[ "$stop_active" = "true" ] && exit 0

project=$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)
[ -z "$project" ] && exit 0

base=origin/main
git -C "$project" rev-parse -q --verify "$base" >/dev/null || base=main

changed=$(
  {
    git -C "$project" diff --name-only "$base"...HEAD 2>/dev/null || true
    git -C "$project" status --porcelain 2>/dev/null | awk '{print $NF}'
  } | grep -E '^(mcp_for_ocp_graphql/|\.opencrane/|scripts/|plugins/|\.github/|\.claude/|docs/|README\.md|AGENTS\.md)' | sort -u
)
[ -z "$changed" ] && exit 0

stamp="$(git -C "$project" rev-parse --absolute-git-dir 2>/dev/null)/wrap-up-gate.stamp"
state=$(
  { git -C "$project" diff "$base"...HEAD; git -C "$project" diff HEAD; git -C "$project" status --porcelain; } 2>/dev/null | git hash-object --stdin
)
[ -f "$stamp" ] && [ "$(cat "$stamp")" = "$state" ] && exit 0
printf '%s\n' "$state" > "$stamp"

files=$(printf '%s\n' "$changed" | head -10 | paste -sd ' ' -)
more=$(( $(printf '%s\n' "$changed" | wc -l) - 10 ))
[ "$more" -gt 0 ] && files="$files (+$more more)"

reason="Wrap-up gate. Changed vs $base: $files
Check README.md, AGENTS.md, docs/, the plugin skill, .claude/skills, .claude/hooks and .github/workflows against this diff and this session's learnings, and fix any drift. Then reply with one line: Docs: ...; automation: ..."

jq -n --arg r "$reason" '{ decision: "block", reason: $r }'
