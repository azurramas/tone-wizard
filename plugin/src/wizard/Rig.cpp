#include "Rig.h"

#include <array>
#include <vector>

namespace t3k::wizard {

namespace {

constexpr double kCabOutputDb = 8.0;  // the plugin turns cabs down by 18 dB; its factory presets add about this much
constexpr double kFlatQ = 0.71;       // no bump at the corner
constexpr double kNoLowCut = 20.0, kNoHighCut = 20000.0;

struct Band {
  const char* type;
  double freqHz, gainDb, q;
};
using Bands = std::array<Band, 6>;

constexpr Bands kFlat{{{"lowshelf", 100, 0, kFlatQ},
                       {"bell", 250, 0, 1},
                       {"bell", 650, 0, 1},
                       {"bell", 1600, 0, 1},
                       {"bell", 3500, 0, 1.4},
                       {"highshelf", 8000, 0, kFlatQ}}};

// The plugin stores -24 to +24 dB as 0 to 1.
double knob(double db) { return juce::jlimit(0.0, 1.0, db / 48.0 + 0.5); }

// What the plugin reads from a stored tone. The rest isn't kept.
juce::var pick(const juce::var& from, std::initializer_list<const char*> fields) {
  juce::DynamicObject::Ptr out = new juce::DynamicObject();
  for (const char* field : fields)
    if (from.hasProperty(field))
      out->setProperty(field, from[field]);
  return out.get();
}

juce::String toneJson(const juce::var& capture) {
  juce::var tone = pick(capture, {"id", "title", "format", "gear", "url", "published_at", "images", "user",
                                  "models_count", "a2_models_count", "downloads_count", "favorites_count"});
  juce::Array<juce::var> models;
  if (const auto* all = capture["models"].getArray())
    for (const auto& model : *all)
      models.add(pick(model, {"id", "name", "model_url"}));
  tone.getDynamicObject()->setProperty("models", models);
  return juce::JSON::toString(tone, true);
}

// Our eq comes after the cab, but the plugin has one EQ inside each block,
// where the first band is either a low cut or a low shelf (and the last a
// high cut or shelf). So the cuts go on the block before the cab and the
// rest on the cab. The order makes no difference to the sound: neither an EQ
// nor a cab distorts.
std::vector<Bands> equalizers(const std::vector<juce::var>& sounds, const juce::var& eq,
                              juce::StringArray& notes) {
  const bool hasCab = sounds.back()["type"].toString() == "ir";
  const juce::var cab = hasCab ? sounds.back()["params"] : juce::var();
  const auto value = [&eq](const char* name, double fallback) -> double { return eq.getProperty(name, fallback); };
  const double lowCut = juce::jmax(value("low_cut_hz", kNoLowCut), (double) cab.getProperty("low_cut_hz", kNoLowCut));
  const double highCut =
      juce::jmin(value("high_cut_hz", kNoHighCut), (double) cab.getProperty("high_cut_hz", kNoHighCut));

  std::vector<Bands> perBlock(sounds.size(), kFlat);
  Bands& shape = perBlock.back();
  shape[0].gainDb = value("low_shelf_db", 0);
  shape[2] = {"bell", value("mid_hz", 650), value("mid_db", 0), value("mid_q", 1)};
  shape[5].gainDb = value("high_shelf_db", 0);

  Bands& cuts = hasCab ? perBlock[perBlock.size() - 2] : shape;
  const auto cut = [&](size_t band, const char* type, double hz) {
    if (cuts[band].gainDb != 0.0)  // only without a cab, when everything has to fit in one EQ
      notes.add(juce::String(cuts[band].type) + " left out: the plugin can't combine it with a cut here");
    cuts[band] = {type, hz, 0, kFlatQ};
  };
  if (lowCut > kNoLowCut)
    cut(0, "lowcut", lowCut);
  if (highCut < kNoHighCut)
    cut(5, "highcut", highCut);
  return perBlock;
}

juce::ValueTree eqTree(const Bands& bands) {
  juce::ValueTree eq("Eq", {{"enabled", true}, {"pre", false}});
  for (const Band& band : bands)
    eq.appendChild(
        {"Band", {{"type", band.type}, {"freqHz", band.freqHz}, {"gainDb", band.gainDb}, {"q", band.q}}}, nullptr);
  return eq;
}

juce::ValueTree blockTree(const juce::var& block, const Bands& bands, const juce::var& capture) {
  const juce::var params = block["params"], source = block["source"];
  const bool cab = block["type"].toString() == "ir";
  return {"ChainBlock",
          {{"id", juce::Uuid().toString()},
           {"type", block["type"]},
           {"enabled", block["enabled"]},
           {"inputGain", knob(params.getProperty("input_db", 0.0))},
           {"outputGain", knob(cab ? kCabOutputDb : static_cast<double>(params["output_db"]))},
           {"mix", params.getProperty("mix", 1.0)},
           {"toneId", source["tone_id"]},
           {"activeModelId", source["model_id"]},
           {"toneJson", toneJson(capture)}},
          {eqTree(bands)}};
}

}  // namespace

Rig buildRig(const CheckedChain& checked, const Captures& captures) {
  Rig rig;
  rig.problems = checked.problems;
  if (!rig.ok())
    return rig;

  std::vector<juce::var> sounds;  // the captures, in signal order
  juce::var gate, eq;             // params of the first enabled one
  bool hasAmp = false;
  for (const auto& block : *checked.chain["blocks"].getArray()) {
    const juce::String type = block["type"].toString();
    if (block.hasProperty("source")) {
      const juce::var source = block["source"];
      if (source["kind"].toString() == "local")
        rig.problems.add("local files aren't supported yet");
      else if (captures.count(source["model_id"]) == 0)
        rig.problems.add("no TONE3000 data for model " + source["model_id"].toString());
      hasAmp = hasAmp || type == "nam";
      sounds.push_back(block);
    } else if (static_cast<bool>(block["enabled"])) {
      if (type == "gate" && gate.isVoid())
        gate = block["params"];
      else if (type == "eq" && eq.isVoid())
        eq = block["params"];
      else
        rig.notes.add(type + " left out: the plugin can't do it yet");
    }
  }
  if (!hasAmp)
    rig.problems.add("the rig has no amp or pedal capture");
  if (!rig.ok())
    return rig;

  if (gate.isObject())
    rig.gate = Gate{gate["threshold_db"], gate["release_ms"]};

  const auto eqs = equalizers(sounds, eq, rig.notes);
  juce::ValueTree blocks("ChainBlocks");
  for (size_t i = 0; i < sounds.size(); ++i)
    blocks.appendChild(blockTree(sounds[i], eqs[i], captures.at(sounds[i]["source"]["model_id"])), nullptr);
  rig.chain = {"ChainSnapshot", {{"stereoEnabled", false}}, {blocks}};
  return rig;
}

}  // namespace t3k::wizard
