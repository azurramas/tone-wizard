# Plan: rig preview (Phase 2, task 4)

Written 2026-12-26 from reading the code. Part 1 of the split is built (`plugin/src/wizard/RigPreview.cpp`), part 2
isn't. It works out decision 2 in
`wizard-architecture.md`: hear a whole rig, then Apply or Cancel it.

## How it works

The plugin already has almost everything. A preset switch prepares captures in the background while the current rig
plays, then swaps under a 6 ms fade (`loadPreset`, `buildStagedPreset`, `applyPreset`). It only does that for captures
whose data is already in the preset (`planStagedEngines`). So we download first, put the data into the rig's tree,
and use the same path.

1. **Hear:** download the rig's captures (`fetchModelFromUrl`) on our own small thread pool. The current rig plays on.
2. Store the old rig, with its captures and gate settings, as the *base*. Prepare the new one, then swap.
3. **Hear another:** swap straight to it. The base stays the same.
4. **Apply:** push the base as one undo step and forget it. **Cancel:** swap back to the base.

A request number, as presets use (`presetStageGeneration`), makes sure only the last click counts.

## Keeping saves and undo on the old rig

- Every save, preset and undo step gets the chain from `captureChainSnapshot`. During a preview it returns the base,
  so one change covers them all.
- The gate is saved separately, with the parameters. `getStateInformation` and `savePreset` must write the base's gate
  values instead of the current ones.
- Undo only restores the chain. The step that Apply makes therefore also stores the gate, and undo and redo set it.
- That step keeps its captures, so undo works offline. The next Apply drops them from the older step, or
  64 undo steps could hold hundreds of MB.
- Hold and Range of the gate go to their defaults, as with a preset. All gate changes reach the DAW as ordinary
  parameter changes.

## What else can happen during a preview

The panel locks everything except the picker, input and output volume, and the tuner if it fits (tasks 9 and 10). The
rules below are the safety net for what a screen can't lock, such as a DAW or a MIDI pedal.

| Event | Behaviour |
|---|---|
| The user turns a knob or moves a block | Apply first, then do the edit: two undo steps |
| Undo or redo | Cancel the preview, nothing more |
| The user turns a gate knob | Keep previewing. Apply keeps the change, Cancel drops it |
| Preset, project load, reset | End the preview, then load |
| Trying a single tone from the browser | Apply first |
| Download fails | Keep the current rig, show the error on the card |
| Window closes | Cancel |

`pushChainHistory` runs before every chain edit, so the first row needs one hook, not 20.

## Split

1. **Swap, Apply, Cancel**, with saves, undo and gate, for rigs whose captures are in memory. Tested offline.
2. **Download** with progress, errors and "last click wins".

Our code goes in `plugin/src/wizard/`; upstream's `Processor.h`, `ProcessorHistory.cpp`, `ProcessorState.cpp` and
`ProcessorPresets.cpp` get a few lines each.

**Tests:** the current rig plays until the swap; no jump in the output at the swap; Cancel restores chain and gate
exactly; Apply is one undo step and undo needs no network; saving during a preview stores the old rig; two quick
clicks end on the second. `gapless_preset_tests.cpp` and `audition_tests.cpp` already have the helpers.

**To find out:** how much memory three rigs and the base take, and whether a running download can be stopped. Today it
can't: `fetchModelFromUrl` allows 30 s to connect and 2 minutes to read, so we would ignore a late result.

## Agreed with the author (2026-12-31)

1. During a preview, the picker is the only way out: Apply or Cancel. Chain, presets, undo, gate, tone knobs and pitch
   are locked on screen. Hear works on all three rigs, as often as you like. Should an edit get through, it applies
   the rig first.
2. Undo during a preview only cancels it.
3. A rig without a gate switches the user's gate off, so you hear the rig as designed. One click turns it back on.
