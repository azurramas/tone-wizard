// Rig preview: hear a whole rig, then apply it or go back (previewRig in
// Processor.h). The model URLs are fake, so any rig that comes back loaded
// did so from the bytes we kept, without the network.
#include "Processor.h"
#include "chain_test_helpers.h"
#include "wizard/Rig.h"

#include <gtest/gtest.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <mutex>
#include <thread>
#include <vector>

namespace {

using t3k::wizard::Gate;
using t3k::wizard::Rig;

constexpr int kBlock = 256;

juce::ValueTree chainOf(const juce::String& name, int seed, const char* nam, const char* ir) {
  juce::ValueTree lane("ChainBlocks");
  lane.appendChild(makeNamBlockTree("amp-" + name, seed, seed * 100, nam), nullptr);
  lane.appendChild(makeIrBlockTree("cab-" + name, seed + 1, seed * 100 + 1, ir), nullptr);
  juce::ValueTree chain("ChainSnapshot");
  chain.appendChild(lane, nullptr);
  return chain;
}

Rig rigA() {
  Rig rig;
  rig.chain = chainOf("a", 11, "a2-am-test-2.nam", "cab-ir-test-2.wav");
  rig.gate = Gate{-55.0f, 120.0f};
  return rig;
}

// Without a gate.
Rig rigB() {
  Rig rig;
  rig.chain = chainOf("b", 21, "a2-amp-test.nam", "cab-ir-test-2.wav");
  return rig;
}

const LaneIds kOwn{"amp-own", "cab-own"}, kA{"amp-a", "cab-a"}, kB{"amp-b", "cab-b"};

void pumpMessages(int ms = 10) { juce::MessageManager::getInstance()->runDispatchLoopUntil(ms); }

struct RigPreviewTest : testing::Test {
  RigPreviewTest()
      : presets(juce::File::getSpecialLocation(juce::File::tempDirectory)
                    .getChildFile("rig-preview-tests-" + juce::Uuid().toString())) {
    presets.createDirectory();
    proc.setPresetStoreForTesting(presets);
    proc.setPlayConfigDetails(2, 2, kFs, kBlock);
    proc.prepareToPlay(kFs, kBlock);
    proc.restoreFromTree(chainOf("own", 1, "a2-amp-test.nam", "cab-ir-test.wav"));
    EXPECT_TRUE(waitForChainLoaded(proc));
    setOwnGate();
  }
  ~RigPreviewTest() override { presets.deleteRecursively(); }

  void set(const char* id, float value) {
    auto* param = proc.parameters.getParameter(id);
    param->setValueNotifyingHost(param->convertTo0to1(value));
  }
  void setOwnGate() {
    set("gateEnabled", 1);
    set("gateThreshold", -42);
    set("gateRelease", 80);
    set("gateHold", 100);
    set("gateRange", 40);
  }

  // The tone blocks that play now, without the empty slots after them.
  static LaneIds tones(TONE3000Processor& p) {
    LaneIds ids = laneOf(p.getChainState(-1), "chain");
    ids.erase(std::remove(ids.begin(), ids.end(), "+"), ids.end());
    return ids;
  }
  static void expectGate(TONE3000Processor& p, float on, float threshold, float release, float hold, float range) {
    const auto value = [&p](const char* id) { return p.parameters.getRawParameterValue(id)->load(); };
    EXPECT_EQ(value("gateEnabled"), on);
    EXPECT_NEAR(value("gateThreshold"), threshold, 0.1f);
    EXPECT_NEAR(value("gateRelease"), release, 0.5f);
    EXPECT_NEAR(value("gateHold"), hold, 0.5f);
    EXPECT_NEAR(value("gateRange"), range, 0.5f);
  }
  static void expectOwnRig(TONE3000Processor& p) {
    EXPECT_TRUE(waitForChainLoaded(p)) << "the captures should come from memory";
    EXPECT_EQ(tones(p), kOwn);
    expectGate(p, 1, -42, 80, 100, 40);
  }
  static void expectRigA(TONE3000Processor& p) {
    EXPECT_TRUE(waitForChainLoaded(p)) << "the captures should come from memory";
    EXPECT_EQ(tones(p), kA);
    expectGate(p, 1, -55, 120, 20, 80);  // hold and range at their defaults
  }
  bool isOn(const juce::String& id) {
    const juce::var state = proc.getChainState(-1);
    for (const auto& block : *state["chain"].getArray())
      if (block["blockId"].toString() == id)
        return static_cast<bool>(block["params"]["enabled"]);
    return false;
  }
  bool canUndo() { return static_cast<bool>(proc.getChainState(-1)["canUndo"]); }

