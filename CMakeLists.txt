# SPDX-License-Identifier: Apache-2.0
cmake_minimum_required(VERSION 3.30)
project(BalanceBallLab LANGUAGES CXX)

set(BALANCEBALL_KAGAMI_SOURCE "" CACHE PATH
    "Optional local Kagami checkout containing the BalanceBall compatibility changes")
find_package(Git REQUIRED)
find_package(Python3 REQUIRED COMPONENTS Interpreter)
set(KAGAMI_BUILD_TESTS OFF CACHE BOOL "Build Kagami's own tests")

if(BALANCEBALL_KAGAMI_SOURCE)
    set(kagami_revision 64ae253b586b34c1869b4ed6ac2605c5d0dc7a07)
    execute_process(
        COMMAND "${GIT_EXECUTABLE}" -C "${BALANCEBALL_KAGAMI_SOURCE}" rev-parse HEAD
        RESULT_VARIABLE kagami_git_status
        OUTPUT_VARIABLE kagami_head
        OUTPUT_STRIP_TRAILING_WHITESPACE
        ERROR_QUIET)
    if(NOT kagami_git_status STREQUAL "0" OR NOT kagami_head STREQUAL kagami_revision)
        message(FATAL_ERROR
            "Set BALANCEBALL_KAGAMI_SOURCE to Kagami at ${kagami_revision}, or clear it to download and patch Kagami.")
    endif()
    set(kagami_source_dir "${BALANCEBALL_KAGAMI_SOURCE}")
    add_subdirectory("${kagami_source_dir}" kagami-engine EXCLUDE_FROM_ALL)
else()
    include(FetchContent)
    set(kagami_upstream 2b7b06e4dbe2aea7104688ec198b0f0a06ddfadb)
    FetchContent_Declare(balanceball_kagami
        URL "https://codeload.github.com/carrotciallo/kagami/tar.gz/${kagami_upstream}"
        URL_HASH SHA256=b148c8491aa85e7eb32d9a755f1012b4bed94146a61200f9df21d3e6cfc3b279
        BINARY_DIR "${CMAKE_CURRENT_BINARY_DIR}/kagami-engine"
        PATCH_COMMAND "${CMAKE_COMMAND}" -E env "GIT_CEILING_DIRECTORIES=${CMAKE_BINARY_DIR}"
                      "${GIT_EXECUTABLE}" apply "${CMAKE_CURRENT_SOURCE_DIR}/kagami/engine/airways.patch"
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

enable_testing()
add_executable(balanceball_lab_test kagami/tests/lab.cpp)
kagami_configure_target(balanceball_lab_test)
target_link_libraries(balanceball_lab_test PRIVATE kagami::runtime)
add_dependencies(balanceball_lab_test balanceball_assets)
add_dependencies(balanceball balanceball_lab_test)
add_test(NAME balanceball.lab COMMAND balanceball_lab_test "${lab_assets}")
add_test(NAME balanceball.level1 COMMAND balanceball_lab_test "${lab_assets}" level1)
add_test(NAME balanceball.level2 COMMAND balanceball_lab_test "${lab_assets}" level2)
add_test(NAME balanceball.level3 COMMAND balanceball_lab_test "${lab_assets}" level3)
