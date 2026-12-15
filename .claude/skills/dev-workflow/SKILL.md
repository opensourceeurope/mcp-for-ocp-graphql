---
name: dev-workflow
description: Use when starting any change to mcp-for-ocp-graphql — starting a change, branching, running locally, writing a commit, opening a PR, bumping a version, or cutting a release. Covers per-topic worktrees, the branch + PR + CI flow, conventional commits, the release-please release-PR flow, what release-please owns (never hand-edit), and the release → PyPI chain.
---

# mcp-for-ocp-graphql Dev Workflow

## Step 0 — know your branch, every time

Before reading code to answer a question OR before editing, run `git status -sb`.
The checked-out tree is often a **stale topic branch**: reporting "the code does X"
from it is wrong if `main` already changed X. If HEAD is behind `origin/main`, say so
up front and answer against `origin/main` (`git grep … origin/main`,
`git show origin/main:<file>`), not the stale working tree.

## Parallel topics — one worktree per topic

A single checkout has one `HEAD`, so two sessions sharing one directory fight over the
branch. Use a **git worktree per topic** — each is its own directory with its own
checked-out branch, all backed by this repo's single `.git`.

**The one rule: never edit/develop on main; always a topic worktree.**

```bash
.claude/skills/dev-workflow/resources/worktree.sh new feat/<short-name>   # creates .worktrees/<name> off fresh origin/main
.claude/skills/dev-workflow/resources/worktree.sh list
.claude/skills/dev-workflow/resources/worktree.sh rm  feat/<short-name>    # removes the dir; branch stays
```

Then open `.worktrees/<name>` and work there. Install dev deps with `uv sync` inside the
worktree.

**Expect a spurious `M uv.lock` after any `uv sync`/`uv run`.** release-please bumps
`pyproject.toml`'s version but nothing bumps the `mcp-for-ocp-graphql` entry inside
`uv.lock`, so the lock sits behind (observed: lock `0.6.2` vs pyproject `0.12.0`) and every
uv invocation rewrites that one line. `git checkout -- uv.lock` before committing — do not
let it ride along in an unrelated PR, where it is pure noise and also triggers
`security-audit.yml`. Re-check `git status` right before `git push`/`gh pr create`, since
running the tests dirties it again. `.worktrees/` is gitignored, and the branch-guard hook is worktree-aware (it
gates each file by the branch of the worktree that owns it).

**A worktree is required, not optional:** the branch-guard hook makes the shared main
checkout read-only for edits (any branch), so all topic work happens in a
`.worktrees/<topic>` directory. The main checkout's HEAD is shared and a concurrent
session can switch it mid-task, landing your commit on the wrong branch; a worktree pins
one branch to one directory, which git enforces.

## The flow

```
.claude/skills/dev-workflow/resources/worktree.sh new feat/<short-name>  # 1. fresh worktree off origin/main
# open .worktrees/feat-<short-name> and work THERE
# ... make changes; before pushing run /simplify (or /code-review) on the diff ...
git push -u origin feat/<short-name>  # 2. push the branch
# 3. open a PR
# 4. CI must pass:
#      - ci.yml: `uv run pytest` (the fast suite), and `build-check`: `uv build` plus the
#        `twine check` of the publish action that release.yml pins. hatchling is pinned in
#        [build-system] requires. Bump it only through the Dependabot PR that runs this check.
#      - commitlint.yml: every commit is a conventional commit
#      - security-audit.yml: zizmor (workflow supply-chain lint) + pip-audit
#      (runs when .github/**, pyproject.toml, or uv.lock change)
#    Run the test suite locally before pushing: `uv run pytest` (and, after an
#    OpenCrane bump or corpus change, the opt-in `uv run pytest -m e2e`).
# 5. merge the PR to main
# 6. release-please (release.yml) opens/updates a rolling release PR (version + changelog + pins)
# 7. that release PR AUTO-MERGES once CI is green → tag vX.Y.Z + GitHub Release, and the
#      SAME release.yml run publishes mcp-for-ocp-graphql to PyPI (trusted publishing)
```

**There is NO per-PR preview environment.** You review on the diff + CI, not a preview URL.

Releases are automated by **release-please**. Write conventional commits; release-please
does all the version/changelog/tag work and the release PR auto-merges once its CI is
green. Your job is to commit correctly — never hand-bump anything, and normally not even
merge the release PR.

## Conventional commits (required)

| Prefix | Example | Version effect |
|---|---|---|
| `fix:` | `fix: reject subscriptions too` | **patch** |
| `feat:` | `feat: add transaction search` | **minor** |
| `feat!:` or a `BREAKING CHANGE:` footer | `feat!: drop stdio transport` | **major** |
| `docs:` `ci:` `chore:` `refactor:` `test:` `perf:` | `chore: bump dep` | no release |

`commitlint.yml` fails a PR whose commits don't conform (a mistyped type silently skips
the version bump). Subjects may lead with acronyms/proper nouns — `subject-case` is
disabled in `.commitlintrc.json`.

**Pick the type by what ships, not by what kind of edit it is:**

- Anything under `plugins/oc-platform-api/` — including skill content
  (`skills/*/SKILL.md`) — only reaches users through a plugin release, so changes there
  are `feat:` (or `fix:`), **never** `docs:`/`chore:`, even when the diff is pure prose.
- `reporting/` scripts are side artifacts of the project, not part of the released
  package/plugin — use `chore:` so they don't trigger a release.
- If a plugin change already merged with a no-release type, recover with an empty-diff
  `feat:` PR (`git commit --allow-empty`) describing the change so release-please cuts
  the release; merged commits on main can't be retyped.

