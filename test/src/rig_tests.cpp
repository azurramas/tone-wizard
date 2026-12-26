// The rig conversion (plugin/src/wizard) against the cases it shares with
// the Python prototype. No processor needed, so these touch no user folders.
#include "BlockEq.h"
#include "wizard/Rig.h"

#include <gtest/gtest.h>

#include <cmath>
#include <limits>

using namespace t3k::wizard;

namespace {

juce::var readExample(const char* name) {
  const auto file = juce::File(T3K_TEST_FILES_DIR).getSiblingFile("../schema/examples").getChildFile(name);
  const juce::var data = juce::JSON::parse(file);
  EXPECT_TRUE(data.isObject()) << file.getFullPathName();
  return data;
}

juce::var exampleChain() { return readExample("karnivool-faithful.chain.json"); }

// A block's params (or the block itself) in a chain we're about to break.
juce::DynamicObject& blockAt(const juce::var& chain, int index) {
  return *chain["blocks"][index].getDynamicObject();
}
juce::DynamicObject& paramsAt(const juce::var& chain, int index) {
  return *chain["blocks"][index]["params"].getDynamicObject();
}

Captures capturesFrom(const juce::var& tones) {
  Captures captures;
  for (const auto& tone : *tones.getArray())
    captures[tone["models"][0]["id"]] = tone;
  return captures;
}

bool isNumber(const juce::var& v) { return v.isInt() || v.isInt64() || v.isDouble(); }

// Same content, ignoring key order and whether 1 is stored as int or double.
void expectSame(const juce::var& actual, const juce::var& expected, const juce::String& where) {
  if (const auto* object = expected.getDynamicObject()) {
    ASSERT_TRUE(actual.isObject()) << where;
    EXPECT_EQ(actual.getDynamicObject()->getProperties().size(), object->getProperties().size()) << where;
    for (const auto& property : object->getProperties())
      expectSame(actual[property.name], property.value, where + "." + property.name.toString());
  } else if (const auto* array = expected.getArray()) {
    ASSERT_TRUE(actual.isArray()) << where;
    ASSERT_EQ(actual.size(), array->size()) << where;
    for (int i = 0; i < array->size(); ++i)
      expectSame(actual[i], array->getReference(i), where + "[" + juce::String(i) + "]");
  } else if (isNumber(expected)) {
    ASSERT_TRUE(isNumber(actual)) << where;
    EXPECT_NEAR(static_cast<double>(actual), static_cast<double>(expected), 1e-9) << where;
  } else {
    EXPECT_TRUE(actual.hasSameTypeAs(expected)) << where;
    EXPECT_EQ(actual.toString(), expected.toString()) << where;
  }
}

juce::var propertiesOf(const juce::ValueTree& tree) {
  juce::DynamicObject::Ptr out = new juce::DynamicObject();
  for (int i = 0; i < tree.getNumProperties(); ++i)
    out->setProperty(tree.getPropertyName(i), tree.getProperty(tree.getPropertyName(i)));
  return out.get();
}

// A rig in the same form as "expected" in rig-cases.json.
juce::var describe(const Rig& rig, int warnings) {
  juce::Array<juce::var> blocks, notes;
  for (const auto& tree : rig.chain.getChildWithName("ChainBlocks")) {
    juce::var block = propertiesOf(tree);
    block.getDynamicObject()->removeProperty("id");  // random
    block.getDynamicObject()->setProperty("toneJson", juce::JSON::parse(tree["toneJson"].toString()));
    juce::Array<juce::var> bands;
    for (const auto& band : tree.getChildWithName("Eq"))
      bands.add(propertiesOf(band));
    block.getDynamicObject()->setProperty("eq", bands);
    blocks.add(block);
  }
  for (const auto& note : rig.notes)
    notes.add(note);

  juce::DynamicObject::Ptr out = new juce::DynamicObject();
  out->setProperty("blocks", blocks);
  out->setProperty("notes", notes);
  out->setProperty("warnings", warnings);
  out->setProperty("gate", juce::var());
  if (rig.gate) {
    juce::DynamicObject::Ptr gate = new juce::DynamicObject();
    gate->setProperty("threshold", rig.gate->thresholdDb);
    gate->setProperty("release", rig.gate->releaseMs);
    out->setProperty("gate", gate.get());
  }
  return out.get();
}

}  // namespace

TEST(RigTest, SameResultAsThePythonVersion) {
  const juce::var data = readExample("rig-cases.json");
  const Captures captures = capturesFrom(data["captures"]);
  ASSERT_GT(data["cases"].size(), 0);
  for (const auto& test : *data["cases"].getArray()) {
    SCOPED_TRACE(test["name"].toString());
    const CheckedChain checked = checkChain(test["chain"]);
    const Rig rig = buildRig(checked, captures);
    ASSERT_TRUE(rig.ok()) << rig.problems.joinIntoString("\n");
    EXPECT_TRUE(rig.chain.hasType("ChainSnapshot"));
    EXPECT_FALSE(static_cast<bool>(rig.chain["stereoEnabled"]));
    expectSame(describe(rig, checked.warnings.size()), test["expected"], "rig");
  }
}

