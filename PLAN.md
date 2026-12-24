# PLAN.md — Tone Wizard

> **Tone Wizard** — AI tone assistant for guitar and bass: describe a sound, get 3 playable rigs
> built from real NAM captures on TONE3000. Free, open-source fork of the TONE3000 plugin.
>
> **Repo:** `tone-wizard`, a public GitHub fork of `tone-3000/tone3000-plugin` (MIT).
> Remotes: `origin` = our fork (all pushes and PRs), `upstream` = `tone-3000/tone3000-plugin`
> (pull updates only: `git fetch upstream && git merge upstream/main`). Submodules via
> `git submodule update --init --recursive`.

> Read this file fully before writing any code. It is the source of truth for scope,
> architecture and phase order. Work phase by phase; do not start a phase until the
> previous phase's acceptance criteria pass. When a decision here turns out to be wrong,
> update this file in the same commit that changes the code.

---

## 1. What we are building

A free, open-source guitar/bass amp-sim plugin (VST3 + Standalone, AU on macOS) where the
user describes a tone in plain language — e.g. _"Karnivool-like rhythm tone"_, _"Jamiroquai
bass setup"_, _"sparkly clean for chords"_ — and gets **3 complete signal-chain options**.
They switch between A/B/C while playing, apply one, then tweak knobs by hand or with
follow-up prompts ("less fizzy", "more like the Sound Awake era").

Inspiration: LAVA STUDIO's lavaOS 2.0 Copilot (3 chain presets from a spoken description)
and Positive Grid BIAS X (text-to-tone, full chain, conversational refine). Ours is a
desktop plugin built on open tech: Neural Amp Modeler (NAM) captures + IRs for amps/drives/cabs,
our own DSP blocks for everything else, and an LLM that assembles the chain.

**Primary user for v1: the author.** Optimize for working well for one guitarist, not for
onboarding strangers. Open-source from day one; polish later if people care.

### Project framing (read this before weighing trade-offs)

This is a **fun, free, open-source tool project — not a business.** Success = the author
enjoys building it, uses it to get tones faster, and others can use/fork it if they like it.

- Competitors existing (BIAS X, LAVA Copilot, ToneCraft, etc.) is **not** a reason to stop;
  there is no market share, moat or revenue to protect.
- Prefer reusing/forking open-source code over rebuilding, because it gets to the fun part
  (the AI tone engineer) faster — not for business reasons.
- No monetization, no paid tiers, no telemetry, no accounts of our own. Users bring their own
  AI key (Gemini free tier or Claude Haiku) and optionally their own TONE3000 account.
- Respect upstream projects: follow TONE3000 API terms and branding, keep license notices,
  contribute fixes back where sensible.
- Scope guard: if a feature isn't fun or useful to the author right now, it goes to §12.

### Non-goals (v1)

- No local LLM (Ollama etc.) and no bundled speech model. Voice = OS dictation
  (macOS Dictation, Windows Win+H) into the prompt text box.
- No hosted backend, no accounts of our own, no payments, no credits.
- No controlling third-party plugins (Neural DSP, Helix Native, etc.).
- No VST2 (SDK discontinued), no AAX.
- No audio "music-to-tone" matching (future idea, see §12).

---

## 2. Licensing & repo hygiene (do these in Phase 0)

- Project license: **MIT, same as upstream** (decided at Kickoff). Keep upstream's `LICENSE` and
  copyright notices. Don't copy GPL/AGPL code in without revisiting this choice.
