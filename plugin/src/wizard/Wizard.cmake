# Tone Wizard's own code without UI. The plugin and the tests both call
# t3k_add_wizard(<target>), so upstream's CMake files need only two lines each.
set(T3K_WIZARD_DIR "${CMAKE_CURRENT_LIST_DIR}")

# effects.json (parameter ranges and defaults) is built into the binary, so
# C++ and the Python prototype read the same file.
if (NOT TARGET WizardData)
    juce_add_binary_data(WizardData
        NAMESPACE WizardData
        HEADER_NAME WizardData.h
        SOURCES "${T3K_WIZARD_DIR}/../../../schema/effects.json")
    set_target_properties(WizardData PROPERTIES POSITION_INDEPENDENT_CODE ON)
endif()

function(t3k_add_wizard target)
    target_sources(${target} PRIVATE
        "${T3K_WIZARD_DIR}/ChainFormat.h"
        "${T3K_WIZARD_DIR}/ChainFormat.cpp"
        "${T3K_WIZARD_DIR}/Rig.h"
        "${T3K_WIZARD_DIR}/Rig.cpp"
        "${T3K_WIZARD_DIR}/RigPreview.cpp")
    target_include_directories(${target} PRIVATE "${T3K_WIZARD_DIR}/..")
    target_link_libraries(${target} PRIVATE WizardData)
endfunction()
