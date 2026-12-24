# Status

Where we are, for picking up in a new session. `PLAN.md` holds the plan; this file only tracks it.
Update it at the end of each task. Keep it under a page: replace old text, don't append a log.

**Now:** Phase 1 (Python prototype). Task 1 is done.
**Next:** task 2, the TONE3000 sign-in and search spike. Wait for the author's OK to start.

| # | Phase 1 task | State |
|---|---|---|
| 0 | Setup and Kickoff | done |
| 1 | Read PresetBuilder | done |
| 2 | Spike: sign-in + one search | next |
| 3 | Schemas + validation tests | |
| 4 | Resolver (offline) | |
| 5 | Gemini provider, first full run | |
| 6 | Preset writing, first listen | |
| 7 | Claude provider, evals, report | |
| 8 | Recipes / rerank, if needed | |

**Open questions for the author:** none.

**Good to know**

- Findings about the TONE3000 API and PresetBuilder: `prototype/NOTES.md`.
- Reviewed changes are committed straight to `main`; branches only for risky work.
- Python: use Homebrew's `python3.12` in a venv (the default `python3` is 3.10).