- JUCE is licensed separately (AGPLv3 or JUCE's own commercial/free-tier terms). MIT covers our
  source; check JUCE's current terms before distributing binaries (Phase 5).
- Third-party code keeps its own notices: NeuralAmpModelerCore (MIT), any code borrowed
  from `tone-3000/tone3000-plugin` (MIT — keep its copyright notice in borrowed files),
  Eigen (MPL2), JUCE (AGPLv3 or JUCE's own licence).
- `.gitignore` must include `.env`, `.env.local`, build dirs, and the user cache dir.
- **Secrets**: LLM API keys live only in `.env` (dev) or the user settings file (runtime),
  never in the repo. The TONE3000 _publishable_ key (OAuth client_id) is safe to commit;
  a TONE3000 _secret_ key must never be used in client code.
- Provide `.env.example` with placeholder names only.

---

## 3. Tech stack

| Concern                           | Choice                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| --------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Plugin framework                  | **JUCE 8** (C++20), CMake. Targets: VST3, AU (macOS), Standalone. CLAP optional later via `clap-juce-extensions`.                                                                                                                                                                                                                                                                                                                                                                                                                            |
| Deliverables per OS               | **Windows:** `Tone Wizard.exe` (standalone) + `Tone Wizard.vst3`. **macOS:** `Tone Wizard.app` (standalone) + `.vst3` + `.component` (AU), universal binary (arm64 + x86_64). Linux optional later.                                                                                                                                                                                                                                                                                                                                          |
| Standalone specifics              | Audio/MIDI device settings dialog. macOS: enable microphone permission (`MICROPHONE_PERMISSION_ENABLED TRUE` + usage text in CMake) or audio input won't work. Windows: WASAPI out of the box; ASIO via Steinberg ASIO SDK (check its current license, GPLv3 option) when needed.                                                                                                                                                                                                                                                            |
| NAM playback                      | **NeuralAmpModelerCore** (git submodule) + Eigen.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| Base codebase (**decided: fork**) | **Fork `tone-3000/tone3000-plugin`** (MIT, native JUCE UI). It already has NAM/IR chains, reorder, per-block EQ/gain/mix, dual chains, undo/redo, presets, local files, TONE3000 browsing/OAuth, resampling to 48 kHz, oversampling, project state with embedded models. Also evaluate the community fork **`Jamborinski/tone3000-plugin-effects`** (MIT) as the base: it adds built-in noise gate, pitch shifter, stereo spread/doubler, tone stack, 6-band per-block EQs, oversampling and multi-core. Builds VST3/AU/CLAP/LV2/Standalone. |
| IR / cab                          | `juce::dsp::Convolution`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                    |
| Built-in FX                       | `juce::dsp` (IIR filters, Compressor, NoiseGate, Chorus, DelayLine, Reverb) — wrap each in our own block class.                                                                                                                                                                                                                                                                                                                                                                                                                              |
| UI                                | **If forking (default): native JUCE**, matching the existing codebase — add an AI panel component + option cards to its UI. Only if starting fresh: JUCE 8 WebView UI (HTML/CSS/JS via `juce::WebBrowserComponent`). See §8.                                                                                                                                                                                                                                                                                                                 |
| Effect references                 | JUCE `juce::dsp` + original code first (cleanest licensing). For ideas: ChowDSP `chowdsp_utils` / BYOD (BYOD is **GPLv3** — reference only unless the project goes GPL), Airwindows (check per-file license).                                                                                                                                                                                                                                                                                                                                |
| AI design references              | `mlresearcher101/tonellm` (MIT): text/reference audio → editable `.tone.json` descriptor → deterministic preset translator (targets Polychrome DSP; its mappings/system prompt are private). `TwelveTake-Studios/helix-stadium-mcp`: constrained tool operations over known gear + validated presets. ToneForge (MIT, AmpliTube agent): structured recipes with rationale.                                                                                                                                                                   |
| HTTP / JSON                       | `juce::URL` / `juce::WebInputStream`, `juce::JSON` (or nlohmann/json if JUCE's is too painful).                                                                                                                                                                                                                                                                                                                                                                                                                                              |
| LLM providers                     | **Gemini** (free tier for dev; e.g. `gemini-3.1-flash-lite`, `gemini-3.5-flash`) and **Claude** (`claude-haiku-5-5`). Behind one interface. Check current model IDs and API docs before implementing.                                                                                                                                                                                                                                                                                                                                        |
| Prototype (Phase 1)               | Python 3.11+ (3.12 in a venv), `google-genai`, `anthropic`, `jsonschema`.                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |

---

## 4. Core concept: the Chain JSON

Everything — AI output, presets, community recipes, undo history — is a Chain JSON.
The AI never touches audio; it only writes Chain JSON. Define a JSON Schema at
`schema/chain.schema.json` in Phase 0 and validate everywhere (Python and C++).

```json
{
  "schema_version": 1,
  "name": "Option A – Sound Awake-ish rhythm",
  "why": "Tight high-gain American amp with a boost, mid-forward EQ, light room.",
  "instrument": "guitar",
  "blocks": [
    {
      "type": "gate",
      "enabled": true,
      "params": { "threshold_db": -55, "release_ms": 80 }
    },
    {
      "type": "comp",
      "enabled": false,
      "params": {
        "threshold_db": -20,
        "ratio": 3,
        "attack_ms": 10,
        "release_ms": 120,
        "makeup_db": 0
      }
    },
    {
      "type": "nam",
      "enabled": true,
      "role": "drive",
      "source": { "kind": "local", "path": "drives/ts808_boost.nam" },
      "params": { "input_db": 0, "output_db": 0 }
    },
    {
      "type": "nam",
      "enabled": true,
      "role": "amp",
      "source": { "kind": "tone3000", "tone_id": 12345, "model_id": 67890 },
      "params": { "input_db": -3, "output_db": 0 }
    },
    {
      "type": "ir",
      "enabled": true,
      "source": { "kind": "local", "path": "irs/4x12_v30_sm57.wav" },
      "params": { "mix": 1.0, "low_cut_hz": 80, "high_cut_hz": 8000 }
    },
    {
      "type": "eq",
      "enabled": true,
      "params": {
        "low_cut_hz": 90,
        "low_shelf_db": 0,
        "mid_hz": 800,
        "mid_db": 2,
        "mid_q": 0.9,
        "high_shelf_db": -1,
        "high_cut_hz": 7500
      }
    },
    {
      "type": "chorus",
      "enabled": false,
      "params": { "rate_hz": 0.8, "depth": 0.3, "mix": 0.3 }
    },
    {
      "type": "delay",
      "enabled": true,
      "params": { "time_ms": 380, "feedback": 0.25, "mix": 0.08 }
    },
    {
      "type": "reverb",
      "enabled": true,
      "params": { "size": 0.3, "damping": 0.5, "mix": 0.1 }
    }
  ],
  "output_db": 0
}
```

Rules:

- Block order in the array = signal order. v1 allows any order but the UI/AI default is:
  `gate → comp → nam(drive)* → nam(amp) → ir → eq → chorus → delay → reverb`.
- Every param has a documented range in the schema; the loader **clamps** out-of-range
  values and logs a warning (never crash on bad AI output).
- `source.kind`: `local` (path relative to the user's library root) or `tone3000`.
- A NAM capture tagged "full rig" includes the cab → the AI should then omit the `ir` block.
- `why` is a one-sentence explanation shown on the option card.

---

## 5. Architecture (plugin)

```
PluginProcessor
 ├─ ChainEngine (audio thread, real-time safe)
 │    └─ vector<unique_ptr<Block>>  (Gate, Comp, NamBlock, IrBlock, Eq, Chorus, Delay, Reverb)
 ├─ ChainBuilder (background thread)  : Chain JSON → fully prepared ChainEngine
 ├─ atomic swap + ~30 ms crossfade between old/new engine; old engine destroyed off the audio thread
 ├─ Library        : scans local folder (.nam, .wav IRs), reads NAM metadata, caches index
 ├─ Tone3000Client : OAuth PKCE, global search, on-demand model download (reuse fork's code)
 ├─ AiAgent        : provider-agnostic tool-calling loop (background thread)
 │    ├─ GeminiProvider
 │    └─ ClaudeProvider
 ├─ RecipeStore    : recipes/*.json (shipped + user)
 └─ Settings       : provider, model, API keys, library path (user app-data dir, not repo)
PluginEditor
 └─ WebBrowserComponent hosting ui/ (HTML/JS), bound to parameters + native functions
```

Real-time rules (non-negotiable):

- Audio thread: no allocation, no locks, no file/network I/O, no JSON.
- Model loading, IR loading, resampling setup, `prepare()` all happen in ChainBuilder.
- NAM models are usually trained at 48 kHz: handle host sample-rate mismatch the way the
  TONE3000 plugin does (resampling container) — study their code.
- Report latency correctly (PDC) if any block adds latency.
- CPU: stacking several NAM models is expensive. Show CPU % in the UI; prefer one drive + one amp.

Host-automatable parameters (APVTS): master input gain, master output gain, and per-slot
macro knobs for the current chain (map each block's main params to a fixed set of slot
parameters, e.g. 10 slots × up to 6 params). Chain structure itself is state, saved in the
plugin state as the Chain JSON.

---

## 6. The AI agent

### Core principle: LLM describes, code resolves

The LLM never writes file paths, model IDs, effect types or parameter IDs it hasn't been given.
Two stages:

**Stage 1 — LLM → ToneDescriptor** (`schema/tone_descriptor.schema.json`, engine-independent):

```json
{
  "target": {
    "reference": "Karnivool-inspired rhythm",
    "instrument": "guitar",
    "role": "rhythm",
    "gain": "medium-high",
    "low_end": "tight",
    "high_end": "smooth",
    "mix_position": "forward"
  },
  "candidates": [
    {
      "style": "faithful",
      "why": "Closest to their recorded rig: tight American high-gain amp, V30 cab.",
      "amp": {
        "search": ["Peavey 5150", "EVH 5150"],
        "gain": "medium-high"
      },
      "drive": { "search": ["tube screamer boost"], "optional": true },
      "cab": { "search": ["4x12 V30"] },
      "effects": [
        { "type": "gate", "params": { "threshold_db": -45 } },
        { "type": "eq", "params": { "mid_hz": 800, "mid_db": 2 } },
        { "type": "reverb", "params": { "size": 0.25, "mix": 0.1 } }
      ]
    },
    { "style": "modern_tight", "...": "..." },
    { "style": "warm_vintage", "...": "..." }
  ]
}
```

The LLM receives: user prompt, tone profile, matching recipes, the **effect schema registry**
(allowed effect types + param ranges), and a short summary of what the library contains
(counts by role/make/tags — not the full list).

`search` lists are best first, later entries are fallbacks. No `cab` means "find an amp capture that
includes its cab". Full example: `schema/examples/karnivool.tone.json`.

**Stage 2 — deterministic resolver (code, testable, no LLM):** for each candidate, search the
library (and later TONE3000) with the descriptor's search terms, rank results, pick real files,
clamp params to the registry ranges, order blocks, emit 3 Chain JSONs.

**Optional Stage 3 — LLM rerank:** if the resolver has several close matches, send the LLM the
top ~5 real candidates per slot (trimmed rows) and let it choose. Still only real IDs.

Benefits: descriptors are saved alongside presets (`.tone.json`) and can be edited/re-resolved
without another LLM call; the resolver is unit-testable; switching engines/libraries doesn't
touch the tone reasoning.

### Flow

1. User prompt (+ current chain + descriptor if refining, + short history).
2. LLM → ToneDescriptor (validated against schema; one repair retry on error).
3. Resolver → 3 Chain JSONs (or 1 for refinements). If a slot finds nothing, fall back to the
   closest role match and say so in the card's `why`.
4. Optional rerank. Max 8 LLM/tool round-trips per request.

### Tools exposed to the model (used inside stages 1 and 3)

| Tool                                        | Purpose                                                                                                                                                         |
| ------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `find_recipes(query)`                       | Search `recipes/*.json` (artist/song/genre keywords). Check first.                                                                                              |
| `search_library(query, role?, instrument?)` | Let the LLM peek at what exists before writing search terms. Trimmed rows: `id, name, role, gear_make, gear_model, tags, gain_level, is_full_rig`. Max 20 rows. |
| `search_tone3000(query, gear?, tags?)`      | Global TONE3000 catalog search with the user's token (§7.1). Primary source from Phase 1. Trimmed rows, live calls only.                                        |
| `submit_descriptor(descriptor)`             | Stage 1 final answer.                                                                                                                                           |
| `choose_candidates(choices)`                | Stage 3 final answer (IDs from the provided shortlist only).                                                                                                    |

### Effect schema registry

Every built-in effect is a small C++ processor with a common interface
(`prepare / process / reset / setParameter(id, value)`) plus a metadata entry
(`type`, params with `min/max/default/unit`) in `schema/effects.json`. The same file drives
the C++ loader, the Python resolver, the UI knobs and the LLM prompt. Adding an effect =
add processor + one registry entry.

(Optional later: `web_search` for artist rig info — costs money on Claude; cache results as recipes.)

### System prompt essentials (write it in `prompts/system.md`, versioned)

- You are a guitar/bass tone engineer. Translate vibe/artist/song prompts into a tone spec
  (genre, gain level, EQ character, era, likely gear and close substitutes), then pick
  captures that exist in the provided search results only. Never invent capture IDs.
- Produce 3 _meaningfully different_ directions (e.g. "closest to the real rig",
  "tighter/modern", "warmer/vintage"), each with a one-line `why`.
- Gain staging: target sensible levels; don't stack high-gain drive into high-gain amp unless asked.
- Bass prompts: favor comp/EQ/filter blocks; clean amp captures; consider full-rig captures.
- Refinements: modify the current chain minimally; return 1 chain.

### Tone session profile (memory)

- Persist a small profile the agent always receives: guitar/bass, pickups (single/humbucker/
  active), tuning, typical use (rhythm/lead, recording/live), and learned preferences from
  refinements (e.g. "dislikes fizz", "wants tight low end", "prefers less gain than suggested").
- Stored in user settings; editable in the UI; included in every request (it's tiny).
- Every option card shows its sources: capture names, creator, origin (local/TONE3000), so
  choices are auditable and never hallucinated.

### Cost/latency guards

- Trim tool results to essential fields before sending to the model.
- Cache the system prompt + tool definitions (Anthropic prompt caching).
- Keep every request well under 100k tokens (Haiku 5.5 pricing jumps above that).
- Log per request to `logs/ai_usage.jsonl`: provider, model, input/output tokens, tool calls, latency.

### Providers

- One interface: `generate(messages, tools) -> {tool_calls | final}`.
- Gemini free tier is fine for development (note: free-tier prompts may be used by Google;
  paid tier and Claude API are not used for training by default). Show this note in Settings.
- Provider + model + key selectable in Settings; keys stored in the user settings file.

---

## 7. Tone sources

### 7.1 Primary: TONE3000 global search (the core of the idea)

The AI searches the **whole TONE3000 catalog** and builds full chains from what it finds. This is
the main source from Phase 1 onward, not an add-on.

- User signs in once with their own TONE3000 account (OAuth 2.0 + PKCE, localhost redirect).
  App registered on TONE3000's developer page; publishable key in the repo, no secret key in client.
- The resolver calls `/tones/search` live with the user's token: several queries per candidate
  slot (amp, drive, cab IR) built from the ToneDescriptor's search terms + gear filters.
- Results are trimmed (id, name, gear make/model/type, tags, creator) and ranked by the resolver;
  optional LLM rerank on a shortlist.
- Rules (TONE3000 API Terms, effective Nov 17, 2026): no stored search results, no catalog index,
  no prefetching, no bulk downloads. Models are downloaded only when the user auditions/applies an
  option. Show creator + TONE3000 branding on every tone shown.
- Respect rate limits (search is "heavily rate-limited"; default 100 req/min overall): cap queries
  per request, back off on 429.
- **Permission status:** search access for independent apps is not explicitly listed in the terms.
  Fine to build and use privately with the author's own account now. **Before any public release**,
  get written confirmation from TONE3000 (§14). Only if they say no: fall back to the user's
  favorites/downloads + trending/latest lists + the `select_tone` screen.
- Later option: audio-reference search via TONE3000's Tone2Vec endpoints (`POST /api/v1/embeddings`
  → `POST /api/v1/models/similar`) for "make it sound like this clip" (confirm independent access too).

### 7.2 Optional: local folder (offline testing, personal captures)

- User picks a library root folder. Subfolders are free-form; scanning is recursive.
- `.nam` files: read embedded metadata (name, gear_make, gear_model, gear_type, tone_type,
  input level calibration if present). Fall back to filename parsing.
- `.wav` files → IRs.
- Index cached at `<user-data>/library_index.json`; rescan button; incremental by mtime.
- Optional per-file user tags in `<library>/library.json` (e.g. `"tags": ["tight","modern","prog"]`,
  `"gain_level": "high"`). The AI benefits a lot from good tags — make editing them easy (Phase 4).
- Search v1: simple weighted keyword match over name/make/model/tags. Embeddings later (§12).

---

## 8. UI

**If forking (default):** implement the layout below as native JUCE components inside the existing
editor (new AI panel + option cards; reuse its chain view as the pedalboard). The WebView text
below applies only if Phase 1.5 picks a fresh project.

**Fresh-project approach:** JUCE 8 WebView. The editor is a `juce::WebBrowserComponent` loading `ui/index.html`
from embedded resources (no dev server in release builds; optional hot-reload dev server in debug).
Knobs/toggles bound to APVTS via JUCE's web relays (`WebSliderRelay`, `WebToggleButtonRelay`, …).
AI actions (`submitPrompt`, `applyOption`, `auditionOption`, `savePreset`) are native functions;
progress and results are pushed to JS as events.
Windows needs the WebView2 runtime (present on Win 10/11 by default) — handle the missing case
with a clear message.

**Layout (single window, resizable, ~1100×700 default):**

```
┌───────────────────────────────────────────────────────────────────────┐
│ Tone Wizard   [Provider: Haiku ▾]  [Library ▸]   CPU 12%   In ▮▮  Out ▮▮ │
├───────────────────────┬───────────────────────────────────────────────┤
│ PROMPT                │  OPTIONS                                      │
│ ┌───────────────────┐ │  ┌───────────┐ ┌───────────┐ ┌───────────┐     │
│ │ karnivool-like    │ │  │ A  ▶ hear │ │ B  ▶ hear │ │ C  ▶ hear │     │
│ │ rhythm tone       │ │  │ why…      │ │ why…      │ │ why…      │     │
│ └───────────────────┘ │  │ blocks…   │ │ blocks…   │ │ blocks…   │     │
│ [Generate] (🎤 = OS   │  │ [Apply]   │ │ [Apply]   │ │ [Apply]   │     │
│  dictation hint)      │  └───────────┘ └───────────┘ └───────────┘     │
│ history / refine chat │                                               │
├───────────────────────┴───────────────────────────────────────────────┤
│ PEDALBOARD  [Gate][Comp][Drive][AMP][IR][EQ][Chorus][Delay][Reverb]    │
│  click a block → its knobs below · bypass toggle · drag to reorder (P4)│
│  [Save preset] [Load] [Undo]                                          │
└───────────────────────────────────────────────────────────────────────┘
```

- "▶ hear" = instantly swap the live chain to that option (crossfaded) so the user hears it
  while playing. Apply = commit it to the pedalboard + undo history.
- Status line during generation: "Searching library… / Building options…" with cancel.
- Errors (no key, invalid key, rate limit, no captures found) shown inline, never modal.
- Style: dark, minimal, readable at a glance; no framework heavier than Preact.

---

## 9. Phases & acceptance criteria

> **Start with the Kickoff session below**, then Phase 1, task 1 (read and reuse Tone3000-PresetBuilder).

### Kickoff session — agree on the agentic approach (main session, no code)

Before any building, the main Claude Code session plans with the author and they agree on:

1. **The agent setup.** Candidate roles (Claude Code subagents in `.claude/agents/*.md`):
   - **Lead / planner (main session):** owns PLAN.md, splits work into small tasks, delegates,
     assembles the review summary and commit split for the author. Always the one talking to the author.
   - **Developer:** implements one small task at a time.
   - **Reviewer:** fresh-context review of the diff before the author sees it (correctness,
     real-time safety, readability, diff size, plan compliance). Never reviews its own code.
   - **Tester:** writes/runs unit tests and the eval-prompt runs; reports results.
   - **Designer:** UI/UX for the AI panel and option cards (Phase 3 onward only).
     The main session proposes which roles are worth it **now** (suggested start: lead + developer +
     reviewer; tester folded into developer until the eval suite exists; designer only in Phase 3),
     explains the trade-off (more agents = more tokens and more coordination), and waits for the
     author's decision. Revisit at each phase start.
2. **Rules every agent follows:** everything in CLAUDE.md and §13 — no agent commits or pushes;
   small diffs; one idea per change; the author reviews everything before it's committed.
3. **The task list for Phase 1**, broken into PR-sized steps, agreed with the author.

- ✅ Accept: agreed setup recorded in this section; agent definition files written in the first
  small change (reviewed like any other diff).
  > **Order change after competitor review:** do **Phase 1 (Python prototype) first**, then the
  > **fork-or-fresh decision (Phase 1.5)**, and only then Phase 0's C++ skeleton. The AI's chain
  > quality is the riskiest assumption and the only real differentiator; prove it before building
  > any audio code. If the prototype's picks aren't clearly useful, stop or rethink.

#### Kickoff outcome (agreed 2026-12-24)

- **Agents for Phase 1:** lead (main session, also writes the code) + `reviewer`
  (`.claude/agents/reviewer.md`, read-only). Tester: reconsider at task 7. Developer: reconsider in
  Phase 2. Designer: Phase 3. Revisit at each phase start.
- **Agent models** (revisit with the agents):

  | Agent | Model |
  |---|---|
  | Lead, reviewer, designer | Opus 5.6 |
  | Tester | Sonnet 5.6 |
  | Developer | Sonnet 5.6 by default; Opus 5.6 for audio-thread or threading code, or after a failed attempt |

  The lead picks the developer's model per task and names it in the review summary. The author can
  overrule it. Fable 5.2 only for a problem Opus is stuck on, and only if the author agrees.
- **License:** MIT. **First LLM provider:** Gemini. **Presets:** all 3 options, without
  embedded models (changed after task 1; to be confirmed in task 6).
- **Phase 1 tasks**, one reviewable change each:
  0. Setup: record this agreement, fix plan mismatches, add the reviewer.
  1. Read PresetBuilder; summarize what we reuse (no code).
  2. Spike: TONE3000 sign-in + one search; record fields and rate limits. Stop if blocked.
  3. Schemas (descriptor, chain, effects registry) with validation and clamping tests.
  4. Resolver: descriptor → 3 chains, tested offline with made-up fixtures.
  5. Gemini provider: prompt → descriptor, usage logging. First end-to-end run.
  6. Preset writing for all 3 options. Check that the plugin downloads the models. First listening check.
  7. Claude provider, eval prompts, side-by-side report.
  8. Recipes and LLM rerank, only if the report shows they're needed.
- **Noted for Phase 1.5:** the fork already has a noise gate, block EQ, pitch shift and stereo
  spread, so trim Phase 2 accordingly.

### Phase 0 — Skeleton & decisions (no audio quality work yet)

- Repo layout (below), CMake + JUCE 8 + NAM core submodule building on macOS and Windows.
- Empty plugin builds as VST3 + Standalone (+ AU on mac) and loads in a DAW.
- `LICENSE` (MIT, already there from upstream), `.gitignore`, `.env.example`, README stub, `schema/chain.schema.json`.
- GitHub Actions workflow building Windows (`.exe` + `.vst3`) and macOS (`.app` + `.vst3` + `.component`) artifacts.
- ✅ Accept: plugin opens in Reaper (or any DAW); standalone `.exe` runs on Windows and standalone `.app`
  runs on macOS with working guitar input; schema validates the example in §4.
- Later (pre-release, not MVP): macOS signing + notarization (otherwise Gatekeeper blocks the `.app`;
  users can right-click → Open), Windows installer (Inno Setup/NSIS), optional code signing.

### Reference: `tlennon-ie/Tone3000-PresetBuilder` (MIT) — reuse, don't re-invent

Existing project close to our Phase 1: Python (stdlib only), TONE3000 REST API v1 with OAuth 2.0
PKCE (publishable key, localhost redirect, token refresh), catalog search, and a writer for binary
`.t3kpreset` files (JUCE ValueTree format, reverse-engineered from the plugin) saved into the
TONE3000 presets folder, so generated chains can be **heard immediately** in the TONE3000 plugin.
Chains: pedal → amp → cab → outboard → reverb (reverb as IR). Also ships a Claude skill and an
offline rig memory for ~80 artists. Not affiliated with TONE3000. Missing vs our goal: 3 contrasting
options, refinement, tone profile, Gemini, descriptor/resolver design, time-based effects.
(Optional, author's choice: try its Claude skill by hand. Not required.)

### Phase 1 — Python prototype of the AI (prove the idea cheaply)

> **Task 1 (first PR): read PresetBuilder's code** (API client: endpoints, fields, rate limits;
> `.t3kpreset` writer; rig-memory/recipe format; SKILL.md) and write a short summary in the review
> of what we reuse. Default: reuse its OAuth/search client + preset writer (vendored or as a
> dependency, MIT notice kept) and its rig memory as starter recipes
> (gear knowledge only: drop its stored TONE3000 capture IDs and always search live). Then the spike below is just
> "confirm the reused client works with my account".

- `prototype/` CLI: `python tone_prompt.py --provider gemini|claude "karnivool rhythm"`
  (source = TONE3000 global search by default; `--library <folder>` for offline/local testing).
- **First task (spike):** TONE3000 OAuth sign-in from the CLI (browser opens once, token stored in
  the user config dir, refresh supported) + one `/tones/search` call. Record in this file whether
  search works with an independent key, response fields available, and rate-limit behaviour.
- Implements TONE3000 search client (trimmed rows, no caching, rate-limit backoff), recipe lookup,
  Stage 1 (LLM → ToneDescriptor), Stage 2 (resolver querying TONE3000 per slot), optional Stage 3
  rerank, schema validation, usage logging. Local-folder scan as a secondary source.
- Output lists each chosen tone with name, creator and a tone3000.com link, **and writes all 3
  options as `.t3kpreset` without embedded models**: the plugin downloads a preset's models when the
  author opens it, which respects §7.1. If that fails in testing, write only the option the author
  picks, with models embedded. Adapts PresetBuilder's writer, so the author can load them
  in the TONE3000 plugin and actually hear them. Effects the plugin doesn't have yet (delay,
  chorus, etc.) are listed as notes in the output until Phase 2 adds them.
- **Checking it without guitar gear** (the author is often away from gear):
  - _Automated:_ unit tests (resolver, schema validation, clamping), a `--dry-run` mode with recorded
    API responses so tests run without network, and the eval report (valid? real tones? 3 distinct
    options? sensible gear for the prompt? cost?).
  - _Read-check:_ the report lists every pick with gear make/model, creator and tone3000.com link,
    so the author can judge "is a 5150 a sensible pick for Karnivool?" from a laptop or phone.
  - _Listen with only a laptop + headphones:_ put a free guitar DI recording on a track in any DAW
    (or the plugin's standalone with file playback if available), load the generated `.t3kpreset`
    files in the TONE3000 plugin, and switch between them. Keep 2–3 DI clips in
    `prototype/di_clips/` (clean chords, palm-muted riff, bass line) for consistent comparisons.
  - _Later option:_ a `render` command that runs a DI clip through the chosen chain offline and
    writes WAVs (needs a Python NAM runtime that supports the A2 format; check before building).
- Optional experiment: Tone2Vec audio search (`POST /api/v1/embeddings` → `POST /api/v1/models/similar`)
  with a short isolated guitar clip; compare the found amps with text-search picks.
- Writes `out/<prompt>.tone.json` (descriptor) + 3 chain JSONs. `--resolve-only <file.tone.json>`
  re-runs the resolver without an LLM call.
- Unit tests for the resolver (fixed library fixture + fixed descriptors → expected chains).
- `prototype/eval_prompts.txt` with ~15 prompts (see §11). A script runs them all on both providers
  and writes a side-by-side markdown report (chains + token cost).
- ✅ Accept: for most eval prompts both providers return 3 schema-valid, distinct full chains built
  from real TONE3000 tones found by global search; author judges which provider picks better.
- If the spike shows search is blocked (403) for independent keys: stop and tell the author before
  building further; the decision on how to proceed is theirs.
- Quality check: author builds the same tones by hand for 5 prompts and compares blind
  (someone else switches). The AI chains should be a usable starting point most of the time.

### Phase 1.5 — Study the fork (half a day of reading, no coding)

> **Decided: we fork `tone-3000/tone3000-plugin`** (repo `tone-wizard`). Option B (fresh
> project) is no longer planned; the notes below stay for reference. This phase is now: read the
> codebase, write a short architecture summary for the author, and adjust Phases 2/3 to fit it.

- Read `tone-3000/tone3000-plugin` (MIT, JUCE): NAM playback, resampling, IR, chain model,
  presets, OAuth, catalog search UI, how its UI is built (native JUCE vs WebView).
- Option A — **Fork it (current default)** (keep MIT notices) and add: Chain JSON import/export
  mapped onto its existing chain/preset model, an "effect" block type driven by
  `schema/effects.json`, the AI panel + option cards. Saves most of Phase 2 and the
  OAuth/download work for TONE3000. Start by reading `plugin/src/Processor.cpp`,
  `ProcessorState.cpp`, `ProcessorPresets.cpp`, the chain/block classes in `plugin/include/`,
  the chain views in `plugin/ui/`, and `plugin/docs/`.
- Option A2 — fork **`Jamborinski/tone3000-plugin-effects`** instead if its added gate/EQ/tone
  stack/spread code is solid and close to upstream (check how far behind upstream it is).
- Option B — **Fresh project** (this plan as written), borrowing code where useful.
- If forking: the JUCE licensing question follows the upstream setup (MIT code + JUCE); the
  license is MIT, same as upstream (§2).
  Phases 0 and 2 shrink to "build the fork on Win/mac + add missing effect blocks"; §8 UI is
  implemented in native JUCE inside the existing editor.
- Also open a GitHub discussion/issue asking the maintainers whether an optional AI layer
  would be welcome upstream or better as a separate fork.
- Also decide whether to cherry-pick anything from `Jamborinski/tone3000-plugin-effects`.
- Record the architecture summary here and adjust Phases 2/3 accordingly.

### Phase 2 — Audio engine

- All block types from §4 implemented as real-time-safe blocks.
- ChainBuilder + atomic swap + crossfade. Load a chain JSON from disk via a temporary button.
- Sample-rate handling for NAM, PDC, CPU meter.
- ✅ Accept: loading Phase-1 chain JSONs sounds right, swapping chains while playing has no clicks or
  dropouts, no allocations on the audio thread (verify with a debug allocator check or sanitizer).

### Phase 3 — AI inside the plugin (MVP complete)

- Port the agent loop to C++ (`AiAgent` + Gemini/Claude providers), background thread, cancel support.
- Web UI per §8: prompt box, 3 option cards with ▶ hear / Apply, pedalboard with knobs, settings
  (provider, model, key, library path), presets save/load, undo.
- TONE3000 global search wired into the plugin's AI agent (reuse the fork's OAuth/download code;
  our search client from Phase 1 ported to C++). Models downloaded only when ▶ hear / Apply.
- Refinement prompts operate on the current chain.
- Chain JSON saved in plugin state (reopening the DAW project restores the tone).
- ✅ Accept: author can say/type a prompt in the DAW, audition A/B/C live, apply one, tweak, refine
  with "less fizzy", save, and reload the project with the tone intact.

### Phase 4 — Quality of life

- Tag editor for library files, drag-to-reorder blocks, more blocks (envelope filter, octaver,
  wah/filter, tremolo), recipe authoring ("save this chain as a recipe").
- Starter `recipes/` (10–20) written by the author.

### Phase 5 — Public release readiness (only when the author wants to release)

TONE3000 global search is already in the plugin from Phase 3 (via the fork's existing OAuth and
download code + our search client). This phase is about sharing it with others:

- Send the §14 questions to TONE3000 and record the answers. Must be confirmed before release:
  independent access to `/tones/search` (and Tone2Vec endpoints if used), and whether "user asked
  for 3 options and clicked ▶ hear" counts as a user request to download those models.
- If TONE3000 says no to search for independents: ship with the fallback (user's favorites/
  downloads + trending/latest + `select_tone` screen) and keep global search for the author's
  private build only if TONE3000 allows that.
- Branding/cross-promotion: logo, link to tone3000.com, creator + TONE3000 branding on every
  tone shown (Design Requirements). Rename the fork; README credits.
- Packaging: macOS signing/notarization, Windows installer, release builds via GitHub Actions.
- ✅ Accept: written OK from TONE3000 (or fallback shipped), branding compliant, installers work.

---

## 10. Repo layout

**Fork layout:** upstream code stays where it is (`plugin/`, `libs/`, `test/`, etc.); touch it
minimally. Our additions live in clearly separate places, e.g. `prototype/` (Python, Phase 1),
`schema/`, `prompts/`, `recipes/`, and our C++ under a dedicated folder/namespace inside the
plugin source (e.g. `plugin/src/wizard/`, `plugin/ui/wizard/`). Exact C++ locations are decided in
Phase 1.5 after reading the code. The tree below was written for a fresh project and is only a
guide to the _kinds_ of modules we add:

```
/CMakeLists.txt
/LICENSE  /README.md  /PLAN.md  /.env.example  /.gitignore
/schema/chain.schema.json
/prompts/system.md
/recipes/*.json
/prototype/            (Phase 1, Python)
/src/
   PluginProcessor.*  PluginEditor.*
   engine/   ChainEngine.* ChainBuilder.* blocks/*.{h,cpp}
   library/  Library.* NamMetadata.*
   ai/       AiAgent.* Provider.h GeminiProvider.* ClaudeProvider.* Tools.*
   tone3000/ Tone3000Client.* OAuth.*          (reuse/extend the fork's code)
   state/    ChainJson.* Settings.* Presets.* RecipeStore.*
/ui/          index.html  app.js  styles.css  (embedded at build time)
/libs/        NeuralAmpModelerCore (submodule), JUCE (fetched by CMake)
/tests/       schema tests, clamping tests, block DSP tests (GoogleTest), agent tests with mocked provider
```

---

## 11. Eval prompts (start list — extend over time)

Guitar: karnivool-like rhythm tone · Tool "Lateralus" heavy riff tone · John Mayer clean blues ·
90s alt-rock fuzz rhythm · Nile Rodgers funk clean · Gilmour solo tone · modern djent tight rhythm ·
sparkly clean for chords · AC/DC crunch · shoegaze wall of sound.
Bass: Jamiroquai bass setup · Motown warm fingerstyle · modern metal bass grind · funk slap bright.
Refine: "less fizzy", "more low-mid punch", "make it more 80s".

For each: chains valid? references real files? 3 distinct directions? plausible to a guitarist?
tokens/cost? Keep results in `prototype/reports/` to compare prompt/model changes over time.

---

## 12. Future ideas (not v1)

- Embedding-based "sounds like" search: render a standard DI through each capture, compute audio
  embeddings (e.g. CLAP), enable text→sound and reference-audio→capture matching ("music-to-tone").
  Fine for the user's **local** library. Doing it for the TONE3000 catalog would need their
  written permission (terms forbid caching/mirroring the catalog).
- Optional Whisper (whisper.cpp base model, ~142 MB) push-to-talk inside the plugin.
- Optional Ollama provider for fully offline use.
- Community recipe sharing via PRs; OpenRouter as a third provider; CLAP format.

---

## 14. Questions to send TONE3000 (required before public release; doesn't block private use)

Email support@tone3000.com:

> Hi TONE3000 team — I'm building a free, non-commercial, open-source guitar/bass plugin based on
> NAM (likely a fork of the TONE3000 plugin). Users describe a tone in plain language and an LLM
> (using the user's own API key) builds several chain options from their local NAM/IR files.
> I'd like to optionally integrate TONE3000 with each user's own account. Questions about the
> Nov 17, 2026 API Terms:
>
> 1. Does a free open-source hobby plugin qualify for the independent tier even if an LLM
>    generates tone-search queries and ranks results?
> 2. May an independent integration call `/tones/search` with the user's token when the user
>    explicitly asks for a tone, or must public catalog discovery go through `select_tone`?
> 3. May the plugin fetch the user's favorited/downloaded/created tones and rank them with an LLM?
> 4. Does the no-caching rule cover search-result metadata during a session, and files of
>    models the user has auditioned/applied?
> 5. If the user asks for 3 options and clicks "hear" on one, does that count as a user request
>    to download that option's models?
> 6. May tone IDs, attribution and creator license info be stored in presets/DAW project state?
> 7. Any restriction on sending tone metadata (names, tags, gear) to an LLM provider the user
>    chose with their own key?
> 8. Are the independent design + cross-promotion requirements enough for public release?
>    I'll use each user's own OAuth token, keep creator attribution, download only on user
>    request, and clearly brand the integration. Thanks!

Record the answers here when they arrive.

---

## 13. Working agreements for the coding agent

### Review-first workflow (the author reviews every change — this matters to them)

The author wants to actively take part by reviewing every change carefully. Optimize for
**small, easy-to-understand diffs**, not for speed.

**Local work (default):**

- **Never `git commit` or `git push` on your own.** Do the work in the working tree, then stop.
- Work on **one small task at a time** (one concern: one block type, one tool, one UI component,
  one bug). If a task grows, stop and propose splitting it before continuing.
- When done, give a **review summary**: what changed and why, files touched (grouped by
  purpose), anything risky or worth a closer look, how you tested it, and what you did _not_ do.
- Then **propose a commit split**: a list of commits, each with a message and the exact files/
  hunks it contains, ordered so each commit builds on its own. Wait for the author.
- Only after the author says so: stage and commit exactly as agreed (or let the author do it).
  Push only when explicitly asked.

**Remote work (PRs/MRs):**

- **One idea per PR matters more than the line count.** One clear 450-line change beats three
  half-split 150-line PRs that don't make sense on their own.
- Size: **aim for 200–400 changed lines** of hand-written code; **soft maximum ~500**. Above that,
  either split into a **stack of small PRs** that each make sense alone (e.g. schema → resolver →
  UI) or explain in the PR why it can't be split sensibly.
- Counting: tests **count, but at reduced weight** (roughly half). Generated files, lockfiles,
  vendored code and large fixtures don't count. Report the split in the PR, e.g.
  "320 lines code + 180 lines tests".
- PR description: what & why (2–4 lines), how to review (suggested file order), how it was
  tested, screenshots/audio notes for UI or DSP changes, follow-ups left for later.
- Open PRs as drafts unless asked otherwise; never merge.

**Keeping diffs readable (both modes):**

- Never mix refactors/renames/formatting with behavior changes — separate commits/PRs.
- No drive-by reformatting of upstream (TONE3000) files; touch upstream files minimally and put
  new code in our own files/folders, which also keeps upstream merges easy.
- Dependency bumps, submodule updates, generated files and large data/fixtures go in their own
  commits, clearly labelled, so the author can skim them.
- Prefer clear, explicit code over clever code; comment the _why_ in DSP and AI-agent logic.
- Explain anything non-obvious (real-time safety, DSP math, OAuth, JUCE idioms) in the review
  summary in plain language — the author wants to understand it, not just approve it.

### Other rules

- Run the build + tests before handing work over for review.
- Never block the audio thread; if unsure whether something is RT-safe, assume it isn't.
- Check current docs (JUCE 8 WebView API, Gemini & Anthropic tool-calling APIs, TONE3000 API)
  rather than relying on memory; note any deviation from this plan here.
- Ask the author before: changing the Chain JSON schema in a breaking way, adding a dependency,
  or changing the license.
