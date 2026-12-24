# Prototype notes

Facts we checked, so nobody has to look them up again. "Untested" means read in code or docs only.

## Reusing Tone3000-PresetBuilder (task 1)

Read at commit `87c7d74` of `tlennon-ie/Tone3000-PresetBuilder` (MIT, Python stdlib only). Its code is one
2,000-line script, `t3k.py`, which exits the process on most errors. So: adapt the useful parts into
small modules with its MIT notice, rather than vendor or depend on the whole script.

| Part | Decision |
|---|---|
| OAuth sign-in (PKCE, localhost callback, refresh) | Written ourselves in task 2, following the plugin's `OAuth.cpp` |
| Binary preset writer and reader | Adapt; test the reader on `resources/factory-presets` |
| Search and model listing | Write our own; use its parameters as reference |
| Preferences, templates, installers, packaging | Skip |
| Rig memory (80 artists) | Skip for now: no Karnivool, Jamiroquai, Nile Rodgers or Motown |

Don't copy these behaviours:

- It writes its login into the plugin's own settings file. Ours stays separate.
- It saves tokens without restricting file permissions. Ours should be readable by the user only.
- It doesn't retry a rate-limited (429) search.
- It takes a tone's first model unless told otherwise. See "Model choice" below.
- It downloads and embeds every model when building a preset. See "Presets" below.

## TONE3000 API

From https://www.tone3000.com/api and https://www.tone3000.com/api/terms, read 2026-12-24.

- Limit: 100 requests/minute by default. Search is "heavily rate-limited", with no number given.
  429 and Retry-After behaviour isn't documented, and normal replies carry no rate-limit headers.
- Search: `GET /api/v1/tones/search`, `page_size` max 25. Filters include `gears`, `tags`, `makes`,
  `format`, `architecture`, `verified`. Sort: `best-match`, `trending`, `newest`, `oldest`,
  `downloads-all-time`.
- Gear types: `amp` (needs a cab), `amp-cab` (complete), `cab`, `pedal`, `outboard`, `space`.
- Terms list what independent apps use, and search is not on that list. Private use may work, but a
  public release needs TONE3000's OK (PLAN.md §14).
- Models: download only when the user asks. Don't cache or bundle the catalog. Keep creator names.
- The API docs and terms say nothing about sending tone data to an LLM.

### Search test (task 2, 2026-12-24)

- **Search works** with the community publishable key and the author's account: two searches, both
  status 200 in about 0.5 s. We still don't know the search limit, so the client backs off on 429.
- Fields per tone: `id`, `title`, `description`, `tags`, `makes`, `gear`, `format`, `license`, `url`,
  `user`, `images`, `models_count`, `a1_models_count`, `a2_models_count`, `custom_models_count`,
  `irs_count`, `downloads_count`, `favorites_count`, `is_favorite`, `user_id`, and
  `created_at`/`updated_at`/`published_at`.

For the resolver (task 4):

- `makes` and `tags` are often empty, even on good matches. Match on the title too, and don't
  require tags.
- `best-match` isn't sorted by popularity. Use `downloads_count` as one ranking signal.
- An amp capture can already include a boost pedal (tags like `boosted`, `ts808-boost`). Don't add a
  drive in front of those.
- Cab packs can be huge (one had 208 IRs), so picking a model by name matters most there.

## Model choice (gap in the plan)

A tone is a pack: it can hold many models, for example one per gain setting. Search returns tones, so
the resolver also has to pick a model inside each one, using a second request (`/models?tone_id=`).
One amp, drive and cab for 3 options is 9 searches plus up to 9 model lists, about 18 requests.
The first real run took 15. Worst case, when nearly every search fails, is 45 searches plus the model
lists, so `tone_prompt.py` stops at 30 requests and keeps the options it has finished.

Listing models (works for amps, pedals and cab IRs, tested 2026-12-24):

- `GET /api/v1/models?tone_id=`, `page_size` max 300 (default 10). Models come in the owner's order.
- Leave out `architecture`: NAM then defaults to A2, the format the plugin plays, and the plugin leaves
  it out for cab IRs too.
- Useful fields: `id`, `name`, `size`, `architecture_version` (null for IRs). There is no gain field, so
  the resolver reads the gain from the name.

## Gemini (task 5, checked 2026-12-24)

- We use the Interactions API, which Google recommends over the older `generateContent`. Docs:
  https://aistudio.google.com/docs/interactions
- It stores requests by default (1 day on the free tier). We send `store: false`.
- It accepts our descriptor schema as is, but ignores `maxLength`, so we still check every answer.
- Default model `gemini-3.5-flash-lite` (author's choice, free tier): about 6 s and 1,100 tokens in,
  1,800 out per prompt. Free daily limits are only shown at https://aistudio.google.com/rate-limit.
- First run, "karnivool rhythm": 3 distinct rigs from real captures, but no Peavey 5150 as the "faithful"
  amp, unlike our hand-written example. Compare models in task 7.
- The resolver ignores a pedal's own settings, so it can pick a high-drive capture for a light boost.

## Presets

- The plugin still reads the older format PresetBuilder writes, and converts it (`PresetFile.h`,
  `ChainSnapshotMigration.h`).
- Models don't have to be embedded. If they're missing, the plugin downloads them when the preset is
  loaded, if the user is signed in there (`queueActiveModelLoad`, `ProcessorHistory.cpp`). Untested.
- Decided: write all 3 options without models, so each downloads only when the author opens it.
  Test this in task 6. Fallback: write only the picked option, with its models embedded.
- The plugin lowers short cab IRs by 18 dB. PresetBuilder adds 7.7 dB back; check by ear in task 6.
- One plugin EQ can't do a low cut and a low shelf together, nor a high cut and a high shelf
  (`BlockEq.cpp`). Our `eq` allows both, so the preset writer (task 6) must use the EQs of two blocks,
  or drop one and say so.
- Whatever opens a chain's `local` files must check that the path stays inside the library folder.
  The schema doesn't.
