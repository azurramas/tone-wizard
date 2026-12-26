# Status

Where we are, for picking up in a new session. `PLAN.md` holds the plan; this file only tracks it.
Update it at the end of each task. Keep it under a page: replace old text, don't append a log.

**Now:** Phase 2. The unchanged plugin builds on the author's Mac; how, and what doesn't work yet:
`docs/wizard-architecture.md`, "Building on the author's Mac".
**Next:** the author reviews the branches in the table, in order.

| # | Phase 2 task (details: `PLAN.md` §9) | State |
|---|---|---|
| 1 | First build | in review: `1-first-build` |
| 2 | Own identity, next to the official plugin | in review: `2-own-identity` |
| 3 | Rig to chain | in review: `3-rig-to-chain` (from `main`) |
| 4 | Rig preview: hear, apply, cancel | |
| 5 | Level matching | |
| 6 | Descriptor and resolver in C++ | |
| 7 | Catalog limits | |
| 8 | Gemini and the key | |
| 9 | Panel design | |
| 10 | Panel | |
| 11 | Connect it all | |
| 12 | Refinement | |

Phase 3 adds the effects: reverb, delay, chorus, compressor.

**Open questions for the author**

- Agents for Phase 2: keep lead + reviewer, and add a designer at task 9?
- Task 5 needs a few seconds of dry guitar and bass.
- Please update the Command Line Tools before task 10: the UI's test app doesn't compile with the current ones.

**Good to know**

- Findings about the TONE3000 API and PresetBuilder: `prototype/NOTES.md`.
- Get 3 rigs: `cd prototype && .venv/bin/python tone_prompt.py "karnivool rhythm"` (needs `GEMINI_API_KEY`
  in `.env`; results go to `prototype/out/`, which git ignores). `--install` adds them to the plugin. The AI's instructions: `prompts/system.md`.
- Try a search: `python3.12 prototype/search.py "5150" --gear amp`. Tests: `cd prototype && .venv/bin/python -m unittest`.
- Work happens on stacked local branches, reviewed one by one before going into `main` (`CLAUDE.md`).
- Python: Homebrew's `python3.12` (the default `python3` is 3.10). Setup, in `prototype/`:
  `python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
