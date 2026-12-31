# How the plugin works, and where Tone Wizard fits

Result of Phase 1.5 (2026-12-26). Read from the code, before anything was built. Points marked
_(guess)_ still have to be tried. Function names are given instead of line numbers, because upstream
merges move the lines.

## The sound path

`TONE3000Processor::processBlock` runs for every small slice of audio:

```
input gain → gate → pitch shift → CHAIN → stereo image → DC filter → fade → bass/mid/treble → output gain
```

- The chain is a list of blocks. A block is an amp or pedal capture (`NAM`), a cab or reverb (`IR`), or an
  empty slot (`INSERT`). Every block has input gain, EQ, output gain and mix. `processLane` runs them in order.
- There are four lists ("lanes"), for stereo rigs. A normal rig uses only the Left one. So do ours.
- Inside the chain, the sample rate is always 48 kHz, or a multiple of it with oversampling.
- Reverb captures from TONE3000 (gear type `space`) already work as `IR` blocks.

## Threads

| Thread | Does | Must never |
|---|---|---|
| Audio | `processBlock` | wait, allocate memory, touch files or network |
| Message (UI) | clicks, edits, preset changes | wait on the network |
| Loading pool (3) | downloads and prepares captures | hold the chain lock while preparing |
| Preset pool (low priority) | prepares the next preset while the current one plays | same |

One lock, `chainMutex`, protects the chain. The audio thread takes it too, so any code holding it must be
quick. The exception is a restore: the output is faded to silence first, and the audio thread then skips the
chain instead of waiting. Old captures are always deleted after the lock is released, because that is slow.

## Presets, undo and saving

All three use the same data: a `ChainSnapshot` tree, written by `captureChainSnapshot` and read by
`restoreChainSnapshot`. It's what `prototype/wizard/preset.py` already writes.

- **Switching presets is nearly gapless**, but only when the captures are already in memory. If they have to
  be downloaded, the output is silent meanwhile. After 2 s without progress the sound comes back with the
  missing blocks skipped, so you may hear a raw amp without its cab.
- **Undo covers the chain only.** Gate and main output level are ordinary plugin parameters, so undo
  doesn't bring them back.
- **Loading a preset resets every setting it doesn't list**, including the user's input gain and pitch shift.
- An unknown block type is read as `IR`. So the official plugin can't open presets that use our own effects.

## Decisions

### 1. Our own plugin, next to the official one (author's choice)

Upstream's build has the same name, plugin ID and data folder as the installed TONE3000, and its
`script/install-plugin.sh` deletes the installed copy. We changed the name, both 4-letter codes (`Twiz`, `Tnwz`),
bundle ID, LV2 address, data and log folders, and the install script. The author agreed to the codes on
2026-12-30; they must not change once it's installed. The plugin's folder names come from `kAppName` in
`AppData.h`, and `identity_tests.cpp` guards them.

### 2. "Hear" is a preview of a whole rig

Using preset loads for "hear" would add an undo step each time, and a DAW save would store the rig being
tried out. The plugin's own audition feature avoids both, but only for a single block. So we add the same
idea for a whole rig:

1. Download the captures while the current rig keeps playing. Show progress on the card.
2. Match the level (decision 3).
3. Swap, reusing the part of the preset code that prepares captures ahead. The captures are in memory by
   now, so there is no long silence. Loading it as a full preset would add an undo step and reset settings.
4. **Apply** keeps the rig as one undo step. **Cancel** or closing the window brings the old rig back.

During a preview, saves and undo describe the old rig. The preview changes only the chain and the gate, not
the user's input gain, main output or pitch shift. The rig's own `output_db` isn't used, because level
matching replaces it. Two traps:

- **The gate isn't part of the chain.** Saves during a preview must store the old gate settings, and undoing
  an Apply must bring them back.
- **Undo normally forgets the captures.** It stores settings only, so going back would download the old rig
  again, or fail offline. We keep the old rig's captures during a preview, and after Apply until the next one.

Captures are kept in memory only while their three options are on screen. The API terms don't allow a
stored catalog.

### 3. Levels are matched after the download, before you hear the rig

Why rigs differ now: amps and pedals are set to −18 dB using the loudness written in their file, and get no
correction if it isn't there. (With input calibration on, which is off by default, a pedal in front of an amp
follows other rules.) Cabs are turned down by a fixed 18 dB, and a quiet cab file is never raised.

The fix: play a short built-in guitar or bass recording through the rig in the background, measure how loud
it comes out, and set the output gain of its last capture. That gain is part of the chain, so undo, saves and
presets all include it.

- Rejected: listening to the user's playing, as the plugin's Auto Balance does. It takes 2 s of playing per
  rig, and the result depends on what is played.
- Limit: clean amps get louder with a hot guitar, while high-gain amps hardly do. The match is close, not exact.
- To find out: whether a second, silent copy of the processor can do the measuring _(guess: yes, the tests
  run it that way)_. That would avoid a second version of the chain's gain rules. It must use the same
  calibration settings.
