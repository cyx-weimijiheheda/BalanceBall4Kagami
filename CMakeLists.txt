# SPDX-License-Identifier: Apache-2.0
cmake_minimum_required(VERSION 3.30)
project(BalanceBallLab LANGUAGES CXX)

set(BALANCEBALL_KAGAMI_SOURCE "" CACHE PATH
    "Optional local Kagami checkout at the pinned upstream revision")
find_package(Git REQUIRED)
find_package(Python3 REQUIRED COMPONENTS Interpreter)
set(KAGAMI_BUILD_TESTS OFF CACHE BOOL "Build Kagami's own tests")

set(kagami_revision 64842ce1f6434ed97d9a58255254a2f482cf037c)
if(BALANCEBALL_KAGAMI_SOURCE)
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" -C "${BALANCEBALL_KAGAMI_SOURCE}" rev-parse HEAD
        RESULT_VARIABLE kagami_git_status
        OUTPUT_VARIABLE kagami_head
        OUTPUT_STRIP_TRAILING_WHITESPACE
        ERROR_QUIET)
    if(NOT kagami_git_status STREQUAL "0" OR NOT kagami_head STREQUAL kagami_revision)
        message(FATAL_ERROR
            "Set BALANCEBALL_KAGAMI_SOURCE to Kagami at ${kagami_revision}, or clear it to download Kagami.")
    endif()
    set(kagami_source_dir "${BALANCEBALL_KAGAMI_SOURCE}")
    add_subdirectory("${kagami_source_dir}" kagami-engine EXCLUDE_FROM_ALL)
else()
    include(FetchContent)
    FetchContent_Declare(balanceball_kagami
        URL "https://codeload.github.com/carrotciallo/kagami/tar.gz/${kagami_revision}"
        URL_HASH SHA256=a8e0e2b33708fa2047e09d5ceaf7f93b77b6e96cb31912be2a7d4ce187b03fe8
        BINARY_DIR "${CMAKE_CURRENT_BINARY_DIR}/kagami-engine"
        EXCLUDE_FROM_ALL)
    FetchContent_MakeAvailable(balanceball_kagami)
    set(kagami_source_dir "${balanceball_kagami_SOURCE_DIR}")
endif()

set(lab_source "${CMAKE_CURRENT_SOURCE_DIR}/kagami/assets")
set(lab_assets "${CMAKE_CURRENT_BINARY_DIR}/assets")
set(lab_game "${lab_source}/balanceball.game.json")
set(staged_source "${CMAKE_CURRENT_BINARY_DIR}/textured-sources")
add_custom_target(balanceball_assets
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/kagami/tools/stage_assets.py"
            "${lab_source}" "${staged_source}" "${CMAKE_CURRENT_SOURCE_DIR}/kagami/textures"
    COMMAND kagami_cook --source "${staged_source}" --out "${lab_assets}"
            --search-path "${kagami_source_dir}/assets/fonts"
    DEPENDS kagami_cook
    VERBATIM)
add_custom_target(balanceball DEPENDS balanceball_assets kagami_player)
add_custom_target(balanceball_play
    COMMAND kagami_player --game "${lab_game}" --assets "${lab_assets}" --windowed
    DEPENDS balanceball
    USES_TERMINAL
    VERBATIM)

add_custom_target(balanceball_play_level3
    COMMAND kagami_player --game "${lab_source}/level3/level3.game.json"
            --assets "${lab_assets}" --windowed --locale zh
    DEPENDS balanceball
    USES_TERMINAL
    VERBATIM)

add_custom_target(balanceball_play_campaign
    COMMAND kagami_player --game "${lab_source}/campaign/campaign.game.json"
            --assets "${lab_assets}" --windowed --locale zh
    DEPENDS balanceball
    USES_TERMINAL
    VERBATIM)

# Bake licensed source scenes separately so the existing campaign remains available.
set(unity_stage "${CMAKE_CURRENT_BINARY_DIR}/unity/textured-sources")
set(unity_assets "${CMAKE_CURRENT_BINARY_DIR}/unity/assets")
add_custom_target(balanceball_unity_assets
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/kagami/tools/stage_assets.py"
            "${lab_source}" "${unity_stage}" "${CMAKE_CURRENT_SOURCE_DIR}/kagami/textures"
    COMMAND "${Python3_EXECUTABLE}" -B "${CMAKE_CURRENT_SOURCE_DIR}/kagami/tools/stage_unity.py"
            "${CMAKE_CURRENT_SOURCE_DIR}" "${unity_stage}"
    COMMAND kagami_cook --source "${unity_stage}" --out "${unity_assets}"
            --search-path "${kagami_source_dir}/assets/fonts"
    DEPENDS kagami_cook
    VERBATIM)
add_custom_target(balanceball_play_unity
    COMMAND kagami_player --game "${CMAKE_CURRENT_BINARY_DIR}/unity/unity-campaign.game.json"
            --assets "${unity_assets}" --windowed --locale zh
    DEPENDS balanceball_unity_assets kagami_player
    USES_TERMINAL
    VERBATIM)
foreach(unity_level RANGE 1 3)
    math(EXPR unity_index "${unity_level} - 1")
    add_custom_target(balanceball_play_unity_level${unity_level}
        COMMAND kagami_player --game "${CMAKE_CURRENT_BINARY_DIR}/unity/unity-${unity_index}.game.json"
                --assets "${unity_assets}" --windowed --locale zh
        DEPENDS balanceball_unity_assets kagami_player
        USES_TERMINAL
        VERBATIM)
endforeach()

enable_testing()
add_executable(balanceball_lab_test kagami/tests/lab.cpp)
kagami_configure_target(balanceball_lab_test)
target_link_libraries(balanceball_lab_test PRIVATE kagami::runtime)
target_compile_definitions(balanceball_lab_test PRIVATE
    BALANCEBALL_SPIRAL_REPLAY="${CMAKE_CURRENT_SOURCE_DIR}/kagami/tests/unity-2-replay.txt")
add_dependencies(balanceball_lab_test balanceball_assets)
add_dependencies(balanceball balanceball_lab_test)
add_test(NAME balanceball.lab COMMAND balanceball_lab_test "${lab_assets}")
add_test(NAME balanceball.level1 COMMAND balanceball_lab_test "${lab_assets}" level1)
add_test(NAME balanceball.level2 COMMAND balanceball_lab_test "${lab_assets}" level2)
add_test(NAME balanceball.level3 COMMAND balanceball_lab_test "${lab_assets}" level3)

add_executable(balanceball_unity_menu_test EXCLUDE_FROM_ALL kagami/tests/unity_menu.cpp)
kagami_configure_target(balanceball_unity_menu_test)
target_link_libraries(balanceball_unity_menu_test PRIVATE kagami_player_host)
add_dependencies(balanceball_unity_menu_test balanceball_unity_assets)
