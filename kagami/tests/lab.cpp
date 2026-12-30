// SPDX-License-Identifier: Apache-2.0
#include <kagami/core/guid.hpp>
#include <kagami/runtime/assets.hpp>
#include <kagami/runtime/simulation_library.hpp>
#include <kagami/runtime/world.hpp>

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <iostream>
#include <numbers>
#include <string_view>
#include <vector>

namespace {
using kagami::runtime::ActionState;
using kagami::runtime::Entity;
using kagami::runtime::Name;
using kagami::runtime::RigidBody;
using kagami::runtime::ScriptState;
using kagami::runtime::SetActionState;
using kagami::runtime::SimulationLibrary;
using kagami::runtime::Transform;
using kagami::runtime::World;

[[noreturn]] void fail(std::string_view message) {
    std::cerr << message << '\n';
    std::exit(1);
}

template <typename T>
T check(kagami::Result<T> result) {
    if (!result) {
        fail(result.error().message);
    }
    return std::move(*result);
}

Entity rollerIn(const kagami::runtime::Registry& scene) {
    for (const Entity entity : scene.entities()) {
        const auto* name = scene.get<Name>(entity);
        if (name != nullptr && kagami::runtime::textOf(name->value) == "roller") {
            return entity;
        }
    }
    fail("The experiment has no roller");
}

class Run {
public:
    Run(const kagami::runtime::Registry& scene, SimulationLibrary& library)
        : library_(library), world_(check(World::create(scene, nullptr, &library))),
          start_(world_.snapshot()), roller_(rollerIn(scene)) {
        world_.setJournaling(true);
    }

    void tick(const ActionState& input = {}) {
        static_cast<void>(check(world_.apply(SetActionState{input})));
        world_.tick();
        if (world_.physicsError()) {
            fail(world_.physicsError()->message);
        }
        if (!world_.scriptErrors().empty()) {
            fail(world_.scriptErrors().front().message);
        }
        hashes_.push_back(world_.stateHash());
    }

    [[nodiscard]] const Transform& transform() const {
        return *world_.registry().get<Transform>(roller_);
    }

    [[nodiscard]] double heading() const {
        return world_.registry().get<ScriptState>(roller_)->values[0];
    }

    [[nodiscard]] kagami::runtime::ShapeKind shape() const {
        return world_.registry().get<RigidBody>(roller_)->shape;
    }

    [[nodiscard]] double state(std::size_t slot) const {
        return world_.registry().get<ScriptState>(roller_)->values.at(slot);
    }

    [[nodiscard]] bool requestsRestart() const { return world_.levelRequest().has_value(); }

    [[nodiscard]] bool requests(kagami::Guid level) const {
        const auto request = world_.levelRequest();
        return request && request->scene == level;
    }