  juce::File presets;
  ChainTestProcessor proc;
};

TEST_F(RigPreviewTest, CancelBringsBackTheRigAndItsGate) {
  ASSERT_TRUE(proc.previewRig(rigA()));
  EXPECT_TRUE(proc.isPreviewingRig());
  expectRigA(proc);

  ASSERT_TRUE(proc.cancelRigPreview());
  EXPECT_FALSE(proc.isPreviewingRig());
  expectOwnRig(proc);
  EXPECT_FALSE(canUndo()) << "a cancelled preview leaves no trace";
  EXPECT_FALSE(proc.cancelRigPreview());
  EXPECT_FALSE(proc.applyRigPreview());
}

TEST_F(RigPreviewTest, ApplyIsOneUndoStepWithTheGate) {
  ASSERT_TRUE(proc.previewRig(rigA()));
  ASSERT_TRUE(proc.applyRigPreview());
  EXPECT_FALSE(proc.isPreviewingRig());
  expectRigA(proc);

  ASSERT_TRUE(proc.undoChain());
  expectOwnRig(proc);
  EXPECT_FALSE(canUndo());
  ASSERT_TRUE(proc.redoChain());
  expectRigA(proc);
  ASSERT_TRUE(proc.undoChain());
  expectOwnRig(proc);
}

TEST_F(RigPreviewTest, HearingAnotherRigKeepsTheSameWayBack) {
  ASSERT_TRUE(proc.previewRig(rigA()));
  ASSERT_TRUE(proc.previewRig(rigB()));
  ASSERT_TRUE(waitForChainLoaded(proc));
  EXPECT_EQ(tones(proc), kB);
  EXPECT_EQ(proc.parameters.getRawParameterValue("gateEnabled")->load(), 0.0f) << "a rig without a gate";
  ASSERT_TRUE(proc.cancelRigPreview());
  expectOwnRig(proc);
}

TEST_F(RigPreviewTest, SavesDescribeTheOwnRig) {
  ASSERT_TRUE(proc.previewRig(rigA()));
  juce::MemoryBlock project;
  proc.getStateInformation(project);
  const juce::String preset = proc.savePreset("saved during a preview")["id"].toString();

  ChainTestProcessor reopened;
  reopened.setStateInformation(project.getData(), static_cast<int>(project.getSize()));
  expectOwnRig(reopened);

  ChainTestProcessor other;
  other.setPresetStoreForTesting(presets);
  ASSERT_TRUE(other.loadPreset(preset));
  expectOwnRig(other);

  expectRigA(proc);  // saving doesn't disturb the preview

  ASSERT_TRUE(proc.applyRigPreview());
  proc.getStateInformation(project);
  reopened.setStateInformation(project.getData(), static_cast<int>(project.getSize()));
  expectRigA(reopened);
}

TEST_F(RigPreviewTest, EditingARigAppliesItFirst) {
  ASSERT_TRUE(proc.previewRig(rigA()));
  ASSERT_TRUE(waitForChainLoaded(proc));
  ASSERT_TRUE(proc.setBlockParam("cab-a", "enabled", 0));
  EXPECT_FALSE(proc.isPreviewingRig());
  EXPECT_EQ(tones(proc), kA);
  EXPECT_FALSE(isOn("cab-a"));

  ASSERT_TRUE(proc.undoChain());  // the edit
  expectRigA(proc);
  EXPECT_TRUE(isOn("cab-a"));
  ASSERT_TRUE(proc.undoChain());  // the rig
  expectOwnRig(proc);
  EXPECT_FALSE(canUndo());
}

TEST_F(RigPreviewTest, UndoAndRedoOnlyCancel) {
  ASSERT_TRUE(proc.setBlockParam("cab-own", "enabled", 0));
  ASSERT_TRUE(proc.undoChain());
  EXPECT_FALSE(canUndo());

  ASSERT_TRUE(proc.previewRig(rigA()));
  EXPECT_TRUE(canUndo()) << "undo is the way back, even with an empty history";
  ASSERT_TRUE(proc.undoChain());
  expectOwnRig(proc);

  ASSERT_TRUE(proc.previewRig(rigA()));
  ASSERT_TRUE(proc.redoChain());
  expectOwnRig(proc);
  ASSERT_TRUE(proc.redoChain()) << "the redo from before the preview is still there";
  EXPECT_FALSE(isOn("cab-own"));
}

TEST_F(RigPreviewTest, RedoGoesThroughRigsAndEdits) {
  ASSERT_TRUE(proc.previewRig(rigA()));
  ASSERT_TRUE(proc.applyRigPreview());
  ASSERT_TRUE(proc.setBlockParam("cab-a", "enabled", 0));
  ASSERT_TRUE(proc.undoChain());
  ASSERT_TRUE(proc.undoChain());
  expectOwnRig(proc);
  ASSERT_TRUE(proc.redoChain());
  expectRigA(proc);
  EXPECT_TRUE(isOn("cab-a"));
  ASSERT_TRUE(proc.redoChain());
  expectRigA(proc);
  EXPECT_FALSE(isOn("cab-a"));
}

TEST_F(RigPreviewTest, TheGateKnobsDontEndThePreview) {
  ASSERT_TRUE(proc.previewRig(rigB()));
  set("gateEnabled", 1);
  EXPECT_TRUE(proc.isPreviewingRig());
  ASSERT_TRUE(proc.cancelRigPreview());
  expectOwnRig(proc);

  ASSERT_TRUE(proc.previewRig(rigB()));
  set("gateEnabled", 1);
  set("gateThreshold", -33);
  ASSERT_TRUE(proc.applyRigPreview());
  expectGate(proc, 1, -33, 50, 20, 80);
}

TEST_F(RigPreviewTest, TryingAToneAppliesTheRigFirst) {
  ASSERT_TRUE(proc.previewRig(rigA()));
  const juce::String tone =
      R"({"id": 77, "title": "Try", "format": "ir", "models": [{"id": 770, "name": "cab", "model_url": ")" +
      juce::URL(testFile("cab-ir-test.wav")).toString(false) + R"("}]})";
  ASSERT_TRUE(proc.beginAudition(tone, "cab-a"));
  EXPECT_FALSE(proc.isPreviewingRig());
  ASSERT_TRUE(proc.cancelAudition());
  expectRigA(proc);
  ASSERT_TRUE(proc.undoChain());
  expectOwnRig(proc);
}

