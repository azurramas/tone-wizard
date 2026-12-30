// Hear a whole rig, then keep it or go back. See the contract at previewRig
// in Processor.h, and docs/rig-preview-plan.md for the reasons.
//
// It reuses the preset switch: engines are built ahead while the current rig
// plays, then swapped in under a short mute (ProcessorPresets.cpp). What's
// new is `rigPreviewBase`: the user's own rig, which saves and undo keep
// describing until the preview is applied.
#include "Processor.h"
#include "Rig.h"

namespace {

// The gate's settings travel with a rig as a child of its ChainSnapshot, by
// parameter ID, in real units. Only trees in this file and undo steps made
// here have it.
const juce::Identifier kGateTag("RigGate");
constexpr const char* kGateParams[] = {"gateEnabled", "gateThreshold", "gateRelease", "gateHold", "gateRange"};

void dropCaptures(juce::ValueTree snapshot) {
  for (auto lane : snapshot)
    for (auto block : lane)
      for (const char* bytes : {"ModelCache", "LocalImage"})
        block.removeChild(block.getChildWithName(bytes), nullptr);
}

juce::ValueTree currentGate(const juce::AudioProcessorValueTreeState& parameters) {
  juce::ValueTree gate(kGateTag);
  for (const char* id : kGateParams)
    gate.setProperty(id, parameters.getRawParameterValue(id)->load(), nullptr);
  return gate;
}

bool hasCapture(const juce::ValueTree& block) {
  for (const auto& cached : block.getChildWithName("ModelCache"))
    if (cached["modelId"] == block["activeModelId"])
      if (const auto* bytes = cached["data"].getBinaryData())
        return !bytes->isEmpty();
  return false;
}

}  // namespace

bool TONE3000Processor::previewRig(const t3k::wizard::Rig& rig) {
  if (!rig.ok())
    return false;
  for (const auto& block : rig.chain.getChildWithName("ChainBlocks"))
    if (!hasCapture(block))
      return false;

  juce::ValueTree chain = rig.chain.createCopy();
  juce::ValueTree gate(kGateTag);
  for (const char* id : kGateParams) {
    const auto* param = parameters.getParameter(id);
    gate.setProperty(id, param->convertFrom0to1(param->getDefaultValue()), nullptr);
  }
  gate.setProperty("gateEnabled", rig.gate ? 1.0f : 0.0f, nullptr);
  if (rig.gate) {
    gate.setProperty("gateThreshold", rig.gate->thresholdDb, nullptr);
    gate.setProperty("gateRelease", rig.gate->releaseMs, nullptr);
  }
  chain.appendChild(gate, nullptr);
  stageRig(chain, false);
  return true;
}

bool TONE3000Processor::applyRigPreview() {
  {
    juce::ScopedLock lock(chainMutex);
    if (isRigSwapPending() && !pendingRigSwap.cancels)
      return false;  // what plays now isn't the rig the user picked last
    if (!endRigPreview())
      return false;
    bumpChainRevision();
  }
  updateHostDisplay(ChangeDetails{}.withProgramChanged(true));  // no preset is active any more
  return true;
}

bool TONE3000Processor::cancelRigPreview() {
  juce::ValueTree base;
  {
    juce::ScopedLock lock(chainMutex);
    const bool pending = isRigSwapPending();
    if (pending && pendingRigSwap.cancels)
      return true;  // on its way back already
    base = rigPreviewBase;
    if (!base.isValid()) {
      if (pending)
        supersedeStagedPreset();  // not heard yet, so there's nothing to undo
      return pending;
    }
  }
  stageRig(base, true);
  return true;
}

bool TONE3000Processor::isPreviewingRig() const {
  juce::ScopedLock lock(chainMutex);
  return rigPreviewBase.isValid();
}