    void verifyReplay() {
        const auto replayed =
            check(World::replay(start_, world_.journal(), hashes_.size(), nullptr, &library_));
        const auto mismatch = std::ranges::mismatch(replayed, hashes_);
        if (mismatch.in2 != hashes_.end()) {
            std::cerr << "Replay diverged at tick " << (mismatch.in2 - hashes_.begin()) + 1 << '\n';
            std::exit(1);
        }
    }

private:
    SimulationLibrary& library_;
    World world_;
    kagami::runtime::Snapshot start_;
    Entity roller_;
    std::vector<std::uint64_t> hashes_;
};

void verifyControls(const kagami::runtime::Registry& scene, SimulationLibrary& library) {
    Run run(scene, library);
    for (int tick = 0; tick < 30; ++tick) {
        run.tick();
    }
    ActionState roll;
    roll.axes[0] = 1;
    for (int tick = 0; tick < 35; ++tick) {
        run.tick(roll);
    }
    const auto before = run.transform().position;
    const double heading = run.heading();
    roll.axes[1] = 0.6F;
    for (int tick = 0; tick < 12; ++tick) {
        run.tick(roll);
    }
    if (before.z >= 1.9 || run.heading() == heading ||
        std::abs(run.transform().position.x - before.x) < 0.005) {
        fail("The roller did not roll forward and steer while moving");
    }
    run.tick({.held = 2, .pressed = 2});
    run.tick({.released = 2});
    if (std::abs(run.transform().position.z - 2.0) > 0.05 || run.heading() != 0) {
        fail("Restart did not restore the start pose");
    }
    run.tick({.held = 1, .pressed = 1});
    run.tick({.released = 1});
    if (run.shape() != kagami::runtime::ShapeKind::Box) {
        fail("Switching to the cube did not replace the collider");
    }
    run.verifyReplay();
    std::cout << "Controls and journal replay passed\n";
}

void verifyFormMomentum(kagami::runtime::Registry scene, SimulationLibrary& library) {
    scene.get<Transform>(rollerIn(scene))->position.y = 3.0;
    Run run(scene, library);
    for (int tick = 0; tick < 14; ++tick) {
        run.tick();
    }
    const double height = run.transform().position.y;
    run.tick({.held = 1, .pressed = 1});
    if (run.shape() != kagami::runtime::ShapeKind::Box ||
        run.transform().position.y > height - 0.025) {
        fail("Changing form in the air did not preserve downward momentum");
    }
    run.verifyReplay();
    std::cout << "Form change preserved falling momentum, journal replay passed\n";
}

void verifyWall(kagami::runtime::Registry scene, SimulationLibrary& library) {
    scene.get<Transform>(rollerIn(scene))->position = {2.91, 0.53, 2.2};
    Run run(scene, library);
    for (int tick = 0; tick < 25; ++tick) {
        run.tick();
    }
    run.tick({.held = 1, .pressed = 1});
    run.tick({.released = 1});
    if (run.shape() != kagami::runtime::ShapeKind::Box) {
        fail("Wall test could not switch to the cube");
    }
    ActionState turn;
    turn.axes[1] = -1;
    int blockedTicks = 0;
    for (int tick = 0; tick < 18; ++tick) {
        const double heading = run.heading();
        run.tick(turn);
        if (run.heading() == heading) {
            ++blockedTicks;
        }
    }
    if (blockedTicks == 0 || run.heading() == 0 || run.transform().position.x > 2.94) {
        fail("Wall test did not first allow turning and then reject an overlap");
    }
    run.verifyReplay();
    std::cout << "Wall blocked " << blockedTicks << " turns, journal replay passed\n";
}

void verifySlope(kagami::runtime::Registry scene, SimulationLibrary& library, bool cube) {
    scene.get<Transform>(rollerIn(scene))->position = {0, 0.53, -3.35};
    Run run(scene, library);
    for (int tick = 0; tick < 25; ++tick) {
        run.tick();
    }
    if (cube) {
        run.tick({.held = 1, .pressed = 1});
        run.tick({.released = 1});
        if (run.shape() != kagami::runtime::ShapeKind::Box) {
            fail("The slope comparison did not begin in cube form");
        }
    }
    for (int tick = 0; tick < 30; ++tick) {
        run.tick();
    }

    ActionState roll;
    roll.axes[0] = 1;
    constexpr int limit = 12 * World::kTicksPerSecond;
    constexpr double summitZ = -11.5;
    double furthest = run.transform().position.z;
    double maxRollback = 0;
    int climbTicks = 0;
    for (int tick = 1; tick <= limit; ++tick) {
        run.tick(roll);
        const auto [x, y, z] = run.transform().position;
        furthest = std::min(furthest, z);
        maxRollback = std::max(maxRollback, z - furthest);
        if (z <= summitZ && y > 3.3 && std::abs(x) < 3.0) {
            climbTicks = tick;
            break;
        }
    }
    run.verifyReplay();
    const auto [x, y, z] = run.transform().position;
    std::cout << (cube ? "Cube" : "Roller") << " summit tick " << climbTicks << ", max rollback "
              << maxRollback << " m, final pose (" << x << ", " << y << ", " << z
              << "), journal replay passed\n";
    if (!cube && climbTicks == 0) {
        fail("The roller did not reach the summit within the simulation limit");
    }
}
void verifyCourse(const kagami::runtime::Registry& scene, SimulationLibrary& library, bool second) {
    Run run(scene, library);
    std::uint64_t lastButtons = 0;
    const double gate = second ? -22.0 : -18.0;
    for (int tick = 0; tick < 60 * 105; ++tick) {
        const auto [x, y, z] = run.transform().position;
        const int stage = static_cast<int>(run.state(3));
        if (run.state(5) != 0) {
            if (run.state(4) != 0) {
                fail("The continuous course respawned before completing");
            }
            run.verifyReplay();
            run.tick({.held = 4, .pressed = 4});
            const auto next = kagami::parseGuid(second ? "cc217505-cbae-4aaf-875a-52097cc4cc86"
                                                       : "ae884d96-b5d9-425a-9d72-d6adc5e80002");
            if (!run.requests(*next)) {
                fail("The finish did not request its next chapter");
            }
            std::cout << "Level " << (second ? 2 : 1) << " completed in " << tick
                      << " ticks without a fall; journal replay and next level passed\n";
            return;
        }
        ActionState input;
        if (tick >= 30) {
            input.axes[0] = 1;
            const double desired = std::clamp(x * .27, -.42, .42);
            const double error = std::remainder(desired - run.heading(), 2 * std::numbers::pi);
            input.axes[1] = static_cast<float>(std::clamp(-error * 6, -1.0, 1.0));
            if (tick % 2 == 0) {
                if (stage == 0 && z < gate + 1.7 && z > gate - 2.5) {
                    input.held = 4;
                } else if (second && ((stage == 1 && z < -44.15 && z > -45.9) ||
                                      (stage == 3 && z < -69.2 && z > -70.9))) {
                    input.held = 8;
                }
            }
        }
        input.pressed = input.held & ~lastButtons;
        input.released = lastButtons & ~input.held;
        lastButtons = input.held;
        run.tick(input);
    }
    const auto [x, y, z] = run.transform().position;
    std::cerr << "Course " << (second ? 2 : 1) << " stopped at stage " << run.state(3) << " (" << x
              << ", " << y << ", " << z << "), falls " << run.state(4) << '\n';
    fail("The complete input route did not reach the course finish");
}

void verifyLevel3(const kagami::runtime::Registry& scene, SimulationLibrary& library) {
    Run run(scene, library);
    int observedStage = 0;
    std::uint64_t lastButtons = 0;
    for (int tick = 0; tick < 60 * 95; ++tick) {
        const int stage = static_cast<int>(run.state(3));
        const auto [x, y, z] = run.transform().position;
        if (stage != observedStage) {
            std::cout << "Saltworks stage " << stage << " at tick " << tick << " (" << x << ", "
                      << y << ", " << z << ")\n";
            observedStage = stage;
        }
        if (run.state(5) != 0) {
            if (run.state(4) != 0) {
                fail("The continuous route respawned before it completed");
            }
            run.verifyReplay();
            run.tick({.held = 2, .pressed = 2});
            if (!run.requestsRestart()) {
                fail("Restart did not request a fresh Saltworks scene");
            }
            std::cout << "Saltworks completed in " << tick << " ticks with " << run.state(4)
                      << " falls; journal replay passed\n";
            return;
        }

        ActionState input;
        if (tick >= 30) {
            input.axes[0] = 1;
            const double desired = std::clamp(x * 0.27, -0.42, 0.42);
            const double error = std::remainder(desired - run.heading(), 2 * std::numbers::pi);
            input.axes[1] = static_cast<float>(std::clamp(-error * 6, -1.0, 1.0));
            if (tick % 2 == 0) {
                if ((stage == 0 && z < -31 && z > -35) ||
                    (stage == 1 && z < -62 && z > -66 && run.state(1) == 1) ||
                    (stage == 4 && z < -120 && z > -124)) {
                    input.held = 4;
                } else if ((stage == 1 && z < -62.3 && run.state(1) == 0) ||
                           (stage == 2 && z < -81.1 && run.state(1) == 1)) {
                    input.held = 1;
                } else if (stage == 2 && z < -83.0 && z > -84.8) {
                    input.held = 8;
                }
            }
        }
        input.pressed = input.held & ~lastButtons;
        input.released = lastButtons & ~input.held;
        lastButtons = input.held;
        run.tick(input);
    }
    const auto [x, y, z] = run.transform().position;
    std::cerr << "Saltworks route stopped at stage " << observedStage << " (" << x << ", " << y
              << ", " << z << ") with " << run.state(4) << " falls\n";
    fail("The full Saltworks input route did not reach the collection pad");
}

void verifyLevel3Gates(kagami::runtime::Registry scene, SimulationLibrary& library) {
    const auto actor = rollerIn(scene);
    scene.get<Transform>(actor)->position = {0, 4.24, -154};
    Run shortcut(scene, library);
    for (int tick = 0; tick < 30; ++tick) {
        shortcut.tick();
    }
    if (shortcut.state(5) != 0) {
        fail("The collection pad accepted a run without the required relays");
    }

    scene.get<Transform>(actor)->position = {0, -10, -68};
    auto& saved = scene.get<ScriptState>(actor)->values;
    saved[2] = 3;
    saved[3] = 2;
    Run retry(scene, library);
    retry.tick();
    if (retry.state(3) != 2 || retry.state(4) != 1 ||
        std::abs(retry.transform().position.z + 64.0) > 0.05) {
        fail("Falling did not keep relay progress and restore the last checkpoint");
    }
    retry.verifyReplay();

    scene.get<Transform>(actor)->position = {0, 5.54, -83};
    saved[2] = 4;
    saved[3] = 3;
    Run shortLaunch(scene, library);
    for (int tick = 0; tick < 30; ++tick) {
        shortLaunch.tick();
    }
    if (shortLaunch.state(3) != 2 || shortLaunch.state(4) != 0) {
        fail("Landing on the launch pad did not re-arm it");
    }
    shortLaunch.verifyReplay();
}

} // namespace

