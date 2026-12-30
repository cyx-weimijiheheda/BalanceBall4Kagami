// SPDX-License-Identifier: Apache-2.0
#include <kagami/core/guid.hpp>
#include <kagami/runtime/simulation_library.hpp>
#include <kagami/runtime/world.hpp>

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <iostream>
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
} // namespace

int main(int argc, char** argv) {
    if (argc != 2) {
        fail("usage: balanceball_lab_test COOKED_ASSETS");
    }
    auto library = check(SimulationLibrary::open(argv[1]));
    const auto sceneId = kagami::parseGuid("9ed1b146-90d8-45f0-aafa-c2e9c70a6cb8");
    const auto* scene = check(library.prefab(*sceneId));
    verifyControls(*scene, library);
    verifyFormMomentum(*scene, library);
    verifyWall(*scene, library);
    verifySlope(*scene, library, false);
    verifySlope(*scene, library, true);
}