TEST_F(RigPreviewTest, ResetEndsThePreview) {
  ASSERT_TRUE(proc.previewRig(rigA()));
  ASSERT_TRUE(proc.resetToDefault());
  EXPECT_FALSE(proc.isPreviewingRig());
  EXPECT_TRUE(tones(proc).empty());
  ASSERT_TRUE(proc.undoChain());
  expectOwnRig(proc);
}

TEST_F(RigPreviewTest, OnlyTheNewestRigStepKeepsItsCaptures) {
  const auto rig = [](const juce::String& name, int seed) {
    Rig out;
    out.chain = chainOf(name, seed, "a2-amp-test.nam", "cab-ir-test.wav");
    return out;
  };
  for (const auto& next : {rig("c", 31), rig("d", 41)}) {
    ASSERT_TRUE(proc.previewRig(next));
    ASSERT_TRUE(proc.applyRigPreview());
  }
  juce::ValueTree history("History");
  proc.chainHistoryForTesting().forEachState([&](const juce::ValueTree& state) { history.appendChild(state.createCopy(), nullptr); });
  ASSERT_EQ(history.getNumChildren(), 2);
  const auto hasCaptures = [](const juce::ValueTree& state) {
    return state.getChildWithName("ChainBlocks").getChild(0).getChildWithName("ModelCache").isValid();
  };
  EXPECT_FALSE(hasCaptures(history.getChild(0)));
  EXPECT_TRUE(hasCaptures(history.getChild(1)));
}

TEST_F(RigPreviewTest, LoadingAPresetEndsThePreview) {
  const juce::String preset = proc.savePreset("own")["id"].toString();
  set("gateThreshold", -30);
  ASSERT_TRUE(proc.previewRig(rigA()));
  ASSERT_TRUE(proc.loadPreset(preset));
  EXPECT_FALSE(proc.isPreviewingRig());
  expectOwnRig(proc);

  ASSERT_TRUE(proc.undoChain());
  EXPECT_EQ(tones(proc), kOwn) << "undo skips the rig that was only previewed";
  expectGate(proc, 1, -30, 80, 100, 40);
  EXPECT_FALSE(canUndo());
}

