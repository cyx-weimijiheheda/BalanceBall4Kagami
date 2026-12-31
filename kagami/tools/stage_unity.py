# SPDX-License-Identifier: Apache-2.0
"""Stage the three checked-in Unity maps for Kagami without reauthoring their layout."""

import argparse
import json
import math
import tempfile
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path

from stage_assets import guid
from unity_geometry import Geometry, SourceAssets, primitive, write_glb
from unity_scene import (
    Hierarchy,
    Project,
    add,
    cross,
    dot,
    length,
    read_records,
    reference,
    refkey,
    reflect,
    scale,
    transform_vector,
    unit,
    vector,
)
from unity_sky import stage_sky

ZERO = ("", "0")
SOURCE_LEVELS = ("L001_FloatingCourtyard", "L002_HighRuins", "L003_SpiralRuins")
NAMES = ("浮空庭院", "高处遗迹", "螺旋遗迹")
CONTROL = "ae884d96-b5d9-425a-9d72-d6adc5e80531"
MOTION = "ae884d96-b5d9-425a-9d72-d6adc5e80532"
# Sub-asset IDs assigned by Kagami's cooker to the stable Unity collision model IDs.
COLLIDERS = (
    "d145c662-67cc-86af-bb4d-2cee9e0becf8",
    "3b2b3b46-2493-8931-b5d0-c325856c5a80",
    "96b00322-8894-868e-9994-e1ee83313299",
)


def component_name(record):
    return (
        record.data.get("m_EditorClassIdentifier", "")
        .split("::")[-1]
        .rsplit(".", 1)[-1]
    )


def near_plane_rotation(position, target):
    x, y, z = [a - b for a, b in zip(position, target)]
    yaw = math.atan2(x, z) / 2
    pitch = -math.atan2(y, math.hypot(x, z)) / 2
    return [
        math.cos(yaw) * math.sin(pitch),
        math.sin(yaw) * math.cos(pitch),
        -math.sin(yaw) * math.sin(pitch),
        math.cos(yaw) * math.cos(pitch),
    ]


def rotation(basis):
    # Transform the Unity basis by reflecting both the world and the local Z axis.
    x = unit(reflect(basis[0]))
    z = unit(cross(x, reflect(basis[1])))
    y = cross(z, x)
    a, b, c = x
    d, e, f = y
    g, h, i = z
    trace = a + e + i
    if trace > 0:
        k = 2 * math.sqrt(1 + trace)
        return ((f - h) / k, (g - c) / k, (b - d) / k, k / 4)
    if a > e and a > i:
        k = 2 * math.sqrt(1 + a - e - i)
        return (k / 4, (d + b) / k, (g + c) / k, (f - h) / k)
    if e > i:
        k = 2 * math.sqrt(1 + e - a - i)
        return ((d + b) / k, k / 4, (h + f) / k, (g - c) / k)
    k = 2 * math.sqrt(1 + i - a - e)
    return ((g + c) / k, (h + f) / k, k / 4, (b - d) / k)


def world_center(world, center):
    origin, basis = world
    return add(origin, transform_vector(basis, center)), basis


def lighting_color(color, white=(1, 1, 1)):
    def linear(channel):
        if channel <= 0.04045:
            return channel / 12.92
        return ((channel + 0.055) / 1.055) ** 2.4

    rgb = tuple(
        linear(c) * illuminant
        for c, illuminant in zip(vector(color, ("r", "g", "b")), white)
    )
    return [
        dot(rgb, row)
        for row in (
            (0.627404, 0.329283, 0.043313),
            (0.069097, 0.919540, 0.011362),
            (0.016391, 0.088013, 0.895595),
        )
    ]


def authored_light(source, world):
    white = (1, 1, 1)
    if source.get("m_UseColorTemperature") == "1":
        # All authored suns use 5000 K. Apply the D50 white in linear sRGB.
        if float(source["m_ColorTemperature"]) != 5000:
            raise ValueError("Unsupported authored light color temperature")
        white = (1.176, 0.976, 0.722)
    # Anchor the unitless URP values to 90 klx at the courtyard's authored intensity of 2.
    light = {
        "color": lighting_color(source["m_Color"], white),
        "intensity": float(source["m_Intensity"]) * 45_000,
    }
    kind = source["m_Type"]
    if kind == "1":
        light["kind"] = "Sun"
    elif kind == "0":
        light.update(
            kind="Spot",
            innerCone=math.radians(float(source["m_InnerSpotAngle"]) / 2),
            outerCone=math.radians(float(source["m_SpotAngle"]) / 2),
            radius=float(source["m_ShapeRadius"]),
        )
    elif kind == "2":
        light.update(
            kind="Spot",
            outerCone=math.pi,
            radius=float(source["m_ShapeRadius"]),
        )
    else:
        raise ValueError(f"Unsupported Unity Light type {kind}")
    return {"position": reflect(world[0]), "rotation": rotation(world[1])}, light


