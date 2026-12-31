// SPDX-License-Identifier: Apache-2.0
#include <kagami/core/guid.hpp>
#include <kagami/runtime/assets.hpp>
#include <kagami/runtime/simulation_library.hpp>
#include <kagami/runtime/world.hpp>

#include <algorithm>
#include <array>
#include <bit>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <iostream>
#include <numbers>
#include <span>
#include <string>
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

Entity namedEntity(const kagami::runtime::Registry& scene, std::string_view value) {
    for (const Entity entity : scene.entities()) {
        const auto* name = scene.get<Name>(entity);
        if (name != nullptr && kagami::runtime::textOf(name->value) == value) {
            return entity;
        }
    }
    fail(value);
}

Entity rollerIn(const kagami::runtime::Registry& scene) {
    return namedEntity(scene, "roller");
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

    [[nodiscard]] double objective() const {
        return world_.registry()
            .get<ScriptState>(namedEntity(world_.registry(), "guide"))
            ->values[6];
    }

    [[nodiscard]] double relicCount() const {
        return world_.registry()
            .get<ScriptState>(namedEntity(world_.registry(), "relic register"))
            ->values[0];
    }

    [[nodiscard]] const kagami::runtime::CameraRig& camera() const {
        return *world_.registry().get<kagami::runtime::CameraRig>(
            namedEntity(world_.registry(), "camera"));
    }

    [[nodiscard]] double entityState(std::string_view name, std::size_t slot) const {
        return world_.registry()
            .get<ScriptState>(namedEntity(world_.registry(), name))
            ->values.at(slot);
    }

    [[nodiscard]] Transform entityTransform(std::string_view name) const {
        const auto& registry = world_.registry();
        return *registry.get<Transform>(namedEntity(registry, name));
    }

    // Focused mechanism fixtures can approach authored triggers without replaying
    // the entire route. The placement is journaled like any other world command.
    void placeAt(Transform pose) {
        static_cast<void>(check(world_.apply(kagami::runtime::SetTransform{roller_, pose})));
    }

    void visitAuthored(std::string_view name) {
        auto pose = entityTransform(std::string(name) + " body 1");
        if (name.starts_with("Unity door")) {
            // Approach the panel from its local +Z side using the actual contact hull.
            const double yaw = 2 * std::atan2(pose.rotation.y, pose.rotation.w);
            pose.position.x += .79 * std::sin(yaw);
            pose.position.z += .79 * std::cos(yaw);
        }
        placeAt(pose);
        for (int step = 0; step < 12; ++step) {
            tick();
        }
    }

    [[nodiscard]] bool authoredRemoved(std::string_view name) const {
        return entityState(name, 0) == 1 &&
               entityTransform(std::string(name) + " body 1").position.y < -100;
    }

    [[nodiscard]] bool authoredVisualVisible(std::string_view name) const {
        const auto& registry = world_.registry();
        const auto marker = namedEntity(registry, name);
        const auto height = registry.get<Transform>(marker)->position.y;
        const auto authoredHeight = registry.get<ScriptState>(marker)->values[1];
        return std::abs(height - authoredHeight) < .001;
    }

    [[nodiscard]] bool unityOverviewActive() const {
        return world_.registry()
                   .get<kagami::runtime::VirtualCamera>(
                       namedEntity(world_.registry(), "Unity overview"))
                   ->active != 0;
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
struct Stop {
    double z;
    int form = -1;
    std::uint64_t operation = 0;
    double x = 0;
};

constexpr Stop kLevel1[]{{-18, 1, 4}, {-23.5, 3}, {-82, 2, 8}, {-101, 0, 0, 4.4}};
constexpr Stop kLevel2[]{{-22, 1, 4}, {-44, 2, 8},  {-69, 2, 8},
                         {-86, 5},    {-128, 2, 8}, {-143, 4, 0, -5}};
ActionState steerTo(const Run& run, double targetX, double targetZ) {
    const auto& position = run.transform().position;
    const double dx = position.x - targetX;
    const double dz = position.z - targetZ;
    const double range = std::hypot(dx, dz);
    const double error = std::remainder(std::atan2(dx, dz) - run.heading(), 2 * std::numbers::pi);
    ActionState input;
    input.axes[1] = static_cast<float>(std::clamp(-error * 7, -1.0, 1.0));
    if (std::abs(error) > .22 || range < .84) {
        input.held = 32;
    } else {
        input.axes[0] = static_cast<float>(std::clamp(range * .30, .40, .84));
    }
    return input;
}

constexpr std::array kFilterPath{
    std::array{24.25, -90.75},  std::array{24.25, -98.25},  std::array{31.75, -98.25},
    std::array{31.75, -105.75}, std::array{39.25, -105.75}, std::array{39.25, -113.25},
    std::array{46.75, -113.25}, std::array{46.75, -105.75}, std::array{54.25, -105.75},
    std::array{54.25, -120.0},  std::array{62.5, -120.0},   std::array{62.5, -126.0},
    std::array{17.75, -126.0},  std::array{17.75, -101.2},  std::array{1.0, -101.2},
};
constexpr Stop kLevel3[]{{-33, -1, 4}, {-64, 1, 4},  {-83, 2, 8},     {-96, 6},
                         {-122, 2, 8}, {-176, 2, 8}, {-191, 4, 0, 6}, {-198.8, 2, 0, 2.3}};

void verifyCourse(const kagami::runtime::Registry& scene, SimulationLibrary& library, int level,
                  std::span<const Stop> stops) {
    Run run(scene, library);
    std::uint64_t lastButtons = 0;
    unsigned forms = 0;
    std::size_t launches = 0;
    std::size_t mazePoint = 0;
    for (int tick = 0; tick < 60 * 325; ++tick) {
        const auto [x, y, z] = run.transform().position;
        const auto stage = static_cast<std::size_t>(run.state(3));
        const auto form = static_cast<unsigned>(run.state(1));
        forms |= 1U << form;
        if (run.state(5) != 0) {
            unsigned expectedForms = 1U;
            for (const Stop& stop : stops) {
                if (stop.form >= 0) {
                    expectedForms |= 1U << static_cast<unsigned>(stop.form);
                }
            }
            if (run.state(4) != 0 || forms != expectedForms || launches == 0) {
                std::cerr << "Forms " << forms << ", launches " << launches << ", falls "
                          << run.state(4) << '\n';
                fail("The route must use its designated forms and complete without falling");
            }
            run.verifyReplay();
            if (level != 3) {
                run.tick({.held = 4, .pressed = 4});
                const auto next =
                    kagami::parseGuid(level == 2 ? "cc217505-cbae-4aaf-875a-52097cc4cc86"
                                                 : "ae884d96-b5d9-425a-9d72-d6adc5e80002");
                if (!run.requests(*next)) {
                    fail("The finish did not request its next chapter");
                }
            } else {
                run.tick({.held = 2, .pressed = 2});
                if (!run.requestsRestart()) {
                    fail("Restart did not request a fresh Saltworks scene");
                }
            }
            std::cout << "Level " << level << " completed in " << tick << " ticks with " << launches
                      << " launches using " << std::popcount(forms)
                      << " forms; journal replay passed\n";
            return;
        }

        ActionState input;
        if (tick >= 30) {
            input.axes[0] = 1;
            double targetX = 0;
            if (stage < stops.size() && z < stops[stage].z + 16) {
                targetX = stops[stage].x;
            }
            // Follow one side of the district's central structure before rejoining at the turf.
            constexpr std::array forks{
                std::array{-63.0, -72.5, -2.55},
                std::array{-110.0, -121.0, 3.6},
                std::array{-158.0, -168.7, -3.8},
            };
            const auto& fork = forks.at(static_cast<std::size_t>(level - 1));
            if (z < fork[0] && z > fork[1]) {
                targetX = fork[2];
            }
            if (level == 2 && stage == 5 && z > -137) {
                targetX = 0;
            }
            const bool tower = level == 3 && stage == 4;
            const bool sideCourt =
                ((level == 1 && stage == 3) || (level == 3 && stage == 6)) && form == 2;
            const bool lowerBasin = level == 3 && stage == 5 && z < -157;
            const bool turfApproach = lowerBasin && z < fork[1] && std::abs(x) > 1.25;
            const bool goalApproach = level == 3 && stage == 7;
            const double maxHeading = sideCourt || turfApproach || goalApproach ? 1.12 : .49;
            const double desired = std::clamp((x - targetX) * .27, -maxHeading, maxHeading);
            const double error = std::remainder(desired - run.heading(), 2 * std::numbers::pi);
            input.axes[1] = static_cast<float>(std::clamp(-error * 6, -1.0, 1.0));
            if (stage < stops.size() && tick % 2 == 0 && run.state(7) == 0) {
                const Stop& stop = stops[stage];
                if (z < stop.z + 1.55 && z > stop.z - 2.1 && std::abs(x - stop.x) < 1.65) {
                    if (stop.form >= 0 && form != static_cast<unsigned>(stop.form)) {
                        input.held = 1;
                    } else {
                        input.held = stop.operation;
                    }
                }
            }
            if (tower && run.state(7) == 0 && run.objective() != 0 && z < -120.35 && z > -123.4 &&
                std::abs(x) < 1.75 && form == 2) {
                const double heading = std::remainder(run.heading(), 2 * std::numbers::pi);
                input.axes[1] = static_cast<float>(std::clamp(heading * 6, -1.0, 1.0));
                input.held = 32;
                if (run.state(6) < 78) {
                    input.axes[2] = 1;
                } else if (std::abs(heading) < .02 && tick % 2 == 0) {
                    input.held |= 8;
                }
            }
            if ((sideCourt || lowerBasin || goalApproach) && input.held == 0 &&
                std::abs(error) > .25) {
                input.held = 32;
            }
        }
        if (level == 3 && stage == 4 && mazePoint < kFilterPath.size()) {
            auto [targetX, targetZ] = kFilterPath[mazePoint];
            const double range = std::hypot(x - targetX, z - targetZ);
            if (range < .87 && (targetX != 62.5 || targetZ != -120 || run.objective() != 0)) {
                ++mazePoint;
            }
            input = steerTo(run, targetX, targetZ);
        }
        if (((level == 1 && stage == 2) || (level == 3 && stage == 5)) && form == 2 &&
            run.state(7) == 0 && std::abs(z - stops[stage].z) < 1.69 && std::abs(x) < 1.8) {
            const auto heading = std::remainder(run.heading(), 2 * std::numbers::pi);
            input.axes[1] = static_cast<float>(std::clamp(heading * 6, -1.0, 1.0));
            input.held = 32;
            if (std::abs(heading) <= .05 && tick % 2 == 0) {
                input.held |= 8;
            }
        }
        if (level == 2 && stage == 4 && form == 2 && run.state(7) == 0 && z < -126.4 &&
            z > -130.1 && run.state(6) > 26) {
            input.axes[2] = -1;
            input.held = 32;
        }
        input.pressed = input.held & ~lastButtons;
        input.released = lastButtons & ~input.held;
        lastButtons = input.held;
        const bool wasInFlight = run.state(7) != 0;
        const auto falls = run.state(4);
        run.tick(input);
        if (run.state(4) != falls) {
            std::cerr << "Fall at stage " << stage << " (" << x << ", " << y << ", " << z
                      << "), heading " << run.heading() << '\n';
        }
        if (!wasInFlight && run.state(7) != 0) {
            ++launches;
            std::cout << "Launch " << launches << " from stage " << stage << " at z " << z
                      << ", elevation " << run.state(6) << " degrees\n";
        }
    }
    const auto [x, y, z] = run.transform().position;
    std::cerr << "Course " << level << " stopped at stage " << run.state(3) << " (" << x << ", "
              << y << ", " << z << "), form " << run.state(1) << ", falls " << run.state(4)
              << ", maze waypoint " << mazePoint << '\n';
    fail("The complete input route did not reach the course finish");
}

void verifyFootball(kagami::runtime::Registry scene, SimulationLibrary& library) {
    const auto actor = rollerIn(scene);
    ActionState aim;
    aim.axes[2] = 1;
    aim.held = 9;
    aim.pressed = 9;
    Run outside(scene, library);
    for (int tick = 0; tick < 30; ++tick) {
        outside.tick();
    }
    outside.tick(aim);
    if (outside.camera().yaw <= 0) {
        fail("E should orbit the camera clockwise when no launch pad has focus");
    }
    outside.tick({.held = 64, .pressed = 64});
    if (std::abs(outside.camera().yaw) > .001) {
        fail("C did not reset the orbit angle to the player's heading");
    }
    if (outside.state(1) != 0 || outside.state(6) != 48 || outside.state(7) != 0) {
        fail("Form and launch actions must be scoped to their stations");
    }

    scene.get<Transform>(actor)->position = {0, 3.76, -82};
    scene.get<ScriptState>(actor)->values[3] = 2;
    Run inside(scene, library);
    for (int tick = 0; tick < 30; ++tick) {
        inside.tick();
    }
    inside.tick({.held = 1, .pressed = 1});
    aim.held = 0;
    aim.pressed = 0;
    for (int tick = 0; tick < 24; ++tick) {
        inside.tick(aim);
    }
    if (inside.shape() != kagami::runtime::ShapeKind::Sphere || inside.state(1) != 2 ||
        inside.state(6) <= 55) {
        fail("The football station did not enable the sphere and its elevation "
             "control");
    }
    const auto raised = inside.state(6);
    aim.axes[2] = -1;
    for (int tick = 0; tick < 21; ++tick) {
        inside.tick(aim);
    }
    if (inside.state(6) >= raised - 15) {
        fail("Lowering the football aim did not update elevation");
    }
    inside.tick({.held = 8, .pressed = 8});
    if (inside.state(7) == 0 || inside.transform().position.y <= 3.7) {
        fail("Space on the marked playing surface did not launch the football");
    }
    inside.verifyReplay();

    scene.get<Transform>(actor)->position.x = 2.0;
    Run rim(scene, library);
    for (int tick = 0; tick < 30; ++tick) {
        rim.tick();
    }
    rim.tick({.held = 1, .pressed = 1});
    for (int tick = 0; tick < 30; ++tick) {
        rim.tick(aim);
    }
    rim.tick({.held = 8, .pressed = 8});
    if (rim.state(1) != 2 || rim.state(6) != 48 || rim.state(7) != 0) {
        fail("The converter rim must allow changing form outside the marked launch surface");
    }
    rim.verifyReplay();
}

void verifyLowGantry(kagami::runtime::Registry scene, SimulationLibrary& library) {
    const auto actor = rollerIn(scene);
    scene.get<Transform>(actor)->position = {0, 6.26, -126.6};
    scene.get<ScriptState>(actor)->values[3] = 4;
    scene.get<ScriptState>(namedEntity(scene, "guide"))->values[6] = 1;
    const auto cross = [&](double elevation) {
        scene.get<ScriptState>(actor)->values[6] = elevation;
        Run run(scene, library);
        for (int tick = 0; tick < 30; ++tick) {
            run.tick();
        }
        run.tick({.held = 1, .pressed = 1});
        for (int tick = 0; tick < 18; ++tick) {
            run.tick();
        }
        // Entering a new form initializes its aiming angle. Drive the setting with normal input.
        ActionState aim;
        aim.axes[2] = -1;
        for (int tick = 0; tick < static_cast<int>(48 - elevation); ++tick) {
            run.tick(aim);
        }
        run.tick({.held = 8, .pressed = 8});
        if (run.state(7) == 0) {
            fail("The gantry trial was unable to launch from the marked pad");
        }
        for (int tick = 0; tick < 150; ++tick) {
            run.tick();
        }
        run.verifyReplay();
        return run.state(3) > 4;
    };
    if (cross(48) || !cross(25)) {
        fail("The low gantry must reject the steep shot and admit the low shot");
    }
}

void verifyNorthernMazeRoute(kagami::runtime::Registry scene, SimulationLibrary& library) {
    const auto actor = rollerIn(scene);
    scene.get<Transform>(actor)->position = {24.25, 5.6, -90.75};
    auto& state = scene.get<ScriptState>(actor)->values;
    state[0] = 1.5 * std::numbers::pi;
    state[1] = 6;
    state[3] = 4;
    auto* body = scene.get<RigidBody>(actor);
    const auto* icosahedron = scene.get<RigidBody>(namedEntity(scene, "icosahedron-form"));
    body->collider = icosahedron->collider;
    body->density = icosahedron->density;
    body->friction = icosahedron->friction;
    Run run(scene, library);
    constexpr std::array path{
        std::array{39.25, -90.75}, std::array{39.25, -98.25}, std::array{46.75, -98.25},
        std::array{46.75, -90.75}, std::array{48.8, -92.0},   std::array{62.5, -92.0},
        std::array{62.5, -98.25},  std::array{54.25, -98.25}, std::array{54.25, -120.0},
        std::array{62.5, -120.0},
    };
    std::size_t step = 0;
    for (int tick = 0; tick < 8100; ++tick) {
        if (run.objective() != 0) {
            std::cout << "Northern furnace route reached the shared key chamber\n";
            return;
        }
        const auto [targetX, targetZ] = path[step];
        const auto& position = run.transform().position;
        if (std::hypot(position.x - targetX, position.z - targetZ) < .87 &&
            step + 1 < path.size()) {
            ++step;
        }
        run.tick(steerTo(run, targetX, targetZ));
    }
    const auto& position = run.transform().position;
    std::cerr << "Northern route waypoint " << step << " at " << position.x << ", " << position.z
              << '\n';
    fail("Northern furnace route did not reach the shared key chamber");
}

void verifyUpperArchive(kagami::runtime::Registry scene, SimulationLibrary& library) {
    const auto actor = rollerIn(scene);
    scene.get<Transform>(actor)->position = {1.85, 19.31, -131.5};
    auto& state = scene.get<ScriptState>(actor)->values;
    state[0] = 1.5 * std::numbers::pi;
    state[1] = 2;
    state[3] = 5;
    auto* body = scene.get<RigidBody>(actor);
    const auto* football = scene.get<RigidBody>(namedEntity(scene, "football-form"));
    body->shape = football->shape;
    body->collider = football->collider;
    body->radius = football->radius;
    body->density = football->density;
    body->friction = football->friction;
    Run run(scene, library);
    constexpr std::array waypoints{
        std::array{28.0, -131.5}, std::array{28.0, -142.0}, std::array{3.5, -142.0},
        std::array{3.5, -154.0},  std::array{53.5, -154.0}, std::array{53.5, -158.0},
        std::array{57.3, -158.0}, std::array{57.3, -145.0}, std::array{61.8, -145.0},
    };
    std::size_t step = 0;
    for (int tick = 0; tick < 7200; ++tick) {
        const auto [x, y, z] = run.transform().position;
        const auto [targetX, targetZ] = waypoints[step];
        if (run.relicCount() == 1 && y > 44) {
            std::cout << "Upper archive relic reached after " << tick << " ticks\n";
            return;
        }
        if (std::hypot(x - targetX, z - targetZ) < .87 && step + 1 < waypoints.size()) {
            ++step;
        }
        run.tick(steerTo(run, targetX, targetZ));
    }
    const auto [x, y, z] = run.transform().position;
    std::cerr << "Upper archive waypoint " << step << " at " << x << ", " << y << ", " << z << '\n';
    fail("The upper relic was unreachable through the switchbacks");
}

void verifyLevel3Gate(kagami::runtime::Registry scene, SimulationLibrary& library) {
    scene.get<Transform>(rollerIn(scene))->position = {0, 4.24, -201};
    Run shortcut(scene, library);
    for (int tick = 0; tick < 30; ++tick) {
        shortcut.tick();
    }
    if (shortcut.state(5) != 0) {
        fail("The collection pad accepted a run without the required route");
    }
}

// Original L001 Floating Courtyard: no pose or progress seeding. The importer must
// preserve the authored start yaw in the roller Transform, matching Unity Place().
void verifyUnityCourtyard(const kagami::runtime::Registry& scene, SimulationLibrary& library) {
    Run run(scene, library);
    constexpr std::array<std::array<double, 2>, 12> waypoints{{{-7.5, 11.5},
                                                               {-5.8, 11.5},
                                                               {11.5, 11.5},
                                                               {23, 11.5},
                                                               {23, -11},
                                                               {9.3, -10.5},
                                                               {-6.4, -10.5},
                                                               {-8.1, -10.5},
                                                               {-16.5, -10.5},
                                                               {-19.5, -11.5},
                                                               {-19.5, 3.6},
                                                               {-15, 3.3}}};
    std::size_t stage = 0;
    bool pressed = false;
    int bridgeWait = 90;
    for (int tick = 0; tick < 11000; ++tick) {
        ActionState input;
        if (stage == 6 && bridgeWait > 0) {
            input.held = 32;
            run.tick(input);
            --bridgeWait;
            continue;
        }
        const auto& pos = run.transform().position;
        const auto target = waypoints[stage];
        const double range = std::hypot(pos.x - target[0], pos.z - target[1]);
        if (stage == 0 && run.entityState("Unity progress", 4) > 0) {
            ++stage;
            continue;
        }
        if (stage == 7 && range < .8 && run.state(6) == 0) {
            input.held = 32;
            if (!pressed) {
                input.held |= 1;
                input.pressed = 1;
            } else {
                input.released = 1;
            }
            pressed = !pressed;
        } else {
            if (stage == 7 && run.state(6) == 1) {
                ++stage;
                continue;
            }
            if (stage > 0 && stage != 7 && range < .8 && stage < waypoints.size() - 1) {
                ++stage;
                continue;
            }
            const double desired = stage == 0 && pos.x < -12
                                       ? -std::numbers::pi / 2 + std::atan((pos.z - 12.45) * .55)
                                       : std::atan2(pos.x - target[0], pos.z - target[1]);
            const double error = std::remainder(desired - run.heading(), 2 * std::numbers::pi);
            if (std::abs(error) > .06) {
                input.axes[1] = static_cast<float>(std::clamp(-error * 12, -1., 1.));
                // The tetrahedron's current Shift impulse is too strong for its mass;
                // coast while turning it rather than invoking the optional brake.
                if (std::abs(error) > .4 && stage > 0 && run.state(6) == 0) {
                    input.held = 32;
                }
            } else {
                input.axes[0] = static_cast<float>(std::clamp(range * .6, .5, 1.));
            }
        }
        run.tick(input);
        if (run.entityState("Unity attempts", 0) != 0) {
            fail("Original L001 route fell");
        }
        if (run.entityState("Unity progress", 7) != 0) {
            if (run.state(6) != 1 || run.entityState("Unity progress", 4) != 1 ||
                run.entityState("Unity progress", 6) != 1) {
                fail("Original L001 missed plate, form, or passage");
            }
            run.verifyReplay();
            run.tick({.held = 4, .pressed = 4});
            if (!run.requests(*kagami::parseGuid("3aec1353-1272-5ada-8c26-134d3dde6e0e"))) {
                fail("Original L001 finish did not request L002");
            }
            std::cout << "Original L001 full route clear at tick " << tick
                      << ", zero falls, journal replay and next level passed\n";
            return;
        }
    }
    fail("Original L001 route did not finish");
}

void verifyUnityHighRuins(const kagami::runtime::Registry& scene, SimulationLibrary& library) {
    Run run(scene, library);
    int ticks = 0;
    bool returnedToSummit = false;
    const auto tick = [&](ActionState action = {}) {
        const double falls = run.entityState("Unity attempts", 0);
        run.tick(action);
        if (run.entityState("Unity attempts", 0) > falls) {
            const auto position = run.transform().position;
            returnedToSummit = std::hypot(position.x - 4.1, position.z + 17.0) < .2 &&
                               std::abs(position.y - 18.1) < .15;
        }
        ++ticks;
    };
    const auto progress = [&](std::size_t slot) { return run.entityState("Unity progress", slot); };
    // Use full roll on the authored slopes and bridges, braking only for turns/stops.
    // This follows the normal input route without changing transforms or script state.
    const auto drive = [&](double x, double z, double radius, int limit = 3000) {
        for (int step = 0; step < limit; ++step) {
            const auto position = run.transform().position;
            const double dx = position.x - x;
            const double dz = position.z - z;
            if (std::hypot(dx, dz) < radius || progress(7) != 0) {
                for (int stop = 0; stop < 24; ++stop) {
                    tick({.held = 32});
                }
                return;
            }
            const double error =
                std::remainder(std::atan2(dx, dz) - run.heading(), 2 * std::numbers::pi);
            ActionState input;
            input.axes[1] = static_cast<float>(std::clamp(-error * 5, -1.0, 1.0));
            if (std::abs(error) < .5) {
                input.axes[0] = 1;
            } else {
                input.held = 32;
            }
            tick(input);
        }
        const auto stopped = run.transform().position;
        std::cerr << "High Ruins route stopped at (" << stopped.x << ", " << stopped.y << ", "
                  << stopped.z << ") before (" << x << ", " << z << "), heading " << run.heading()
                  << ", falls " << run.entityState("Unity attempts", 0) << '\n';
        fail("The roller did not reach its next High Ruins waypoint");
    };
    const auto convert = [&](double expectedForm) {
        tick({.held = 1, .pressed = 1});
        tick({.released = 1});
        for (int settle = 0; settle < 60; ++settle) {
            tick();
        }
        if (run.state(6) != expectedForm) {
            fail("The High Ruins converter did not select its intended form");
        }
    };

    drive(-15, 22, .45);
    // Cross the authored 4 s retracted / 1 s extended spikes at the start of a cycle.
    while (ticks % 300 != 0) {
        tick({.held = 32});
    }
    drive(1, 22, .7); // Pressure plate and opened entrance gate.
    if (progress(4) != 1) {
        fail("The High Ruins entrance did not record the pressure plate");
    }
    convert(3); // Dodecahedron ascent.
    drive(1, -15, 1.1, 4000);
    if (progress(5) != 1) {
        fail("The High Ruins summit seal did not activate");
    }
    drive(4, -17, .9);
    drive(29.8, -17, 1.1); // Pendulum gallery and upper converter.
    convert(4);            // Icosahedron spans both authored gaps.
    drive(57, -17, 1.1, 4000);
    if (progress(6) != 1) {
        fail("The High Ruins far-bank seal did not activate");
    }
    drive(57.35, 7, 1.5);
    for (int settle = 0; settle < 60; ++settle) {
        tick();
    }
    const double falls = run.entityState("Unity attempts", 0);
    if (progress(7) != 1 || falls > 1 || (falls == 1 && !returnedToSummit)) {
        std::cerr << "High Ruins goal " << progress(7) << ", falls " << falls << '\n';
        fail("The High Ruins route must finish and recover at its summit if it falls");
    }
    if (!run.authoredVisualVisible("Unity checkpoint feedback 1") ||
        run.authoredVisualVisible("Unity checkpoint feedback 2")) {
        fail("The original active checkpoint marker did not follow the saved checkpoint");
    }
    tick({.held = 4, .pressed = 4});
    const auto next = kagami::parseGuid("f662d037-7d1d-59be-8b58-db0565ac90d5");
    if (!run.requests(*next)) {
        fail("The High Ruins finish did not request the original Spiral Ruins scene");
    }
    run.verifyReplay();
    std::cout << "Original High Ruins completed in " << ticks - 1 << " ticks with " << falls
              << " summit checkpoint recoveries; next level and replay passed\n";
}

// Captured from a complete playthrough using only normal input. Replaying the
// recorded input from the authored spawn prevents a fixture from hiding missing route segments.
void verifyUnitySpiralRuins(const kagami::runtime::Registry& scene, SimulationLibrary& library) {
    Run run(scene, library);
    if (run.authoredVisualVisible("Unity lift hatch display")) {
        fail("The Anfield lift hatch must begin open");
    }
    std::ifstream input(BALANCEBALL_SPIRAL_REPLAY);
    std::string version;
    std::size_t ticks = 0;
    if (!(input >> version >> ticks) || version != "BALANCEBALL_ROUTE_V1" || ticks != 43807) {
        fail("Missing or invalid original Spiral Ruins replay");
    }
    for (std::size_t done = 0; done < ticks;) {
        std::size_t repeats = 0;
        ActionState action;
        if (!(input >> repeats >> action.held >> action.pressed >> action.released >>
              action.axes[0] >> action.axes[1] >> action.axes[2]) ||
            repeats == 0 || repeats > ticks - done) {
            fail("Invalid Spiral Ruins input record");
        }
        for (std::size_t i = 0; i < repeats; ++i) {
            run.tick(action);
        }
        done += repeats;
    }
    if (run.entityState("Unity progress", 7) != 1 || run.state(6) != 5 ||
        run.entityState("Unity route", 1) != 1 || run.entityState("Unity route", 2) != 1 ||
        run.entityState("Unity route", 3) != 1 || run.entityState("Unity attempts", 0) != 1) {
        fail("Spiral Ruins replay did not complete the original goal and all required flags");
    }
    if (!run.authoredVisualVisible("Unity lift hatch display")) {
        fail("The Anfield lift hatch visual did not close after the ascent");
    }
    run.verifyReplay();
    std::cout << "Original Spiral Ruins completed in " << ticks << " ticks, "
              << run.entityState("Unity attempts", 0)
              << " checkpoint falls; all route flags and journal replay passed\n";
}

void verifyUnityCourtyardInventory(const kagami::runtime::Registry& scene,
                                   SimulationLibrary& library) {
    Run run(scene, library);
    run.visitAuthored("Unity door 3");
    if (run.entityState("Unity door 3", 0) != 0) {
        fail("The Floating Courtyard optional door opened without its key");
    }
    run.visitAuthored("Unity key 4");
    if (!run.authoredRemoved("Unity key 4") || run.entityState("Unity progress", 3) != 1) {
        fail("The Floating Courtyard optional key was not collected");
    }
    run.visitAuthored("Unity door 3");
    if (!run.authoredRemoved("Unity door 3") || run.entityState("Unity progress", 3) != 0) {
        fail("The Floating Courtyard optional lock did not spend the key");
    }
    run.verifyReplay();
    std::cout << "Original Floating Courtyard: optional key, lock and replay passed\n";
}

void verifyUnityInventory(const kagami::runtime::Registry& scene, SimulationLibrary& library) {
    Run run(scene, library);
    const auto settle = [&] {
        for (int step = 0; step < 12; ++step) {
            run.tick();
        }
    };
    const auto key = [&] { return run.entityState("Unity progress", 3); };

    run.visitAuthored("Unity door 13");
    if (run.entityState("Unity door 13", 0) != 0 || key() != 0) {
        fail("The lift door opened without a key");
    }
    run.visitAuthored("Unity key 19");
    if (!run.authoredRemoved("Unity key 19") || key() != 1) {
        fail("The lift key was not collected");
    }
    run.visitAuthored("Unity key 14");
    if (run.authoredRemoved("Unity key 14") || key() != 1) {
        fail("A second key was collected while the key slot was occupied");
    }
    run.visitAuthored("Unity door 13");
    if (!run.authoredRemoved("Unity door 13") || key() != 0) {
        fail("The lift door did not consume one key and remove its collision panel");
    }
    run.visitAuthored("Unity key 14");
    if (!run.authoredRemoved("Unity key 14") || key() != 1) {
        fail("The optional key was unavailable after spending the first key");
    }
    run.visitAuthored("Unity door 9");
    if (!run.authoredRemoved("Unity door 9") || key() != 0) {
        fail("The optional lower door did not consume its key");
    }
    run.visitAuthored("Unity key 12");
    run.visitAuthored("Unity door 18");
    if (!run.authoredRemoved("Unity key 12") || !run.authoredRemoved("Unity door 18") ||
        key() != 0) {
        fail("The optional upper key and door did not work");
    }
    // All five authored relic sensors must be reachable independently of the key slot.
    for (int i = 23; i <= 27; ++i) {
        const std::string name = "Unity relic " + std::to_string(i);
        const auto pose = run.entityTransform(name + " body 1");
        run.visitAuthored(name);
        if (!run.authoredRemoved(name) || run.entityState("Unity relics", 0) != i - 22) {
            std::cerr << name << '\n';
            fail("An authored relic did not increment the collection exactly once");
        }
        run.placeAt(pose);
        settle();
        if (run.entityState("Unity relics", 0) != i - 22) {
            fail("Revisiting a collected relic incremented the counter");
        }
    }
    auto fallen = run.transform();
    fallen.position.y = -6;
    run.placeAt(fallen);
    settle();
    if (run.entityState("Unity attempts", 0) == 0 || run.entityState("Unity relics", 0) != 5 ||
        !run.authoredRemoved("Unity door 13")) {
        fail("A checkpoint fall discarded collected relics or an opened lock");
    }
    run.verifyReplay();
    run.tick({.held = 2, .pressed = 2});
    if (!run.requests(*kagami::parseGuid("f662d037-7d1d-59be-8b58-db0565ac90d5"))) {
        fail("R did not request a fresh Spiral Ruins scene");
    }
    Run fresh(scene, library);
    if (fresh.entityState("Unity relics", 0) != 0 || fresh.entityState("Unity door 13", 0) != 0 ||
        fresh.entityState("Unity key 19", 0) != 0) {
        fail("A fresh scene retained inventory or opened doors");
    }
    std::cout << "Original Spiral Ruins: three locks, three keys, five relics, fall, "
                 "restart request and journal replay passed\n";
}

void verifyUnitySpikes(const kagami::runtime::Registry& scene, SimulationLibrary& library) {
    Run run(scene, library);
    constexpr std::array<std::string_view, 2> traps{"Unity spikes 2", "Unity spikes 3"};
    const auto checkPhase = [&](bool extended) {
        for (const auto trap : traps) {
            const std::string name(trap);
            const auto body = run.entityTransform(name + " body 1").position;
            const auto home = run.entityTransform(name + " body home 1").position;
            if (run.entityState(trap, 5) != static_cast<double>(extended) ||
                (extended ? std::abs(body.y - home.y) > .001 : body.y > -100)) {
                fail("A timed spike trap did not switch collision with its displayed phase");
            }
        }
    };
    checkPhase(false);
    for (int i = 0; i < 245; ++i) {
        run.tick();
    }
    checkPhase(true);
    auto pose = run.entityTransform("Unity spikes 2 body 1");
    pose.position.y += .5;
    run.placeAt(pose);
    for (int i = 0; i < 12; ++i) {
        run.tick();
    }
    if (run.entityState("Unity attempts", 0) != 1) {
        fail("Contact with extended spikes did not request a checkpoint respawn");
    }
    for (int i = 0; i < 60; ++i) {
        run.tick();
    }
    checkPhase(false);
    run.verifyReplay();
    std::cout << "Original High Ruins: spike retraction, extension, contact and replay passed\n";
}

void verifyUnityTrapFloors(const kagami::runtime::Registry& scene, SimulationLibrary& library) {
    Run run(scene, library);
    const auto spawn = run.transform();
    const auto touch = [&](std::string_view floor) {
        auto pose = run.entityTransform(std::string(floor) + " body 1");
        pose.position.y += .85;
        run.placeAt(pose);
        for (int i = 0; i < 12; ++i) {
            run.tick();
        }
        if (run.entityState(std::string(floor) + " home", 3) == 0) {
            fail("Supporting contact did not arm the authored trap floor");
        }
        run.placeAt(spawn);
        const auto dropTicks = static_cast<int>(std::ceil(run.entityState(floor, 3) * 60));
        for (int i = 0; i < dropTicks; ++i) {
            run.tick();
        }
        if (run.entityTransform(floor).position.y > -100 ||
            run.entityTransform(std::string(floor) + " body 1").position.y > -100) {
            fail("The trap floor visual and body did not drop");
        }
    };
    const auto restored = [&](std::string_view floor) {
        const std::string name(floor);
        return std::abs(run.entityTransform(name + " body 1").position.y -
                        run.entityTransform(name + " body home 1").position.y) < .001;
    };
    touch("Unity floor 1");
    for (int i = 0; i < 130; ++i) {
        run.tick();
    }
    if (!restored("Unity floor 1")) {
        fail("Recurring trap floor did not return after its authored recovery delay");
    }
    touch("Unity floor 2");
    for (int i = 0; i < 130; ++i) {
        run.tick();
    }
    if (restored("Unity floor 2")) {
        fail("Nonrecurring trap floor returned without a checkpoint fall");
    }
    auto fallen = spawn;
    fallen.position.y = -6;
    run.placeAt(fallen);
    for (int i = 0; i < 12; ++i) {
        run.tick();
    }
    if (!restored("Unity floor 2")) {
        fail("A checkpoint fall did not restore the authored one-shot trap floor");
    }
    run.verifyReplay();
    std::cout << "Original Spiral Ruins: recurring and one-shot trap floors and replay passed\n";
}

void verifyUnityCameraDrive(const kagami::runtime::Registry& scene, SimulationLibrary& library) {
    Run straight(scene, library);
    for (int tick = 0; tick < 70; ++tick) {
        straight.tick();
    }
    const auto origin = straight.transform().position;
    const double startHeading = straight.heading();
    ActionState forward;
    forward.axes[0] = 1;
    double radians = 0;
    for (int tick = 0; tick < 46; ++tick) {
        const auto rotation = straight.transform().rotation;
        straight.tick(forward);
        if (tick >= 26) {
            const auto next = straight.transform().rotation;
            const auto dot = rotation.x * next.x + rotation.y * next.y + rotation.z * next.z +
                             rotation.w * next.w;
            radians += 2 * std::acos(std::min(1., std::abs(static_cast<double>(dot))));
        }
    }
    const auto stopped = straight.transform().position;
    if (-std::sin(startHeading) * (stopped.x - origin.x) -
            std::cos(startHeading) * (stopped.z - origin.z) <
        .35) {
        fail("W did not advance along the authored player heading");
    }
    const double rollSpeed = radians * 3;
    if (rollSpeed > 6.9) {
        fail("Sustained forward rolling exceeded the calibrated cube speed");
    }
    std::cout << "Unity cube forward rolling on spawn: " << rollSpeed
              << " rad/s over the final 20 ticks\n";
    for (const float orbitDirection : {-1.0F, 1.0F}) {
        Run run(scene, library);
        for (int tick = 0; tick < 30; ++tick) {
            run.tick();
        }
        ActionState orbitInput;
        orbitInput.axes[2] = orbitDirection;
        for (int tick = 0; tick < 40; ++tick) {
            run.tick(orbitInput);
        }
        const double orbit = run.state(5);
        for (int tick = 0; tick < 46; ++tick) {
            run.tick(forward);
        }
        const auto current = run.transform().position;
        if (std::hypot(current.x - stopped.x, current.z - stopped.z) > .001 ||
            std::abs(std::remainder(run.heading() - startHeading, 2 * std::numbers::pi)) > .001) {
            fail("Q/E changed the movement direction selected by W");
        }
        ActionState turn;
        turn.axes[1] = 1;
        for (int tick = 0; tick < 15; ++tick) {
            run.tick(turn);
        }
        const double yaw = std::remainder(run.heading() - startHeading, 2 * std::numbers::pi);
        if (yaw > -.3 || std::abs(run.state(5) - orbit) > .001) {
            fail("D did not turn the player right independently of the orbit");
        }
        run.tick({.held = 64, .pressed = 64});
        if (run.state(5) != 0) {
            fail("C did not restore the normal follow direction");
        }
    }
}

void verifyUnityFall(kagami::runtime::Registry scene, SimulationLibrary& library) {
    Run turning(scene, library);
    for (int tick = 0; tick < 30; ++tick) {
        turning.tick();
    }
    const double heading = turning.heading();
    ActionState steer;
    steer.axes[1] = 1;
    for (int tick = 0; tick < 15; ++tick) {
        turning.tick(steer);
    }
    const double yaw = std::remainder(turning.heading() - heading, 2 * std::numbers::pi);
    if (yaw < -.54 || yaw > -.51) {
        std::cerr << "Measured yaw: " << yaw << " radians\n";
        fail("The cube did not turn right at 120 degrees per second");
    }

    const auto roller = rollerIn(scene);
    const auto recorded = scene.get<Transform>(roller)->position;
    auto& checkpoint = scene.get<ScriptState>(roller)->values;
    checkpoint[2] = 12.56;
    scene.get<Transform>(roller)->position = {recorded.x, 6, recorded.z};
    Run fallen(scene, library);
    fallen.tick();
    fallen.tick();
    if (fallen.transform().position.y < 12 ||
        std::hypot(fallen.transform().position.x - checkpoint[1],
                   fallen.transform().position.z - checkpoint[3]) > .02) {
        fail("A drop below the third level checkpoint did not trigger an immediate respawn");
    }

    scene.get<ScriptState>(namedEntity(scene, "Unity route"))->values[4] = 1;
    scene.get<ScriptState>(namedEntity(scene, "Unity route"))->values[6] = 1;
    Run descending(scene, library);
    descending.tick();
    if (descending.transform().position.y > 7) {
        fail("A scripted slide descent should not respawn at the upper checkpoint");
    }
}

void verifyUnitySpawn(const kagami::runtime::Registry& scene, SimulationLibrary& library,
                      kagami::Guid sceneGuid) {
    Run run(scene, library);
    for (int tick = 0; tick < 90; ++tick) {
        run.tick();
    }
    const auto initial = run.transform().position;
    for (int tick = 0; tick < 70; ++tick) {
        ActionState input;
        input.axes[0] = 1;
        run.tick(input);
    }
    const auto current = run.transform().position;
    if (std::abs(current.y - initial.y) > 2.0 ||
        std::hypot(current.x - initial.x, current.z - initial.z) < .6) {
        std::cerr << "Unity start pose " << initial.x << ", " << initial.y << ", " << initial.z
                  << "; after input " << current.x << ", " << current.y << ", " << current.z
                  << '\n';
        fail("The player could not roll on the original spawn geometry");
    }
    ActionState orbit;
    orbit.axes[2] = 1;
    for (int tick = 0; tick < 12; ++tick) {
        run.tick(orbit);
    }
    const double rightOrbit = std::remainder(run.state(5), 2 * std::numbers::pi);
    if (rightOrbit < -.37 || rightOrbit > -.33) {
        fail("E did not orbit the follow camera to the right at the expected rate");
    }
    run.tick({.held = 64, .pressed = 64});
    if (std::abs(run.state(5)) > 1e-4) {
        fail("C did not recenter the original follow camera");
    }
    run.tick({.released = 64});
    orbit.axes[2] = -1;
    for (int tick = 0; tick < 12; ++tick) {
        run.tick(orbit);
    }
    const double leftOrbit = std::remainder(run.state(5), 2 * std::numbers::pi);
    if (leftOrbit < .33 || leftOrbit > .37) {
        fail("Q did not orbit the follow camera to the left at the expected rate");
    }
    run.tick({.held = 16, .pressed = 16});
    if (!run.unityOverviewActive()) {
        fail("V did not activate the Unity overview camera");
    }
    run.tick({.released = 16});
    run.tick({.held = 16, .pressed = 16});
    if (run.unityOverviewActive()) {
        fail("V did not return to the Unity follow camera");
    }
    run.tick({.released = 16});
    run.verifyReplay();
    run.tick({.held = 2, .pressed = 2});
    if (!run.requests(sceneGuid)) {
        fail("R did not request a restart of this original level");
    }
    std::cout << "Unity authored spawn, collision, camera controls and replay passed\n";
}

} // namespace

int main(int argc, char** argv) {
    if (argc < 2 || argc > 3) {
        fail("usage: balanceball_lab_test COOKED_ASSETS "
             "[level1|level2|level3|unity-0|unity-1|unity-2|unity-0-full|unity-1-full|unity-2-"
             "full|unity-0-inventory|unity-2-inventory|unity-1-traps|unity-2-traps]");
    }
    auto library = check(SimulationLibrary::open(argv[1]));
    if (argc == 3) {
        const std::string_view choice = argv[2];
        if (choice == "unity-1-traps" || choice == "unity-2-traps") {
            const bool spiral = choice == "unity-2-traps";
            const auto* scene = check(library.prefab(
                *kagami::parseGuid(spiral ? "f662d037-7d1d-59be-8b58-db0565ac90d5"
                                          : "3aec1353-1272-5ada-8c26-134d3dde6e0e")));
            if (spiral) {
                verifyUnityTrapFloors(*scene, library);
            } else {
                verifyUnitySpikes(*scene, library);
            }
            return 0;
        }
        if (choice == "unity-0-inventory" || choice == "unity-2-inventory") {
            const bool spiral = choice == "unity-2-inventory";
            const auto* scene = check(library.prefab(
                *kagami::parseGuid(spiral ? "f662d037-7d1d-59be-8b58-db0565ac90d5"
                                          : "cd42acd0-acca-5b29-af88-a61963145f8e")));
            if (spiral) {
                verifyUnityInventory(*scene, library);
            } else {
                verifyUnityCourtyardInventory(*scene, library);
            }
            return 0;
        }
        if (choice == "unity-0-full" || choice == "unity-1-full" || choice == "unity-2-full") {
            const auto assets = check(kagami::runtime::AssetLibrary::open(argv[1]));
            const auto* source = assets.manifest().findByName(choice.substr(0, 7));
            if (source == nullptr) {
                fail("Missing imported Unity scene");
            }
            const auto* scene = check(library.prefab(source->guid));
            if (choice == "unity-0-full") {
                verifyUnityCourtyard(*scene, library);
            } else if (choice == "unity-1-full") {
                verifyUnityHighRuins(*scene, library);
            } else {
                verifyUnitySpiralRuins(*scene, library);
            }
            return 0;
        }
        if (choice == "unity-0" || choice == "unity-1" || choice == "unity-2") {
            const auto assets = check(kagami::runtime::AssetLibrary::open(argv[1]));
            const auto* source = assets.manifest().findByName(choice);
            if (source == nullptr) {
                fail("Missing imported Unity scene");
            }
            const auto* scene = check(library.prefab(source->guid));
            verifyUnitySpawn(*scene, library, source->guid);
            if (choice == "unity-2") {
                verifyUnityCameraDrive(*scene, library);
                verifyUnityFall(*scene, library);
            }
            return 0;
        }
        if (choice == "level1" || choice == "level2") {
            const bool second = choice == "level2";
            const auto level = kagami::parseGuid(second ? "ae884d96-b5d9-425a-9d72-d6adc5e80002"
                                                        : "ae884d96-b5d9-425a-9d72-d6adc5e80001");
            const auto assets = check(kagami::runtime::AssetLibrary::open(argv[1]));
            const auto* entry = assets.manifest().findByName(choice);
            if (entry == nullptr || entry->guid != *level) {
                fail("The selected menu name did not resolve to the intended scene");
            }
            const auto* scene = check(library.prefab(*level));
            verifyCourse(*scene, library, second ? 2 : 1,
                         second ? std::span<const Stop>(kLevel2) : std::span<const Stop>(kLevel1));
            if (second) {
                verifyLowGantry(*scene, library);
            } else {
                verifyFootball(*scene, library);
            }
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
        verifyCourse(*scene, library, 3, kLevel3);
        verifyNorthernMazeRoute(*scene, library);
        verifyUpperArchive(*scene, library);
        verifyLevel3Gate(*scene, library);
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