int main(int argc, char** argv) {
    if (argc < 2 || argc > 3) {
        fail("usage: balanceball_lab_test COOKED_ASSETS [level1|level2|level3]");
    }
    auto library = check(SimulationLibrary::open(argv[1]));
    if (argc == 3) {
        const std::string_view choice = argv[2];
        if (choice == "level1" || choice == "level2") {
            const bool second = choice == "level2";
            const auto level = kagami::parseGuid(second ? "ae884d96-b5d9-425a-9d72-d6adc5e80002"
                                                        : "ae884d96-b5d9-425a-9d72-d6adc5e80001");
            const auto assets = check(kagami::runtime::AssetLibrary::open(argv[1]));
            const auto* entry = assets.manifest().findByName(choice);
            if (entry == nullptr || entry->guid != *level) {
                fail("The selected menu name did not resolve to the intended scene");
            }
            verifyCourse(*check(library.prefab(*level)), library, second);
            return 0;
        }
        if (choice != "level3") {
            fail("Unknown level test");
        }
        const auto level = kagami::parseGuid("cc217505-cbae-4aaf-875a-52097cc4cc86");
        const auto assets = check(kagami::runtime::AssetLibrary::open(argv[1]));
        const auto* start = assets.manifest().findByName("level3");
        if (start == nullptr || start->guid != *level) {
            fail("The Player start name does not resolve to the Saltworks scene");
        }
        const auto* scene = check(library.prefab(*level));
        verifyLevel3(*scene, library);
        verifyLevel3Gates(*scene, library);
        return 0;
    }
    const auto sceneId = kagami::parseGuid("9ed1b146-90d8-45f0-aafa-c2e9c70a6cb8");
    const auto* scene = check(library.prefab(*sceneId));
    verifyControls(*scene, library);
    verifyFormMomentum(*scene, library);
    verifyWall(*scene, library);
    verifySlope(*scene, library, false);
    verifySlope(*scene, library, true);
}
