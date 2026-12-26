#include "ChainFormat.h"

#include <cmath>
#include <initializer_list>

#include "WizardData.h"

namespace t3k::wizard {

namespace {

using Names = std::initializer_list<const char*>;

const juce::var& registry() {
  static const juce::var parsed = juce::JSON::parse(
      juce::String::fromUTF8(WizardData::effects_json, WizardData::effects_jsonSize));
  return parsed;
}

// The entry for a block type, or void when we don't know the type.
juce::var specFor(const juce::String& type) {
  if (type.isEmpty())  // not a valid juce::Identifier
    return {};
  for (const char* group : {"effects", "captures"})
    if (const auto& spec = registry()[group][juce::Identifier(type)]; spec.isObject())
      return spec;
  return {};
}

bool isNumber(const juce::var& v) { return v.isInt() || v.isInt64() || v.isDouble(); }
bool isText(const juce::var& v) { return v.isString() && v.toString().isNotEmpty(); }

bool contains(Names names, const juce::String& name) {
  for (const char* n : names)
    if (name == n)
      return true;
  return false;
}

// The structure check. It covers what chain.schema.json says, by hand,
// because we have no JSON Schema library here.
class StructureCheck {
public:
  explicit StructureCheck(juce::StringArray& problems) : problems_(problems) {}

  void chain(const juce::var& chain) {
    if (!fields(chain, "chain", {"schema_version", "name", "why", "instrument", "blocks"}, {"output_db"}))
      return;
    require(isNumber(chain["schema_version"]) && static_cast<double>(chain["schema_version"]) == 1.0,
            "schema_version: must be 1");
    require(isText(chain["name"]), "name: must be text");
    require(chain["why"].isString(), "why: must be text");
    require(chain["instrument"].isString() && contains({"guitar", "bass"}, chain["instrument"].toString()),
            "instrument: must be guitar or bass");
    require(!has(chain, "output_db") || isNumber(chain["output_db"]), "output_db: must be a number");

    const auto* blocks = chain["blocks"].getArray();
    if (blocks == nullptr || blocks->isEmpty()) {
      problems_.add("blocks: must be a list with at least one block");
      return;
    }
    for (int i = 0; i < blocks->size(); ++i)
      block(blocks->getReference(i), "blocks[" + juce::String(i) + "]");
  }

private:
  void block(const juce::var& block, const juce::String& where) {
    const juce::String type = block["type"].toString();
    const bool nam = type == "nam";
    const bool capture = nam || type == "ir";
    const bool complete = nam       ? fields(block, where, {"type", "enabled", "params", "source", "role"}, {})
                          : capture ? fields(block, where, {"type", "enabled", "params", "source"}, {})
                                    : fields(block, where, {"type", "enabled", "params"}, {});
    if (!complete)
      return;
    if (!block["type"].isString() || !specFor(type).isObject()) {
      problems_.add(where + ": unknown type '" + type + "'");
      return;
    }
    require(block["enabled"].isBool(), where + ".enabled: must be true or false");
    require(!nam || (block["role"].isString() && contains({"drive", "amp"}, block["role"].toString())),
            where + ".role: must be drive or amp");
    if (capture)
      source(block["source"], where + ".source");

    const auto* params = block["params"].getDynamicObject();
    if (params == nullptr) {
      problems_.add(where + ".params: must be an object");
      return;
    }
    for (const auto& param : params->getProperties())
      require(isNumber(param.value), where + "." + param.name.toString() + ": must be a number");
  }

  void source(const juce::var& source, const juce::String& where) {
    const juce::String kind = source["kind"].toString();
    if (kind == "local") {
      if (fields(source, where, {"kind", "path"}, {}))
        require(isText(source["path"]), where + ".path: must be text");
    } else if (kind == "tone3000") {
      if (!fields(source, where, {"kind", "tone_id", "model_id"}, {"title", "model_name", "creator"}))
        return;
      // isInt is false above 32 bits, and the plugin stores IDs as int.
      for (const char* id : {"tone_id", "model_id"})
        require(source[id].isInt(), where + "." + id + ": must be a whole number");
      for (const char* text : {"title", "model_name", "creator"})
        require(!has(source, text) || source[text].isString(), where + "." + text + ": must be text");
    } else {
      problems_.add(where + ".kind: must be tone3000 or local");
    }
  }

  // True when `data` is an object with every required field and no unknown one.
  bool fields(const juce::var& data, const juce::String& where, Names required, Names optional) {
    const auto* object = data.getDynamicObject();
    if (object == nullptr) {
      problems_.add(where + ": must be an object");
      return false;
    }
    const int before = problems_.size();
    for (const char* name : required)
      require(object->hasProperty(name), where + ": '" + name + "' is missing");
    for (const auto& property : object->getProperties()) {
      const juce::String name = property.name.toString();
      require(contains(required, name) || contains(optional, name), where + ": '" + name + "' isn't allowed");
    }
    return problems_.size() == before;
  }

  static bool has(const juce::var& data, const char* name) { return data.hasProperty(name); }

  void require(bool condition, const juce::String& problem) {
    if (!condition)
      problems_.add(problem);
  }

  juce::StringArray& problems_;
};

double clamped(const juce::var& value, const juce::var& spec, const juce::String& where,
               juce::StringArray& warnings) {
  const double given = value;
  const double low = spec["min"], high = spec["max"];
  // NaN compares false with everything, so jlimit would let it through.
  const double fixed = std::isnan(given) ? static_cast<double>(spec["default"]) : juce::jlimit(low, high, given);
  if (!(fixed == given))
    warnings.add(where + ": " + juce::String(given) + " changed to " + juce::String(fixed) + " (allowed " +
                 juce::String(low) + " to " + juce::String(high) + ")");
  return fixed;
}

}  // namespace

CheckedChain checkChain(const juce::var& data) {
  CheckedChain result;
  StructureCheck(result.problems).chain(data);
  if (!result.ok())
    return result;

  // Copying a var that holds an object only copies a pointer to it. clone()
  // copies the contents, so the caller's chain stays as it was.
  result.chain = data.clone();
  auto& blocks = *result.chain["blocks"].getArray();
  for (int i = 0; i < blocks.size(); ++i) {
    const juce::String where = "blocks[" + juce::String(i) + "].";
    const juce::var given = blocks.getReference(i)["params"];
    const juce::var specs = specFor(blocks.getReference(i)["type"].toString())["params"];

    for (const auto& param : given.getDynamicObject()->getProperties())
      if (!specs.hasProperty(param.name))
        result.warnings.add(where + param.name.toString() + ": unknown param, ignored");

    juce::DynamicObject::Ptr params = new juce::DynamicObject();
    for (const auto& spec : specs.getDynamicObject()->getProperties())
      params->setProperty(spec.name, given.hasProperty(spec.name)
                                         ? clamped(given[spec.name], spec.value, where + spec.name.toString(),
                                                   result.warnings)
                                         : static_cast<double>(spec.value["default"]));
    blocks.getReference(i).getDynamicObject()->setProperty("params", params.get());
  }

  const juce::var& output = registry()["output_db"];
  result.chain.getDynamicObject()->setProperty(
      "output_db", clamped(result.chain.getProperty("output_db", output["default"]), output, "output_db",
                           result.warnings));
  return result;
}

}  // namespace t3k::wizard