def authored_fog(settings):
    mode = settings["m_FogMode"]
    if mode == "1":
        # Match 50% transmittance at the original linear fog's midpoint.
        midpoint = (
            float(settings["m_LinearFogStart"]) + float(settings["m_LinearFogEnd"])
        ) / 2
        density = math.log(2) / midpoint
    elif mode == "2":
        density = float(settings["m_FogDensity"])
    else:
        raise ValueError(f"Unsupported Unity fog mode {mode}")
    return {
        "shape": "Ellipsoid",
        "density": density,
        "albedo": lighting_color(settings["m_FogColor"]),
    }


def transform_for(owner, hierarchy):
    return next(
        key
        for key, r in hierarchy.records.items()
        if r.kind == 4 and reference(r.data, "m_GameObject") == owner
    )


# Stable collision sub-assets from Kagami's deriveGuid(model, "collision").
FORM_COLLIDERS = {
    "football": "8df939ae-2ec8-8e1f-b723-34b36d093dfb",
    "tetrahedron": "b08cc865-81f4-849b-ba5f-cdc940a2bcfa",
    "octahedron": "f50609a4-9529-80ba-bdc1-9fcc16141c70",
    "dodecahedron": "8c8e7ead-50b1-8f20-98ff-84d16e25d9f4",
    "icosahedron": "ab82509e-83aa-8ac4-9558-e36224a2c800",
}

# Original masses from Assets/Scripts/PolyhedronMover.cs::Place.
FORM_MASSES = {
    "cube": 1.0,
    "tetrahedron": 0.65,
    "octahedron": 1.0,
    "dodecahedron": 3.8,
    "icosahedron": 2.1,
    "football": 0.55,
}


def stage_player_forms(project, assets, dest):
    # The complete player variant in SpiralRuins has all six forms, including
    # football. Its inactive colliders are the source of geometry for every map.
    hierarchy = Hierarchy(
        project.scene(project.path / "Assets/Scenes/L003_SpiralRuins.unity")
    )
    forms = {}
    for record in hierarchy.records.values():
        if record.kind != 4:
            continue
        owner = reference(record.data, "m_GameObject")
        name = hierarchy.records[owner].data["m_Name"].lower()
        if name not in FORM_MASSES:
            continue
        components = hierarchy.components[owner]
        if name == "cube":
            if not components.get(65):
                continue
            mesh = primitive("10202")
            x, y, z = vector(components[65][0]["m_Size"])
            material = ZERO
        else:
            if not components.get(64):
                continue
            mesh = assets.mesh(refkey(components[64][0]["m_Mesh"]))
            x, y, z = vector(record.data["m_LocalScale"])
            renderer = components.get(23, [{"m_Materials": [{}]}])[0]
            material = refkey(renderer["m_Materials"][0])
        batch = Geometry.empty()
        basis = ((x, 0, 0), (0, y, 0), (0, 0, z))
        for part in range(len(mesh.parts)):
            batch.append(mesh, ((0, 0, 0), basis), part)
        path = dest / f"unity-form-{name}.glb"
        model = write_glb(path, {material: batch}, assets)
        meta = {"guid": model}
        indices = batch.parts[0]
        volume = second_moment = 0.0
        first_moment = (0.0, 0.0, 0.0)
        # Integrate the inertia of the authored hull, by signed tetrahedra from the origin.
        for ia, ib, ic in zip(indices[::3], indices[1::3], indices[2::3]):
            a, b, c = (batch.positions[i] for i in (ia, ib, ic))
            share = dot(a, cross(b, c)) / 6
            volume += share
            first_moment = add(first_moment, scale(add(add(a, b), c), share / 4))
            second_moment += (
                share
                * (
                    dot(a, a)
                    + dot(b, b)
                    + dot(c, c)
                    + dot(a, b)
                    + dot(a, c)
                    + dot(b, c)
                )
                / 10
            )
        mass = FORM_MASSES[name]
        center = scale(first_moment, 1 / volume)
        inertia = (2 * mass / 3) * (second_moment / volume - dot(center, center))
        body = {"density": mass / abs(volume)}
        if name == "cube":
            body.update(shape="Box", halfExtents=[x / 2, y / 2, z / 2])
        else:
            meta["collision"] = {"mode": "hull"}
            body.update(shape="Collider", collider=FORM_COLLIDERS[name])
        path.with_suffix(".glb.meta.json").write_text(json.dumps(meta) + "\n")
        forms[name] = (model, body, mass, inertia)
    if set(forms) != set(FORM_MASSES):
        raise ValueError("Unity player rig does not contain all six authored colliders")
    return forms


