# Status

Where we are, for picking up in a new session. `PLAN.md` holds the plan; this file only tracks it.
Update it at the end of each task. Keep it under a page: replace old text, don't append a log.

**Now:** Phase 1 (Python prototype). Task 6 is done: the presets load in the plugin and the author likes the rigs.
**Next:** task 7, now only a check of five new kinds of prompt (bass, lead, fuzz, crunch). The author chose to skip
the Claude provider and model comparison for now. Then close Phase 1 and start Phase 1.5.

| # | Phase 1 task | State |
|---|---|---|
| 0 | Setup and Kickoff | done |
| 1 | Read PresetBuilder | done |
| 2 | Spike: sign-in + one search | done |
| 3 | Schemas + validation tests | done |
| 4 | Resolver (offline) | done |
| 5 | Gemini provider, first full run | done |
| 6 | Preset writing, first listen | done |
| 7 | Check five new kinds of prompt (Claude and comparison skipped) | next |
| 8 | Recipes / rerank, if needed | |

**Open questions for the author:** none.

**Good to know**

- Findings about the TONE3000 API and PresetBuilder: `prototype/NOTES.md`.
- Get 3 rigs: `cd prototype && .venv/bin/python tone_prompt.py "karnivool rhythm"` (needs `GEMINI_API_KEY`
  in `.env`; results go to `prototype/out/`, which git ignores). `--install` adds them to the plugin. The AI's instructions: `prompts/system.md`.
- Try a search: `python3.12 prototype/search.py "5150" --gear amp`. Tests: `cd prototype && .venv/bin/python -m unittest`.
- Reviewed changes are committed straight to `main`; branches only for risky work.
- Python: Homebrew's `python3.12` (the default `python3` is 3.10). Setup, in `prototype/`:
  `python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
