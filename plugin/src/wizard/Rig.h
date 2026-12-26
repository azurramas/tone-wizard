// Turns a checked rig into what the plugin plays: a ChainSnapshot tree, as
// undo and presets use, plus gate settings. Port of build_preset in
// prototype/wizard/preset.py; schema/examples/rig-cases.json holds both to
// the same answers. One difference: a rig without an amp or pedal, or with a
// local file, is refused here. Allocates, so never call it on the audio thread.
//
// Known limit, in both versions: the rig's eq is stored on the last blocks,
// so switching one of those off also switches off its part of the eq.
#pragma once

#include <map>
#include <optional>

#include <juce_data_structures/juce_data_structures.h>

#include "ChainFormat.h"

namespace t3k::wizard {

// The gate is an ordinary plugin parameter, not part of the chain tree. A
// rig sets only these two. Whoever applies it must put gateHold and
// gateRange back to their defaults, as loading a preset does.
struct Gate {
  float thresholdDb;
  float releaseMs;
};

struct Rig {
  juce::ValueTree chain;       // for TONE3000Processor::restoreChainSnapshot
  std::optional<Gate> gate;    // empty: the gate is off
  juce::StringArray notes;     // what the plugin can't play yet, for the user
  juce::StringArray problems;  // why there is no rig; `chain` is invalid then
  bool ok() const { return problems.isEmpty(); }
};

// The tone each picked model came from, as TONE3000 sent it, by model ID.
// Its "models" holds just the picked one.
using Captures = std::map<int, juce::var>;

// The rig's output_db isn't used: level matching will replace it. `checked`
// must have passed checkChain.
Rig buildRig(const CheckedChain& checked, const Captures& captures);

}  // namespace t3k::wizard