TEST_F(RigPreviewTest, AProjectLoadEndsThePreview) {
  juce::MemoryBlock project;
  proc.getStateInformation(project);
  ASSERT_TRUE(proc.previewRig(rigA()));
  proc.setStateInformation(project.getData(), static_cast<int>(project.getSize()));
  EXPECT_FALSE(proc.isPreviewingRig());
  expectOwnRig(proc);
}

TEST_F(RigPreviewTest, ARigWithoutItsCapturesIsRefused) {
  Rig rig = rigA();
  auto amp = rig.chain.getChildWithName("ChainBlocks").getChild(0);
  amp.removeChild(amp.getChildWithName("ModelCache"), nullptr);
  EXPECT_FALSE(proc.previewRig(rig));
  EXPECT_FALSE(proc.isPreviewingRig());
}

// Runs processBlock at the pace of a real sound card, and keeps the loudest
// sample and the biggest step between two samples of every block.
struct LiveAudio {
  struct Block {
    float peak = 0, step = 0;
  };
  explicit LiveAudio(TONE3000Processor& p) : proc(p), thread([this] { run(); }) {}
  ~LiveAudio() {
    stop.store(true);
    thread.join();
  }
  void run() {
    const auto sine = makeSine(3 * kBlock, 250.0, 0.25f);  // loops without a jump
    juce::AudioBuffer<float> buffer(2, kBlock);
    juce::MidiBuffer midi;
    auto next = std::chrono::steady_clock::now();
    for (int n = 0; !stop.load(); ++n) {
      for (int channel = 0; channel < 2; ++channel)
        buffer.copyFrom(channel, 0, sine.data() + (n % 3) * kBlock, kBlock);
      proc.processBlock(buffer, midi);

      Block block{buffer.getMagnitude(0, 0, kBlock), 0};
      for (int i = 0; i < kBlock; ++i) {
        block.step = std::max(block.step, std::abs(buffer.getSample(0, i) - last));
        last = buffer.getSample(0, i);
      }
      {
        const std::lock_guard<std::mutex> lock(mutex);
        blocks.push_back(block);
      }
      next += std::chrono::nanoseconds(static_cast<long long>(1e9 * kBlock / kFs));
      std::this_thread::sleep_until(next);
    }
  }
  // Everything recorded while it waits. Doesn't run the message thread.
  std::vector<Block> record(int ms) {
    size_t from = 0;
    {
      const std::lock_guard<std::mutex> lock(mutex);
      from = blocks.size();
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(ms));
    return since(from);
  }
  std::vector<Block> since(size_t from) {
    const std::lock_guard<std::mutex> lock(mutex);
    return {blocks.begin() + static_cast<std::ptrdiff_t>(from), blocks.end()};
  }
  size_t count() {
    const std::lock_guard<std::mutex> lock(mutex);
    return blocks.size();
  }
  static float quietest(const std::vector<Block>& in) {
    float peak = 1000;
    for (const auto& block : in)
      peak = std::min(peak, block.peak);
    return peak;
  }
  static float biggestStep(const std::vector<Block>& in) {
    float step = 0;
    for (const auto& block : in)
      step = std::max(step, block.step);
    return step;
  }

  TONE3000Processor& proc;
  std::mutex mutex;
  std::vector<Block> blocks;
  float last = 0;
  std::atomic<bool> stop{false};
  std::thread thread;
};

struct LiveRigPreviewTest : RigPreviewTest {
  bool pumpUntil(const LaneIds& ids) {
    const auto deadline = juce::Time::getMillisecondCounter() + 20000u;
    while (juce::Time::getMillisecondCounter() < deadline) {
      pumpMessages();
      if (tones(proc) == ids && !proc.isChainEditFadeHeld())
        return true;
    }
    return false;
  }
};

