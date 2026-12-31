// SPDX-License-Identifier: Apache-2.0
#include "config.hpp"
#include "menu.hpp"
#include "package.hpp"

#include <kagami/runtime/assets.hpp>
#include <kagami/runtime/world.hpp>

#include <array>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <iterator>
#include <string>
#include <string_view>
#include <utility>
#include <variant>

namespace {
using namespace kagami;

[[noreturn]] void fail(std::string_view message) {
    std::cerr << message << '\n';
    std::exit(1);
}

template <typename T>
T check(Result<T> result) {
    if (!result) {
        fail(result.error().message);
    }
    return std::move(*result);
}

} // namespace

int main(int argc, char** argv) {
    if (argc != 3) {
        fail("usage: balanceball_unity_menu_test GAME.json COOKED_ASSETS");
    }
    std::ifstream input(argv[1]);
    const std::string description{std::istreambuf_iterator<char>(input), {}};
    const auto game = check(exporter::parseGame(description));
    const auto assets = check(runtime::AssetLibrary::open(argv[2]));
    const auto* font = assets.manifest().findByName(game.fonts);
    const auto* document = assets.manifest().findByName(game.menu);
    if (font == nullptr || document == nullptr) {
        fail("The authored campaign's fonts or menu were not cooked");
    }
    const auto fonts = check(runtime::UiFonts::load(assets, font->guid));
    const auto bytes = check(assets.read(document->guid, runtime::cooked::AssetType::UiDocument));
    std::string text(reinterpret_cast<const char*>(bytes.data()), bytes.size());
    runtime::ActionMapper mapper{check(player::buildActionMap(game))};
    auto menu = check(player::Menu::create({.document = std::move(text), .systemLocale = "zh"},
                                          fonts, mapper));
    auto world = check(runtime::World::create(runtime::Registry{}));
    constexpr std::array<std::string_view, 3> buttons{"title.new", "select-2", "select-3"};
    const auto packaged = check(exporter::reachable(assets.manifest(), game.roots));
    for (std::size_t i = 0; i < buttons.size(); ++i) {
        menu->show(player::MenuPage::Title);
        if (const auto status = menu->sync(world); !status) {
            fail(status.error().message);
        }
        menu->ui().layout({1280, 720, 1.0});
        if (const auto status = menu->ui().activate(buttons[i]); !status) {
            fail(status.error().message);
        }
        const auto request = menu->takeRequest();
        const auto* start = request ? std::get_if<player::NewGame>(&*request) : nullptr;
        const std::string name = "unity-" + std::to_string(i);
        const auto* expected = packaged.findByName(name);
        if (start == nullptr || start->scene != name || expected == nullptr ||
            check(player::startScene(game, assets.manifest(), start->scene)) != expected->guid) {
            fail("A campaign menu button did not resolve to its packaged authored scene");
        }
    }
    std::cout << "All three authored menu buttons resolved to packaged scenes\n";
}