- Needed from the author: a few seconds of dry guitar and bass.

### 4. The AI panel takes the tuner's place

A header button opens it over the chain area (1024×406). While a rig is previewed, everything but the
picker and the input and output volume is locked (`rig-preview-plan.md`). The cards list each rig's blocks, since the chain itself is hidden.
Rejected: a popup, which closes as soon as you touch a knob, and a side panel, which doesn't fit the fixed width.

- The panel's work stops when the plugin window closes; the plugin's design favours this. The last prompt and
  its finished options are kept in the processor, so they're there when you reopen it.
- AI requests get their own connection pool. In the shared one, a slow answer would hold up the tone
  browser and could stall closing the window. No redirects, so the key can't be passed on to another site.

### 5. Reuse sign-in and search, port the rest

`services.session` already does sign-in, search with our filters, and listing a tone's captures. Don't make a
second client, because the two would compete to refresh the same login. Missing, and ported from
`prototype/`: waiting after a 429, retrying dropped connections, the 30-request limit, the resolver, the
format checks and the Gemini call.

The Python and C++ resolvers must give the same answer for the same test files, so those files are shared.

### 6. The AI key doesn't go in the settings file

The plugin keeps its TONE3000 login as plain text in a settings file, which any program you run can read, and
which ends up in backups. Our key goes in the macOS Keychain. Windows needs its own version before a release.

### 7. Effects are new blocks in the chain, built last

One new block type, `EFFECT`, with a kind (reverb, delay, chorus, compressor). As blocks they can be moved, and
undo, mix and presets work as for the others. About 60 places in the code check the block type, so this is
the largest change to upstream's files. That's another reason to do it after the AI panel.

| Effect | Start from |
|---|---|
| Reverb | `juce::dsp::Reverb`: its size, damping and mix match ours |
| Delay | `juce::dsp::DelayLine` plus feedback and smooth time changes |
| Chorus | the same delay line, with a separate wobble per side for width |
| Compressor | our own small one: JUCE's has no soft knee, make-up gain or stereo link |

**We copy nothing from `Jamborinski/tone3000-plugin-effects`.** It has all four effects, but its default reverb
matches code that is now GPL, and the credit was removed. Its newer branch also removed GPL notices. It
prepares all its effects in every block (about 8 MB each for delay alone) and has bugs, including memory
allocation on the audio thread. The movable effect block is a good idea, and we write our own.

## Where our code goes

| Folder | Holds |
|---|---|
| `plugin/src/wizard/` | formats, resolver, rig conversion, level matching. No UI |
| `plugin/ui/wizard/` | panel, cards, AI connection, key storage |

New files have to be listed in `plugin/CMakeLists.txt`, `plugin/ui/NativeUi.cmake` and `test/CMakeLists.txt`.
Expect merge conflicts mostly in `Processor.h`, `PluginRoot.cpp` and, once we add effects, `processLane`.

## Building on the author's Mac

Tried on 2026-12-26: Apple M-series, macOS 26, Apple clang 14.0.3 and the macOS 13.3 SDK (Command Line Tools only,
no Xcode), CMake 4.5.2 and Ninja 1.13.2 from Homebrew.

```sh
export T3K_PUBLISHABLE_KEY=...   # the public one, from .env.example
cmake -B build -S . -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build --target TONE3000_Standalone   # about 80 s the first time
cmake --build build --target DspTests              # about 60 s
```

- Keep the key set while building, or put it in `.env`. CMake runs itself again when its files change, and without
  the key the new build can't sign in.
- **Works:** the standalone app and `DspTests` compile without changes, and Xcode isn't needed for them. The app
  opens, signs in and plays a capture (2026-12-30). All `DspTests` and `EqPinchTests` pass.
- **Doesn't compile: `UiTestbed`**, the UI's test app. It's a separate project (`plugin/ui/README.md`). A
  lambda in `SelfTests.cpp` captures a structured binding, which this compiler doesn't support yet (LLVM does since
  version 16). The panel (task 10) needs this app, so update the Command Line Tools before then.
- **The app and the tests use the data folder.** Creating a `TONE3000Processor`, as both do, writes to the log, may
  repair the data folder, and deletes locally loaded model files there that haven't been used for a week
  (`cleanLocalModelStash`). Since task 2 that's our own folder, so all tests can run. Never do it with an older build:
  it would use the official plugin's folder.
- The plugin and the prototype share `~/Library/Application Support/Tone Wizard`. The prototype keeps its login there.
- The installer scripts, the GitHub build and two Linux test scripts (`create-pkg.sh`, `script/installer`,
  `.github/workflows`, `test/e2e`, `test-linux-window-scale.sh`) still look for files named `TONE3000`, so they fail
  until we rename them. Nothing before a release needs them.