## The release flow

```
commit feat:/fix:/feat!: to main
  → release.yml (release-please) maintains a rolling release PR that:
      - bumps the version in .release-please-manifest.json + pyproject.toml (release-type python)
      - regenerates CHANGELOG.md
      - writes the version into plugins/oc-platform-api/.claude-plugin/plugin.json
        and the portable plugins/oc-platform-api/plugin.json ($.version)
      - a follow-up step runs scripts/sync-plugin-version.sh to rewrite the
        `mcp-for-ocp-graphql==X.Y.Z` pin in plugins/oc-platform-api/.mcp.json and mcp.json,
        committed onto the PR branch
      - arms GitHub auto-merge (gh pr merge --auto --squash)
  → release PR auto-merges once CI is green → tag vX.Y.Z + GitHub Release, and IN THE SAME
      run release.yml's `publish` job (gated on `releases_created`) builds the wheel and
      publishes to PyPI via trusted publishing.
  → release.yml's `check-plugin-pin` job then calls plugin-pin-check.yml, which looks up
      every `mcp-for-ocp-graphql==X.Y.Z` pin under plugins/ on PyPI. The same workflow runs
      daily. A missing version opens one issue, and a passing run closes it.
```

The marketplace serves the plugin from `main`, so users get the new pin when the release PR
merges, before the publish. An open "Plugin pins a version of mcp-for-ocp-graphql that is
not on PyPI" issue means plugin users cannot start the server: publish that version first.

There is no separate `publish-pypi.yml` / `release: published` handoff — publish is a job
in `release.yml`.

When the `publish` job fails, the tag and the GitHub Release exist, but PyPI does not have
the version, and the `report-publish-failure` job opens an issue. Re-running the failed job
does not pick up a fix, because a re-run uses the workflow file of the failed commit. Fix the
cause on `main`, then dispatch the workflow from `main` with the tag:
`gh workflow run release.yml -f tag=vX.Y.Z`. That run skips release-please and publishes
the wheel built from the tag. Nothing is deployed: CI builds no Docker image and there is no hosted
instance. Users run the server locally, or self-host it from the `Dockerfile`.

One-time maintainer setup (see `release.yml` header): the `RELEASE_TOKEN` secret (PAT/App
token, Contents + PRs write) must exist; "Allow auto-merge" enabled with `commitlint`
required on `main`; and the PyPI trusted publisher's `workflow_ref` must point at
`release.yml`.

## release-please OWNS these — never hand-edit

- `CHANGELOG.md` — regenerated from commits.
- `pyproject.toml` `[project].version` — release-please python updater.
- `plugins/oc-platform-api/.claude-plugin/plugin.json` `version` — json updater.
- `plugins/oc-platform-api/plugin.json` `version` (the portable Codex manifest), json updater.
- `plugins/oc-platform-api/.mcp.json` and `mcp.json` `mcp-for-ocp-graphql==` pins, the sync step.
- `.release-please-manifest.json` — release-please's version STATE file (auto-managed).
- git tags `vX.Y.Z` + GitHub Releases — created on release-PR merge.

To change a version, land a conventional commit and let release-please bump.
`scripts/sync-plugin-version.sh` exists only for the workflow (and manual recovery with an
explicit version arg) — not for routine edits.

## Invariants enforced by hooks

- **No edits in the shared main checkout** — the PreToolUse branch-guard denies
  `Edit`/`Write` on any file in the primary checkout (and on `main`/`master` in any
  worktree). Edits are only allowed in a linked worktree on a topic branch.
- **Skill discovery** — the SessionStart reminder ensures this skill is invoked before
  any branch-touching action.
- **Wrap-up gate** — the Stop hook reviews whether this session's diff (or a learning)
  should update docs, `.claude/skills`, `.claude/hooks`, or `.github/workflows`.
- `.worktrees/` is gitignored.

## Red flags — stop

- About to describe "what the code does" without checking the branch → run `git status -sb`
  first; if HEAD is behind `origin/main`, reason about `origin/main`.
- About to edit in the shared main checkout, or `git switch -c` there instead of making a
  worktree → use `.claude/skills/dev-workflow/resources/worktree.sh new feat/<name>`. Before
  opening the PR, verify isolation: `git log --oneline origin/main..HEAD` shows only your commits.
- About to `git push` to `main` directly → branch instead.
- About to run a **Bash git command** (`git rm`, `git add`, `git commit`, `git checkout`) while
  working in a worktree → the branch guard only covers `Edit`/`Write`, **not Bash**, and your
  shell's cwd can silently be the shared main checkout (it resets between turns; `cd` does not
  persist). A `git rm` fired from the wrong directory stages the deletion on `main`.
  Always target the worktree explicitly — `git -C "$WORKTREE" rm …` — or run `pwd &&
  git branch --show-current` immediately before. If it did land on main:
  `git -C <main> restore --staged --worktree <path>`, then redo it with `-C`.
- About to hand-bump a version (pyproject, either plugin.json, the .mcp.json/mcp.json pins, manifest) → that's
  release-please's job; land a `feat:`/`fix:` commit.
- About to hand-cut a tag (`git tag vX.Y.Z`) or create a GitHub Release manually → merging
  the release PR does this, and only that path triggers the PyPI publish.
- About to write a non-conventional commit / PR title → `commitlint.yml` fails it and a
  wrong type silently skips the bump.
- About to edit `CHANGELOG.md` by hand → it's release-please-owned; write a good commit message.
