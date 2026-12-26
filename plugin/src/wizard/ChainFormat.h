// Checks a rig in Chain JSON form (schema/chain.schema.json) before we use it.
// Port of check_chain in prototype/wizard/formats.py; keep the two the same.
// One difference: IDs must fit an int, because the plugin stores them so.
// Allocates and parses JSON, so never call it on the audio thread.
#pragma once

#include <juce_core/juce_core.h>

namespace t3k::wizard {

struct CheckedChain {
  juce::var chain;             // a copy: every param present and in range
  juce::StringArray warnings;  // params we fixed
  juce::StringArray problems;  // wrong structure; `chain` is empty then
  bool ok() const { return problems.isEmpty(); }
};

CheckedChain checkChain(const juce::var& data);

}  // namespace t3k::wizard
