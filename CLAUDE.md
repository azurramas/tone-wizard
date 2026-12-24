# CLAUDE.md — Tone Wizard

Tone Wizard: describe a guitar/bass tone, get 3 playable rigs built from real NAM captures on
TONE3000. Open-source fork of the TONE3000 plugin. Plan and scope live in `PLAN.md` — read it
before starting any task. This file holds the rules that apply in every session.
`STATUS.md` says where we are and what's next: read it first, update it at the end of each task.

## Repo facts

- This repo (`tone-wizard`) is a GitHub fork of `tone-3000/tone3000-plugin`.
- Remotes: `origin` = our fork; `upstream` = TONE3000's repo (fetch/merge updates only).
- **PRs always target our own fork (`<author>/tone-wizard`), never `tone-3000/tone3000-plugin`.**
  GitHub defaults the base repository to upstream on forks — always check it.
- The `gh` CLI is not installed: don't try to open PRs. When a PR is wanted, push the branch only
  if the author asks, and write the PR title + description for the author to paste.
- Keep upstream files minimally changed; our code lives in our own folders (see PLAN.md §10).
- Keep upstream's MIT LICENSE and copyright notices.

## Project start and agents

- In the very first session, the main session does no coding: it runs the Kickoff in PLAN.md §9,
  proposes the agent setup (lead, developer, reviewer, tester, designer — only the ones worth it
  now), explains the trade-offs, and waits for the author to agree. Revisit at each phase start.
- The main session always talks to the author and owns the plan; subagents work on single tasks.
- Every subagent follows all rules in this file. No agent commits or pushes. A reviewer never
  reviews its own work.

## Review-first workflow (most important)

The author reviews every change and wants small, easy-to-understand diffs.

Exception for the Python prototype (`prototype/`, Phase 1): the author reviews the schemas, the AI prompts
and the results, and skims the rest. The reviewer agent still checks every code change; point out anything
that affects the author's account, money or files. The author still approves every commit.

- **Never commit or push on your own.** Do the work, then stop and hand it over for review.
- **One small task at a time.** If it grows beyond one concern, stop and propose a split first.
- **After each task, give a review summary**: what changed and why, files grouped by purpose,
  risky spots worth a closer look, how you tested it, what you deliberately left out. Explain
  anything non-obvious (DSP, real-time safety, JUCE idioms, OAuth) in plain language.
- **Then propose a commit split**: commit messages plus the exact files/hunks for each, ordered
  so each commit builds. Commit only what the author approves; push only when asked.
- **PRs (remote work):** one idea per PR — this matters more than line count. Aim for 200–400
  changed lines of hand-written code, soft max ~500; above that, split into a stack of small PRs
  or explain why it can't be split sensibly. Tests count at about half weight; generated files,
  lockfiles, vendored code and big fixtures don't count. State the split ("320 code + 180 tests").
  Draft PRs with a "how to review" file order. Never merge.
- The same size guidance applies to each local review chunk and each proposed commit.
- Never mix refactors/renames/formatting with behavior changes. No drive-by reformatting.
- Keep edits to upstream TONE3000 files minimal; put new code in our own files/folders.
- Dependency/submodule bumps, generated files and big fixtures go in separate, labelled commits.

## Engineering rules

- Run the build and tests before handing work over.
- Never block the audio thread (no allocation, locks, I/O or JSON on it). If unsure, assume not RT-safe.
- Never commit secrets (`.env`, API keys). The TONE3000 publishable key is fine; secret keys never.
- Check current docs (JUCE, Gemini/Anthropic APIs, TONE3000 API and terms) instead of memory.
- Ask before: breaking schema changes, adding dependencies, changing the license.