def pick_player_form(form, donor, authored_forms):
    model, body, mass, inertia = authored_forms[form]
    donor["Model"]["asset"] = model
    donor["RigidBody"].pop("radius", None)
    donor["RigidBody"].pop("halfExtents", None)
    donor["RigidBody"].update(body)
    donor["ScriptState"] = {"values": [mass, inertia, 0, 0, 0, 0, 0, 0]}
    return donor


def stage_level(number, name, project, assets, dest, authored_forms):
    scene_path = project.path / "Assets" / "Scenes" / f"{name}.unity"
    records = project.scene(scene_path)
    scene = Hierarchy(records)
    source = next(
        r.data for r in records.values() if component_name(r) == "WhiteboxLevel"
    )
    start_id = reference(source, "start")
    foot, axes = scene.world(start_id)
    start = add(reflect(foot), (0, 0.56, 0))
    heading = math.atan2(-axes[2][0], axes[2][2])
    raw = read_records(scene_path)
    render_settings = next(record.data for record in raw.values() if record.kind == 104)
    player = reference(source, "player")
    if player in records:
        player_root = transform_for(
            reference(records[player].data, "m_GameObject"), scene
        )
    else:
        instance = reference(raw[player].data, "m_PrefabInstance")
        player_root = next(
            key
            for key, r in raw.items()
            if r.kind == 4
            and r.stripped
            and reference(r.data, "m_PrefabInstance") == instance
        )
    visual = defaultdict(Geometry.empty)
    collision = defaultdict(Geometry.empty)
    sensors = []
    turf = refkey(source.get("launchTurf", {}))
    transform_ids = {
        reference(r.data, "m_GameObject"): key
        for key, r in records.items()
        if r.kind == 4
    }

    movers = {}
    motion = {}
    mover_indices = {}
    actor_meshes = defaultdict(lambda: defaultdict(Geometry.empty))
    actor_shapes = defaultdict(list)
    panels_by_owner = {}
    locked_owners = {
        reference(r.data, "m_GameObject")
        for r in records.values()
        if component_name(r) == "LockedDoor"
    }
    for r in records.values():
        kind = component_name(r)
        owner = reference(r.data, "m_GameObject")
        if kind == "PermanentDoor":
            panel = reference(r.data, "doorPanel")
            parent = reference(records[panel].data, "m_Father")
            basis = scene.world(parent)[1]
            delta = reflect(transform_vector(basis, vector(r.data["openOffset"])))
            movers[panel] = ("door", owner in locked_owners, delta)
            panels_by_owner[owner] = panel
        elif kind == "KeyPickup":
            movers[transform_ids[owner]] = ("key", False, (0, 0, 0))
        elif kind == "SpikeTrap":
            spike = reference(r.data, "spikes")
            root = transform_ids[spike]
            records[spike].data["m_IsActive"] = "1"
            movers[root] = ("spikes", False, (0, 0, 0))
            motion[root] = r.data
        elif kind in ("PendulumTrap", "TrapFloor"):
            root = transform_ids[owner]
            movers[root] = (
                "pendulum" if kind == "PendulumTrap" else "floor",
                False,
                (0, 0, 0),
            )
            motion[root] = r.data
    spiral_id = reference(source, "spiralRuins")
    spiral = records[spiral_id].data if spiral_id != "0" else None
    if spiral:
        for relic in spiral["relics"]:
            zone = records[relic["fileID"]].data
            root = transform_ids[reference(zone, "m_GameObject")]
            movers[root] = ("relic", False, (0, 0, 0))
    for index, root in enumerate(movers):
        mover_indices[root] = index + 1

    def door_index(ref):
        if ref == "0":
            return 0
        return mover_indices[
            panels_by_owner[reference(records[ref].data, "m_GameObject")]
        ]

    def add_sensor(label, world, size, values):
        origin, basis = world
        sensors.append(
            (
                label,
                reflect(origin),
                rotation(basis),
                [v * length(axis) / 2 for v, axis in zip(size, basis)],
                values,
            )
        )

    def zone_sensor(zone_id, kind, flag=0):
        if zone_id == "0":
            return
        zone = records[zone_id].data
        region = records[reference(zone, "region")].data
        key = transform_ids[reference(region, "m_GameObject")]
        world = world_center(scene.world(key), vector(region["m_Center"]))
        respawn = reference(zone, "respawnPoint")
        foot, axes = scene.world(respawn if respawn != "0" else key)
        heading = math.atan2(-axes[2][0], axes[2][2])
        add_sensor(
            records[reference(records[key].data, "m_GameObject")].data["m_Name"],
            world,
            vector(region["m_Size"]),
            [kind, flag, *add(reflect(foot), (0, 0.56, 0)), heading, 0, 0],
        )

    checkpoint_ids = {
        reference(source, "checkpoint"),
        *(item["fileID"] for item in source.get("earlierCheckpoints", [])),
    }
    checkpoint_feedback = {}
    for number_in_level, zone_id in enumerate(
        sorted(checkpoint_ids - {"0"}, key=int), 1
    ):
        zone_sensor(zone_id, 1, number_in_level)
        feedback = reference(records[zone_id].data, "feedback")
        if feedback != "0":
            root = transform_ids[feedback]
            checkpoint_feedback[root] = number_in_level
            # The authored feedback starts hidden and is enabled by GameplayZone.
            records[feedback].data["m_IsActive"] = "1"
            movers[root] = ("checkpoint", False, (0, 0, 0))
    hatch = "0"
    plate_door = door_index(reference(source, "door"))
    if spiral:
        hatch = reference(spiral, "liftHatch")
        lift_panel = door_index(reference(spiral, "liftDoor"))
        for converter in spiral["converters"]:
            zone_sensor(reference(converter, "zone"), 2, int(converter["form"]))
        zone_sensor(reference(spiral, "liftLanding"), 10, lift_panel)
        zone_sensor(reference(spiral, "climbTop"), 11)
        zone_sensor(reference(spiral, "slideMouth"), 12)
    else:
        for field in ("converter", "upperConverter"):
            zone_sensor(reference(source, field), 2, -1 if number == 0 else -2)
        zone_sensor(reference(source, "plate"), 5, plate_door)
        zone_sensor(
            reference(source, "climbSeal"),
            6,
            door_index(reference(source, "climbDoor")),
        )
        zone_sensor(reference(source, "spanSeal"), 7)
        zone_sensor(reference(source, "passageEntry"), 8)
        zone_sensor(reference(source, "passageExit"), 9)
    zone_sensor(reference(source, "goal"), 13)
    hatch_owner = (
        reference(records[hatch].data, "m_GameObject") if hatch != "0" else "0"
    )
    hatch_display = next(
        (
            transform_ids[reference(r.data, "m_GameObject")]
            for r in records.values()
            if component_name(r) == "AnfieldHatchDisplay"
        ),
        None,
    )
    if hatch_display is not None:
        movers[hatch_display] = ("hatch display", False, (0, 0, 0))
    hatch_box = None

    counts = Counter()
    game_objects = []
    for key, record in records.items():
        if record.kind != 4 or not scene.active(key):
            continue
        parent = key
        mover = None
        while parent != "0" and parent != player_root:
            if parent in movers and mover is None:
                mover = parent
            parent = reference(records[parent].data, "m_Father")
        if parent == player_root:
            continue
        go = reference(record.data, "m_GameObject")
        obj = records[go].data
        label = obj["m_Name"]
        world = scene.world(key)
        components = scene.components[go]
        renderer = components.get(23, [{}])[0]
        model_ref = refkey(components.get(33, [{}])[0].get("m_Mesh", {}))
        if renderer and renderer.get("m_Enabled") != "0" and model_ref != ZERO:
            model = assets.mesh(model_ref)
            slots = [refkey(m) for m in renderer.get("m_Materials", [])] or [ZERO]
            target = visual if mover is None else actor_meshes[mover]
            model_world = (
                world
                if mover is None
                else (add(world[0], scale(scene.world(mover)[0], -1)), world[1])
            )
            for part, indices in enumerate(model.parts):
                if indices:
                    target[slots[min(part, len(slots) - 1)]].append(
                        model, model_world, part
                    )
            counts["renderers"] += 1

        if mover in checkpoint_feedback or (
            mover is not None and mover == hatch_display
        ):
            continue

        lethal = any(
            raw.get("m_EditorClassIdentifier", "").rsplit(".", 1)[-1] == "LethalTrap"
            for raw in components.get(114, [])
        )
        for body in components.get(65, []):
            if body.get("m_Enabled") == "0":
                continue
            sensor = body.get("m_IsTrigger") == "1"
            origin, basis = world_center(world, vector(body["m_Center"]))
            size = vector(body["m_Size"])
            if go == hatch_owner and body is records[hatch].data:
                hatch_box = (origin, basis, size)
                continue
            if mover is not None:
                actor_shapes[mover].append((origin, basis, size, sensor))
                continue
            if sensor:
                if lethal:
                    add_sensor(label, (origin, basis), size, [18, 0, 0, 0, 0, 0, 0, 0])
                continue
            geometry = tuple(scale(axis, width) for axis, width in zip(basis, size))
            if turf != ZERO and refkey(body["m_Material"]) == turf:
                top = add(origin, transform_vector(basis, (0, size[1] / 2 + 0.31, 0)))
                add_sensor(
                    "Unity launch turf",
                    (top, basis),
                    (size[0], 0.62, size[2]),
                    [3, 0, 0, 0, 0, 0, 0, 0],
                )
            collision[refkey(body["m_Material"])].append(
                primitive("10202"), (origin, geometry)
            )
            counts["box colliders"] += 1
        for body in components.get(64, []):
            if body.get("m_Enabled") == "0" or body.get("m_IsTrigger") == "1":
                continue
            collider_key = refkey(body["m_Mesh"])
            if collider_key == ZERO:
                continue
            if spiral and label == "Steel cable":
                parent_id = reference(record.data, "m_Father")
                parent_name = records[
                    reference(records[parent_id].data, "m_GameObject")
                ].data["m_Name"]
                if parent_name in {
                    "02 Tower maze upper level",
                    "03 Eight launch pads and wire",
                    "Rising spiral wire",
                    "Upper outer ring continuation",
                }:
                    origin, basis = world
                    sensors.append(
                        (
                            "Unity cable " + str(len(sensors)),
                            reflect(origin),
                            rotation(basis),
                            [0.75, length(basis[1]) + 0.20, 0.75],
                            [19, 0, *reflect(origin), *unit(reflect(basis[1]))],
                        )
                    )
            model = assets.mesh(collider_key)
            for part, indices in enumerate(model.parts):
                if indices:
                    collision[refkey(body["m_Material"])].append(model, world, part)
            counts["mesh colliders"] += 1
        names = [
            r.get("m_EditorClassIdentifier", "").rsplit(".", 1)[-1]
            for r in components.get(114, [])
        ]
        if names or any(
            body.get("m_IsTrigger") == "1" for body in components.get(65, [])
        ):
            game_objects.append(
                {
                    "id": key,
                    "name": label,
                    "position": reflect(world[0]),
                    "scripts": [n for n in names if n],
                }
            )

    slug = f"unity-{number}"
    visual_id = write_glb(dest / f"{slug}-visual.glb", visual, assets)
    write_glb(dest / f"{slug}-collision.glb", collision, assets, collision=True)
    # Compute a framing camera from the actual imported vertices, not a replacement map.
    mins = [
        min(min(v[i] for v in mesh.positions) for mesh in visual.values())
        for i in range(3)
    ]
    maxs = [
        max(max(v[i] for v in mesh.positions) for mesh in visual.values())
        for i in range(3)
    ]
    center = [(a + b) / 2 for a, b in zip(mins, maxs)]
    span = max(maxs[0] - mins[0], maxs[2] - mins[2])
    eye = [center[0] + 0.72 * span, center[1] + 0.79 * span, center[2] + 0.59 * span]
    camera_pose = {"position": eye, "rotation": near_plane_rotation(eye, center)}
    scene_id = guid(slug + "-scene")
    models = project.path / "kagami/assets/campaign/level1.scene.json"
    reference_scene = json.loads(models.read_text())
    references = {
        e["components"]["Name"]["value"]: e["components"]
        for e in reference_scene["entities"]
        if "Name" in e["components"]
    }
    bodies = []

    def entity(label, **components):
        index = len(bodies) + 1
        bodies.append(
            {"id": index, "components": {"Name": {"value": label}, **components}}
        )
        return index

    entity("Unity render meshes", Transform={}, Model={"asset": visual_id})
    entity(
        "Unity collider meshes",
        Transform={},
        RigidBody={
            "motion": "Static",
            "shape": "Collider",
            "collider": COLLIDERS[number],
            "friction": 1.05,
        },
    )
    cube = deepcopy(references["cube-form"])
    cube = pick_player_form("cube", cube, authored_forms)
    body = dict(
        cube["RigidBody"],
        motion="Dynamic",
        groups=1,
        collidesWith=32767,
        reportContacts=1,
        sweep="Linear",
        angularDamping=0.3,
        linearDamping=0.08,
    )
    player = entity(
        "roller",
        Transform={
            "position": start,
            "rotation": [0, math.sin(heading / 2), 0, math.cos(heading / 2)],
        },
        Model=cube["Model"],
        RigidBody=body,
        Script={"name": CONTROL},
        ScriptState={"values": [heading, *start, heading, 0, 0, 48]},
    )
    for form in (
        "cube",
        "tetrahedron",
        "octahedron",
        "dodecahedron",
        "icosahedron",
        "football",
    ):
        donor = deepcopy(references[form + "-form"])
        donor.pop("Name")
        entity(form + "-form", **pick_player_form(form, donor, authored_forms))
    ui_state = {"name": "ae884d96-b5d9-425a-9d72-d6adc5e80520"}
    entity(
        "Unity progress",
        Script=ui_state,
        ScriptState={"values": [number, 0, 0, 0, 0, 0, 0, 0]},
    )
    entity(
        "Unity view",
        Script=ui_state,
        ScriptState={"values": [0, 48, 0, 0, 0, 0, heading, 0]},
    )
    entity("Unity attempts", ScriptState={"values": [0, 0, 0, 0, 0, 0, 0, 0]})
    entity(
        "Unity relics",
        Script=ui_state,
        ScriptState={
            "values": [0, len(spiral["relics"]) if spiral else 0, 0, 0, 0, 0, 0, 0]
        },
    )
    entity("Unity route", ScriptState={"values": [0, 0, 0, 0, 0, 0, 0, 0]})
    for mover, (kind, locked, delta) in movers.items():
        if kind in ("checkpoint", "hatch display"):
            continue
        index = mover_indices[mover]
        anchor = reflect(scene.world(mover)[0])
        model = {}
        if actor_meshes.get(mover):
            model = {
                "Model": {
                    "asset": write_glb(
                        dest / f"{slug}-actor-{index}.glb", actor_meshes[mover], assets
                    )
                }
            }
        actor_name = f"Unity {kind} {index}"
        parts = actor_shapes[mover]
        pose = {"position": anchor}
        moving = kind in ("pendulum", "floor", "spikes")
        if moving:
            controller = motion[mover]
            if kind == "pendulum":
                axis = scale(unit(reflect(scene.world(mover)[1][2])), -1)
                period = float(controller["period"])
                angle = math.radians(float(controller["swingAngle"]))
                values = [1, index, len(parts), period, angle, *axis]
            elif kind == "spikes":
                values = [
                    3,
                    index,
                    len(parts),
                    float(controller.get("retractedSeconds", 4)),
                    float(controller.get("extendedSeconds", 1)),
                    0,
                    0,
                    0,
                ]
                pose = {"position": (anchor[0], -200, anchor[2])}
            else:
                values = [
                    2,
                    index,
                    len(parts),
                    float(controller.get("secondsBeforeDrop", 0.2))
                    * (1.2 if spiral else 1),
                    float(controller.get("reappearAfter", 2)),
                    int(controller.get("recurring", 0)),
                    int(controller.get("restoreOnDeath", 0)),
                    0,
                ]
            entity(
                actor_name,
                Transform=pose,
                **model,
                Script={"name": MOTION},
                ScriptState={"values": values},
            )
            entity(
                actor_name + " home",
                Transform={"position": anchor},
                ScriptState={"values": [*anchor, 0, 0, 0, 0, 0]},
            )
        else:
            entity(
                actor_name,
                Transform=pose,
                **model,
                ScriptState={
                    "values": [0, *add(anchor, delta), int(locked), len(parts), 0, 0]
                },
            )
        for box, (origin, basis, size, sensor) in enumerate(parts, 1):
            role = "Sensor" if kind in ("key", "relic") or sensor else "Solid"
            body_position = reflect(origin)
            orientation = rotation(basis)
            kind_id = {
                "key": 4,
                "door": 14,
                "relic": 15,
                "pendulum": 16,
                "floor": 17,
                "spikes": 18,
            }[kind]
            shape_pose = {"position": body_position, "rotation": orientation}
            initial_pose = (
                {
                    "position": (body_position[0], -200, body_position[2]),
                    "rotation": orientation,
                }
                if kind == "spikes"
                else shape_pose
            )
            entity(
                f"{actor_name} body {box}",
                Transform=initial_pose,
                RigidBody={
                    "motion": "Kinematic" if moving else "Static",
                    "shape": "Box",
                    "role": role,
                    "halfExtents": [
                        v * length(axis) / 2 for v, axis in zip(size, basis)
                    ],
                    "groups": 2 if role == "Sensor" else 1,
                    "collidesWith": 1,
                },
                ScriptState={"values": [kind_id, index, 0, 0, 0, 0, 0, 0]},
            )
            if moving:
                entity(f"{actor_name} body home {box}", Transform=shape_pose)
    if spiral:
        chute = [reflect(vector(p)) for p in spiral["chutePath"]]
        drop = reflect(vector(spiral["chuteDropTarget"]))
        entity("Unity chute", ScriptState={"values": [len(chute), *drop, 0, 0, 0, 0]})
        for index, point in enumerate(chute, 1):
            entity(f"Unity chute point {index}", Transform={"position": point})
    if hatch_box:
        origin, basis, size = hatch_box
        p = reflect(origin)
        entity(
            "Unity lift hatch",
            Transform={"position": (p[0], -200, p[2]), "rotation": rotation(basis)},
            RigidBody={
                "motion": "Static",
                "shape": "Box",
                "halfExtents": [v * length(axis) / 2 for v, axis in zip(size, basis)],
            },
            ScriptState={"values": [*p, 0, 0, 0, 0, 0]},
        )
    for label, position, orientation, radius, values in sensors:
        entity(
            label,
            Transform={"position": position, "rotation": orientation},
            RigidBody={
                "motion": "Static",
                "shape": "Box",
                "role": "Sensor",
                "halfExtents": radius,
                "groups": 2,
                "collidesWith": 1,
            },
            ScriptState={"values": values},
        )
    camera = deepcopy(references["camera"])
    camera["Transform"]["position"] = start
    camera["CameraRig"].update(target=player, yaw=heading)
    camera.pop("Name")
    entity("Unity follow camera", **camera)
    entity(
        "Unity overview",
        Transform=camera_pose,
        VirtualCamera={"priority": 2, "active": 0, "verticalFov": 0.91, "ev100": 13.4},
    )
    for root, checkpoint_id in checkpoint_feedback.items():
        if not actor_meshes.get(root):
            continue
        anchor = reflect(scene.world(root)[0])
        feedback_id = write_glb(
            dest / f"{slug}-checkpoint-{checkpoint_id}.glb", actor_meshes[root], assets
        )
        entity(
            f"Unity checkpoint feedback {checkpoint_id}",
            Transform={"position": (anchor[0], -200, anchor[2])},
            Model={"asset": feedback_id},
            ScriptState={"values": [*anchor, 0, 0, 0, 0, 0]},
        )
        counts["checkpoint feedback meshes"] += 1
    if hatch_display is not None:
        anchor = reflect(scene.world(hatch_display)[0])
        display_id = write_glb(
            dest / f"{slug}-hatch-display.glb", actor_meshes[hatch_display], assets
        )
        entity(
            "Unity lift hatch display",
            Transform={"position": (anchor[0], -200, anchor[2])},
            Model={"asset": display_id},
            ScriptState={"values": [*anchor, 0, 0, 0, 0, 0]},
        )
    for record in records.values():
        if record.kind != 108 or record.data.get("m_Enabled") == "0":
            continue
        owner = reference(record.data, "m_GameObject")
        root = transform_ids[owner]
        if not scene.active(root):
            continue
        pose, light = authored_light(record.data, scene.world(root))
        entity(records[owner].data["m_Name"], Transform=pose, Light=light)
        counts["lights"] += 1
    if render_settings["m_Fog"] == "1":
        # Enclose the authored map in a finite medium; the sky and sun remain outside it.
        fog_extent = [(hi - lo) * math.sqrt(3) / 2 + 6 for lo, hi in zip(mins, maxs)]
        entity(
            "Unity scene fog",
            Transform={"position": center, "scale": fog_extent},
            FogVolume=authored_fog(render_settings),
        )
    scene_json = {
        "schema_version": 32,
        "resources": {
            "Camera": dict(camera_pose, ev100=13.4),
            "Environment": stage_sky(
                project, refkey(render_settings["m_SkyboxMaterial"]), dest
            ),
        },
        "entities": bodies,
    }
    (dest / f"{slug}.scene.json").write_text(
        json.dumps(scene_json, ensure_ascii=False) + "\n"
    )
    (dest / f"{slug}.scene.json.meta.json").write_text(
        json.dumps({"guid": scene_id}) + "\n"
    )
    game = json.loads(
        (project.path / "kagami/assets/campaign/campaign.game.json").read_text()
    )
    for key in ("menu", "fonts", "hud"):
        game.pop(key)
    game.update(
        id=f"dev.balanceball.{slug}",
        title=f"BalanceBall · {NAMES[number]}",
        program=slug,
        roots=[
            *(f"unity-{i}" for i in range(len(NAMES))),
            "unity-hud",
            "saltworks-fonts",
        ],
        start=slug,
        hud="unity-hud",
        fonts="saltworks-fonts",
    )
    (dest.parent.parent / f"{slug}.game.json").write_text(
        json.dumps(game, ensure_ascii=False) + "\n"
    )
    print(f"{name}: {dict(counts)}, bounds {mins} .. {maxs}", flush=True)
    return {
        "source": str(scene_path.relative_to(project.path)),
        "source root": scene_id,
        "counts": dict(counts),
        "bounds": [mins, maxs],
        "origin": start,
        "trigger and script objects": game_objects,
    }