// BlockEq silently turns a band type it doesn't allow in a slot into
// another one, so check that it keeps ours as they are.
TEST(RigTest, ThePluginsEqAcceptsEveryBand) {
  const juce::var data = readExample("rig-cases.json");
  for (const auto& test : *data["cases"].getArray()) {
    const Rig rig = buildRig(checkChain(test["chain"]), capturesFrom(data["captures"]));
    for (const auto& block : rig.chain.getChildWithName("ChainBlocks")) {
      const auto tree = block.getChildWithName("Eq");
      BlockEq eq;
      eq.restoreFromValueTree(tree);
      const juce::var bands = eq.toVar()["bands"];
      ASSERT_EQ(bands.size(), tree.getNumChildren());
      for (int i = 0; i < bands.size(); ++i) {
        EXPECT_EQ(bands[i]["type"].toString(), tree.getChild(i)["type"].toString());
        EXPECT_FLOAT_EQ(static_cast<float>(bands[i]["freqHz"]), static_cast<float>(tree.getChild(i)["freqHz"]));
      }
    }
  }
}

TEST(RigTest, BlockIdsAreUnique) {
  const juce::var data = readExample("rig-cases.json");
  const Rig rig = buildRig(checkChain(data["cases"][0]["chain"]), capturesFrom(data["captures"]));
  juce::StringArray ids;
  for (const auto& block : rig.chain.getChildWithName("ChainBlocks"))
    ids.addIfNotAlreadyThere(block["id"].toString());
  EXPECT_EQ(ids.size(), 3);
}

TEST(RigTest, UnplayableRigsAreRefused) {
  const Captures all = capturesFrom(readExample("rig-cases.json")["captures"]);
  EXPECT_TRUE(buildRig(checkChain(exampleChain()), all).ok());
  EXPECT_FALSE(buildRig(checkChain(exampleChain()), {}).ok()) << "capture data missing";
  EXPECT_FALSE(buildRig(checkChain({}), all).ok()) << "failed the check";

  juce::var chain = exampleChain();
  blockAt(chain, 2).setProperty("source", juce::JSON::parse(R"({"kind": "local", "path": "amps/5150.nam"})"));
  EXPECT_TRUE(checkChain(chain).ok());
  EXPECT_FALSE(buildRig(checkChain(chain), all).ok()) << "local file";

  chain = exampleChain();
  chain["blocks"].getArray()->removeRange(1, 2);
  EXPECT_FALSE(buildRig(checkChain(chain), all).ok()) << "cab without an amp";
}

TEST(ChainFormatTest, ExampleIsUnchanged) {
  const juce::var chain = exampleChain();
  const CheckedChain checked = checkChain(chain);
  EXPECT_TRUE(checked.ok());
  EXPECT_TRUE(checked.warnings.isEmpty());
  expectSame(checked.chain, chain, "chain");
}

TEST(ChainFormatTest, ParamsAreFixedWithoutTouchingTheInput) {
  const juce::var chain = exampleChain();
  auto& amp = paramsAt(chain, 2);
  amp.setProperty("input_db", -std::numeric_limits<double>::infinity());
  amp.setProperty("output_db", std::numeric_limits<double>::quiet_NaN());
  paramsAt(chain, 0).removeProperty("release_ms");
  chain.getDynamicObject()->removeProperty("output_db");

  const CheckedChain checked = checkChain(chain);
  EXPECT_TRUE(checked.ok());
  EXPECT_EQ(checked.warnings.size(), 2);
  EXPECT_EQ(static_cast<double>(checked.chain["blocks"][2]["params"]["input_db"]), -24.0);
  EXPECT_EQ(static_cast<double>(checked.chain["blocks"][2]["params"]["output_db"]), 0.0);
  EXPECT_EQ(static_cast<double>(checked.chain["blocks"][0]["params"]["release_ms"]), 50.0);
  EXPECT_EQ(static_cast<double>(checked.chain["output_db"]), 0.0);
  EXPECT_TRUE(std::isinf(static_cast<double>(amp.getProperty("input_db"))));
}

TEST(ChainFormatTest, BrokenStructureIsRefused) {
  // Replaces one field of the amp block (or removes it, for a void value).
  const auto withAmp = [](const char* field, const char* json) {
    const juce::var chain = exampleChain();
    if (json == nullptr)
      blockAt(chain, 2).removeProperty(field);
    else
      blockAt(chain, 2).setProperty(field, juce::JSON::fromString(json));
    return checkChain(chain).ok();
  };
  EXPECT_FALSE(withAmp("source", nullptr));
  EXPECT_FALSE(withAmp("role", nullptr));
  EXPECT_FALSE(withAmp("role", R"("cab")"));
  EXPECT_FALSE(withAmp("type", R"("flanger")"));
  EXPECT_FALSE(withAmp("type", R"("")"));
  EXPECT_FALSE(withAmp("type", R"("gate")")) << "an effect with a source";
  EXPECT_FALSE(withAmp("enabled", "1"));
  EXPECT_FALSE(withAmp("extra", "1"));
  EXPECT_FALSE(withAmp("params", R"({"input_db": "-3"})"));
  EXPECT_FALSE(withAmp("params", R"({"input_db": true})"));
  EXPECT_FALSE(withAmp("source", R"({"kind": "tone3000", "tone_id": 1})"));
  EXPECT_FALSE(withAmp("source", R"({"kind": "tone3000", "tone_id": 1, "model_id": 5000000000})"));
  EXPECT_FALSE(withAmp("source", R"({"kind": "local", "path": "a.nam", "tone_id": 1})"));

  for (const char* field : {"schema_version", "name", "why", "instrument", "blocks"}) {
    const juce::var chain = exampleChain();
    chain.getDynamicObject()->removeProperty(field);
    EXPECT_FALSE(checkChain(chain).ok()) << field;
  }
  EXPECT_FALSE(checkChain({}).ok());
  EXPECT_FALSE(checkChain("nonsense").ok());
}
