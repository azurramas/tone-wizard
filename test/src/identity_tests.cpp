// We must never share a folder with the official TONE3000 plugin: we would
// overwrite its presets, settings and login. An upstream merge could bring
// its folder names back without a conflict, so pin ours here. None of these
// create a processor, so a failing build can't touch the official folders.
#include "AppData.h"
#include "PresetManager.h"
#include "Processor.h"

#include <gtest/gtest.h>

TEST(IdentityTest, EveryFolderIsOurs) {
  const juce::File root = t3k::appdata::root();
  EXPECT_EQ(root.getFileName(), "Tone Wizard");
  // The standalone app's settings folder follows the plugin name instead.
  EXPECT_STREQ(T3K_PLUGIN_NAME, t3k::appdata::kAppName);
  EXPECT_EQ(TONE3000Processor::getSettingsFile().getParentDirectory(), root);
  EXPECT_EQ(TONE3000Processor::uiPreferencesOptions().getDefaultFile().getParentDirectory(), root);
  EXPECT_EQ(PresetManager().userPresetsDir().getParentDirectory(), root);

  const juce::File log = TONE3000Processor::getLogFile();
  EXPECT_EQ(log.getFileName(), "Tone Wizard.log");
  EXPECT_EQ(log.getParentDirectory().getFileName(), "Tone Wizard");
}