def stage_campaign(project, dest):
    """Reuse the existing Player menu with the three authored scene names."""
    menu = json.loads(
        (project.path / "kagami/assets/campaign/campaign-menu.ui.json").read_text()
    )
    labels = {
        "title.heading": "BalanceBall · 原版关卡",
        "title.new": f"01  {NAMES[0]}",
        "select-2": f"02  {NAMES[1]}",
        "select-3": f"03  {NAMES[2]}",
        "pause.help": "W/S 翻滚 · A/D 转向 · F 换形 · Q/E 镜头 · V 全景",
    }

    def rename(node):
        if node.get("id") in labels:
            node["text"] = labels[node["id"]]
        for child in node.get("children", []):
            rename(child)

    rename(menu["root"])
    for event in menu["dispatch"]:
        for i in range(len(NAMES)):
            if event["app"] == f"new.level{i + 1}":
                event["app"] = f"new.unity-{i}"
    (dest / "unity-menu.ui.json").write_text(
        json.dumps(menu, ensure_ascii=False) + "\n"
    )
    (dest / "unity-menu.ui.json.meta.json").write_text(
        json.dumps({"guid": guid("unity-menu")}) + "\n"
    )
    game_path = dest.parent.parent / "unity-0.game.json"
    game = json.loads(game_path.read_text())
    game.update(
        id="dev.balanceball.unity-campaign",
        title="BalanceBall · 原版关卡",
        program="balanceball-unity",
        roots=[*game["roots"], "unity-menu"],
        menu="unity-menu",
    )
    game_path.with_name("unity-campaign.game.json").write_text(
        json.dumps(game, ensure_ascii=False) + "\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("source_stage", type=Path)
    args = parser.parse_args()
    dest = args.source_stage / "unity"
    dest.mkdir(exist_ok=True, parents=True)
    project = Project(args.project)
    with tempfile.TemporaryDirectory(prefix="kagami-unity-fbx-") as temporary:
        assets = SourceAssets(project, Path(temporary))
        authored_forms = stage_player_forms(project, assets, dest)
        inventory = [
            stage_level(i, name, project, assets, dest, authored_forms)
            for i, name in enumerate(SOURCE_LEVELS)
        ]
    stage_campaign(project, dest)
    (args.source_stage.parent / "unity-import-report.json").write_text(
        json.dumps(inventory, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