TEST_F(LiveRigPreviewTest, TheCurrentRigPlaysUntilTheNewOneIsReady) {
  LiveAudio audio(proc);
  std::this_thread::sleep_for(std::chrono::milliseconds(700));  // fade-in, smoothers
  const auto own = audio.record(200);
  ASSERT_GT(LiveAudio::quietest(own), 1e-3f);

  const size_t click = audio.count();
  ASSERT_TRUE(proc.previewRig(rigA()));
  // The new rig is prepared meanwhile, but only the message thread can swap.
  EXPECT_GT(LiveAudio::quietest(audio.record(300)), 0.5f * LiveAudio::quietest(own)) << "the sound dropped out";
  EXPECT_EQ(tones(proc), kOwn);
  EXPECT_FALSE(proc.applyRigPreview()) << "not playing yet";
  ASSERT_TRUE(pumpUntil(kA));
  std::this_thread::sleep_for(std::chrono::milliseconds(500));
  const auto swap = audio.since(click);
  const auto after = audio.record(200);
  EXPECT_GT(LiveAudio::quietest(after), 1e-3f) << "the new rig is silent";
  EXPECT_LE(LiveAudio::biggestStep(swap),
            1.5f * std::max(LiveAudio::biggestStep(own), LiveAudio::biggestStep(after)))
      << "the swap clicks";
  EXPECT_FALSE(proc.getLastChainEditMute().waitedOnLoads) << "both captures should be ready before the mute";

  ASSERT_TRUE(proc.cancelRigPreview());
  EXPECT_EQ(tones(proc), kA);
  EXPECT_TRUE(proc.cancelRigPreview()) << "a second click changes nothing";
  ASSERT_TRUE(pumpUntil(kOwn));
  EXPECT_FALSE(proc.getLastChainEditMute().waitedOnLoads);
  expectOwnRig(proc);
}

TEST_F(LiveRigPreviewTest, TheLastClickWins) {
  LiveAudio audio(proc);
  std::this_thread::sleep_for(std::chrono::milliseconds(300));

  ASSERT_TRUE(proc.previewRig(rigA()));
  ASSERT_TRUE(proc.previewRig(rigB()));
  ASSERT_TRUE(pumpUntil(kB));
  pumpMessages(200);  // a late A would arrive here
  EXPECT_EQ(tones(proc), kB);

  // Cancel, then an edit before the way back is ready: the edit wins.
  ASSERT_TRUE(proc.cancelRigPreview());
  ASSERT_TRUE(proc.removeChainBlock("cab-b"));
  EXPECT_FALSE(proc.cancelRigPreview()) << "the edit kept the rig, so there's nothing to cancel";
  pumpMessages(500);
  EXPECT_EQ(tones(proc), LaneIds{"amp-b"});

  // Cancel before the rig was ever heard.
  ASSERT_TRUE(proc.previewRig(rigA()));
  ASSERT_TRUE(proc.cancelRigPreview());
  pumpMessages(500);
  EXPECT_EQ(tones(proc), LaneIds{"amp-b"});
  EXPECT_FALSE(proc.isPreviewingRig());

  // Undo before it was heard: only that, the edit stays.
  ASSERT_TRUE(proc.previewRig(rigA()));
  ASSERT_TRUE(proc.undoChain());
  pumpMessages(500);
  EXPECT_EQ(tones(proc), LaneIds{"amp-b"});
}

TEST_F(LiveRigPreviewTest, APresetAndARigReplaceEachOther) {
  const juce::String preset = proc.savePreset("own")["id"].toString();
  ASSERT_TRUE(proc.previewRig(rigB()));
  ASSERT_TRUE(proc.applyRigPreview());
  ASSERT_TRUE(waitForChainLoaded(proc));
  LiveAudio audio(proc);
  std::this_thread::sleep_for(std::chrono::milliseconds(300));

  ASSERT_TRUE(proc.loadPreset(preset));
  ASSERT_TRUE(proc.previewRig(rigA()));
  ASSERT_TRUE(pumpUntil(kA));
  pumpMessages(300);  // a late preset would arrive here
  EXPECT_EQ(tones(proc), kA);

  ASSERT_TRUE(proc.previewRig(rigB()));
  ASSERT_TRUE(proc.loadPreset(preset));
  ASSERT_TRUE(pumpUntil(kOwn));
  pumpMessages(300);
  EXPECT_EQ(tones(proc), kOwn);
  EXPECT_FALSE(proc.isPreviewingRig());
}

}  // namespace
