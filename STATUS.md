# Status

Where we are, for picking up in a new session. `PLAN.md` holds the plan; this file only tracks it.
Update it at the end of each task. Keep it under a page: replace old text, don't append a log.

**Now:** Phase 1 (Python prototype) is done. A prompt gives 3 rigs as plugin presets, and the author likes them.
The Claude provider, the model comparison and task 8 were skipped: not needed for now.
**Next:** Phase 1.5, study the plugin's code and plan the effects, level matching and AI panel. Wait for the
author's OK to start.

| # | Phase 1 task | State |
|---|---|---|
| 0 | Setup and Kickoff | done |
| 1 | Read PresetBuilder | done |
| 2 | Spike: sign-in + one search | done |
| 3 | Schemas + validation tests | done |
| 4 | Resolver (offline) | done |
| 5 | Gemini provider, first full run | done |
| 6 | Preset writing, first listen | done |
| 7 | Check five new kinds of prompt (Claude and comparison skipped) | done |
| 8 | Recipes / rerank, if needed | skipped |

**Open questions for the author:** none.

**Good to know**

- Findings about the TONE3000 API and PresetBuilder: `prototype/NOTES.md`.
- Get 3 rigs: `cd prototype && .venv/bin/python tone_prompt.py "karnivool rhythm"` (needs `GEMINI_API_KEY`
  in `.env`; results go to `prototype/out/`, which git ignores). `--install` adds them to the plugin. The AI's instructions: `prompts/system.md`.
- Try a search: `python3.12 prototype/search.py "5150" --gear amp`. Tests: `cd prototype && .venv/bin/python -m unittest`.
- Reviewed changes are committed straight to `main`; branches only for risky work.
- Python: Homebrew's `python3.12` (the default `python3` is 3.10). Setup, in `prototype/`:
  `python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt`.