// The rig's version of loadPreset.
void TONE3000Processor::stageRig(const juce::ValueTree& rig, bool cancels) {
  auto staged = std::make_shared<StagedPreset>();
  staged->generation = supersedeStagedPreset();
  staged->rig = rig;
  staged->cancelsRigPreview = cancels;
  staged->requestedAtMs = juce::Time::getMillisecondCounter();

  if (isAudioActive() && !isNonRealtime() && juce::MessageManager::getInstanceWithoutCreating() != nullptr) {
    juce::ScopedLock lock(chainMutex);
    staged->engines = planStagedEngines(rig);
    if (!staged->engines.empty())
      pendingRigSwap = {staged->generation, cancels};
  }

  if (staged->engines.empty())
    spliceRig(*staged);
  else
    presetStagePool.addJob([this, staged] { buildStagedPreset(staged); });
}

// The rig's version of applyPreset. Message thread.
void TONE3000Processor::spliceRig(StagedPreset& staged) {
  ChainEditFade editFade(*this, kSwitchFadeSeconds);

  Lane retired;  // destroyed after the lock; see restoreChainSnapshot
  {
    juce::ScopedLock lock(chainMutex);
    pendingRigSwap = {};
    juce::ValueTree base = rigPreviewBase;
    if (staged.cancelsRigPreview && !base.isValid())
      return;  // an edit applied the rig while we were getting ready to go back
    if (!base.isValid())
      base = captureRigStep();

    stagedEngines = &staged.engines;
    retired = restoreChainSnapshot(staged.rig);  // clears rigPreviewBase
    stagedEngines = nullptr;
    rigPreviewBase = base;
  }
  retired.clear();

  restoreRigGate(staged.rig);
  if (staged.cancelsRigPreview) {
    // Only now: a DAW saving from another thread meanwhile still finds the
    // user's own gate in the base.
    juce::ScopedLock lock(chainMutex);
    rigPreviewBase = {};
    bumpChainRevision();
  }
  editFade.releaseWhenChainLoadsSettle();
}

bool TONE3000Processor::endRigPreview() {
  if (!rigPreviewBase.isValid())
    return false;
  if (isRigSwapPending() && pendingRigSwap.cancels)
    supersedeStagedPreset();  // there's no going back any more
  chainHistory.forEachState(dropCaptures);
  chainHistory.push(rigPreviewBase, {});
  rigPreviewBase = {};
  activePresetId.clear();
  activePresetName.clear();
  return true;
}

juce::ValueTree TONE3000Processor::captureRigStep() const {
  juce::ValueTree snapshot = captureChainSnapshot(true);
  snapshot.appendChild(currentGate(parameters), nullptr);
  return snapshot;
}

juce::ValueTree TONE3000Processor::captureHistoryStep(const juce::ValueTree& target) {
  if (!target.getChildWithName(kGateTag).isValid())
    return captureChainSnapshot();
  // `target` is about to be restored, so it still needs its captures.
  chainHistory.forEachState([&target](const juce::ValueTree& state) {
    if (state != target)
      dropCaptures(state);
  });
  return captureRigStep();
}

juce::ValueTree TONE3000Processor::rigPreviewSnapshot(bool includeModelData) const {
  juce::ValueTree snapshot = rigPreviewBase.createCopy();
  snapshot.removeChild(snapshot.getChildWithName(kGateTag), nullptr);
  if (!includeModelData)
    dropCaptures(snapshot);
  return snapshot;
}

void TONE3000Processor::restoreRigGate(const juce::ValueTree& snapshot) {
  const juce::ValueTree gate = snapshot.getChildWithName(kGateTag);
  if (!gate.isValid())
    return;
  for (const char* id : kGateParams) {
    auto* param = parameters.getParameter(id);
    param->beginChangeGesture();
    param->setValueNotifyingHost(param->convertTo0to1(gate[id]));
    param->endChangeGesture();
  }
}

void TONE3000Processor::storeOwnGate(const juce::ValueTree& params) const {
  juce::ScopedLock lock(chainMutex);
  const juce::ValueTree gate =
      rigPreviewBase.isValid() ? rigPreviewBase.getChildWithName(kGateTag) : currentGate(parameters);
  for (const char* id : kGateParams)
    params.getChildWithProperty("id", id).setProperty("value", gate[id], nullptr);
}
