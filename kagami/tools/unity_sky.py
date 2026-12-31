# SPDX-License-Identifier: Apache-2.0
"""Sample the authored Unity sky shaders into static Kagami environment maps."""

import json
import math
from functools import cache
from itertools import product

from stage_assets import guid
from unity_scene import (
    add,
    cross,
    dot,
    length,
    read_records,
    refkey,
    scale,
    unit,
    vector,
)

EMBER_SHADER = "e0c5f2aa6b40774d6b3c13e5e258d0f7"
ANFIELD_SHADER = "bc2566c3c2204de43bc2103e210b6fdd"


def mix(a, b, weight):
    return tuple(x + (y - x) * weight for x, y in zip(a, b))


def smoothstep(low, high, value):
    t = min(1, max(0, (value - low) / (high - low)))
    return t * t * (3 - 2 * t)


EMBER_CLOUDS = (
    (-0.57, 0.182, 0.26, 0.066, 0.03),
    (-0.08, 0.142, 0.22, 0.060, 0.13),
    (0.43, 0.19, 0.25, 0.070, -0.07),
    (-0.45, -0.02, 0.24, 0.045, -0.16),
    (0.27, 0.085, 0.13, 0.036, 0.17),
    (0.61, 0.008, 0.23, 0.053, -0.12),
    (-1.43, 0.17, 0.30, 0.083, 0.14),
    (1.13, 0.28, 0.32, 0.090, 0.21),
    (2.04, 0.12, 0.22, 0.062, -0.16),
    (2.89, 0.33, 0.38, 0.103, -0.12),
    (-2.53, 0.22, 0.28, 0.064, -0.19),
)
EMBER_SUN = unit((-0.38, 0.07, 1))
SUN_AXIS = unit((0.27, 0.93, 0.24))
SUN_SINE, SUN_COSINE = math.sin(-0.38), math.cos(-0.38)
ANFIELD_WEST = unit((-0.77, 0.64))


def sun_local(v):
    # Freeze the authored rotation at _Time.y = 0.
    return add(
        add(scale(v, SUN_COSINE), scale(cross(SUN_AXIS, v), SUN_SINE)),
        scale(SUN_AXIS, dot(SUN_AXIS, v) * (1 - SUN_COSINE)),
    )


def sun_planes():
    phi = (1 + math.sqrt(5)) / 2
    radius = length((0, 1, phi))
    pentagon = (3 * phi + 4) / (3 * radius)
    hexagon = (1 + phi) / math.sqrt(3)
    for axis in range(3):
        for a, b in product((1, -1), repeat=2):
            for v, distance in (
                ((0, a, b * phi), pentagon),
                ((0, a * phi, b / phi), hexagon),
            ):
                yield unit(v[axis:] + v[:axis]), distance
    for signs in product((1, -1), repeat=3):
        yield unit(signs), hexagon


SUN_PLANES = tuple(sun_planes())
SUN_ORIGIN = sun_local(scale(EMBER_SUN, -40))
SUN_KEY = sun_local(unit((-0.64, 0.78, -0.58)))


def ember_sun(direction, sky):
    ray = sun_local(direction)
    enter, exit = 0.0, 100.0
    normal = (0, 0, 0)
    for face, distance in SUN_PLANES:
        alignment = dot(ray, face)
        remaining = distance - dot(SUN_ORIGIN, face)
        if alignment < -1e-5 and remaining / alignment > enter:
            enter, normal = remaining / alignment, face
        elif alignment > 1e-5:
            exit = min(exit, remaining / alignment)
        elif abs(alignment) <= 1e-5 and remaining < 0:
            return sky
        if enter > exit:
            return sky
    brightness = min(1, max(0, 0.22 + 0.78 * dot(normal, SUN_KEY)))
    return mix((0.94, 0.28, 0.022), (1.05, 0.9, 0.29), brightness)


def ember_sky(direction):
    x, y, z = direction
    sun_dot = max(0, dot(direction, EMBER_SUN))
    sky = mix((0.38, 0.12, 0.18), (0.98, 0.39, 0.15), sun_dot**6)
    sky = mix(sky, (0.20, 0.10, 0.19), smoothstep(-0.04, 0.53, y))
    sky = mix(sky, (0.18, 0.082, 0.15), smoothstep(-0.06, 0.72, -y))
    longitude, latitude = math.atan2(x, z), math.asin(y)
    for cx, cy, sx, sy, tilt in EMBER_CLOUDS:
        u = ((longitude - cx + math.pi) % math.tau - math.pi) / sx
        if abs(u) > 1:
            continue
        v = (latitude - cy) / sy - u * tilt
        top = min(2.1 * (u + 1), 0.78 + 0.32 * u, 1.56 * (1 - u))
        bottom = max(-0.89 * (u + 1), -0.51 - 0.19 * u, -(1 - u))
        if bottom <= v <= top:
            ridge = max(bottom, min(top, -0.02 + 0.12 * u))
            if v >= ridge:
                sky = (1, 0.46, 0.23) if u + v * 0.93 >= 0.19 else (0.94, 0.33, 0.19)
            else:
                sky = (0.37, 0.12, 0.19) if -0.41 * v >= u else (0.27, 0.083, 0.16)
    return ember_sun(direction, sky) if sun_dot > 0.9985 else sky


def anfield_sky(direction, palette):
    x, y, z = direction
    zenith, twilight, base, sunset, night = palette
    west = min(1, max(0, dot(unit((x + 0.001, z + 0.001)), ANFIELD_WEST) * 0.5 + 0.5))
    horizon = mix(base, sunset, west**3)
    sky = mix(horizon, twilight, smoothstep(0, 0.32, y))
    sky = mix(sky, zenith, smoothstep(0.11, 0.82, y))
    longitude = math.atan2(z, x) / math.tau + 0.5
    u = (longitude * 3 + 0.18) % 1
    v = y + (u - 0.5) * 0.09

    def cloud(cx, cy, sx, sy):
        dx, dy = abs(u - cx) / sx, abs(v - cy) / sy
        return 1 - smoothstep(0.97, 1, max(dy, 0.72 * dx + 0.78 * dy))

    glow = max(
        cloud(0.24, 0.165, 0.23, 0.027),
        cloud(0.74, 0.26, 0.22, 0.035),
        cloud(0.66, 0.25, 0.19, 0.022),
    )
    middle = max(
        cloud(0.26, 0.18, 0.21, 0.022),
        cloud(0.76, 0.281, 0.20, 0.034),
        cloud(0.72, 0.287, 0.12, 0.046),
    )
    high = max(cloud(0.32, 0.45, 0.16, 0.025), cloud(0.69, 0.402, 0.20, 0.031))
    sky = mix(sky, mix(base, sunset, west * 0.85), glow * 0.46)
    sky = mix(sky, mix(zenith, twilight, 0.78), max(middle * 0.61, high * 0.51))
    roofline = (
        -0.03
        + 0.007 * (longitude * 59 % 1 >= 0.76)
        + 0.008 * (longitude * 97 % 1 >= 0.67)
    )
    ground = mix(scale(zenith, 0.39), night, smoothstep(0, 0.35, -y))
    haze = mix(ground, scale(horizon, 0.38), smoothstep(-0.12, 0.01, y))
    return mix(haze, sky, smoothstep(roofline - 0.006, roofline + 0.001, y))


def write_hdr(path, sample):
    width, height = 1024, 512
    # Kagami samples atan2(z, x). Reflect Z back to Unity before calling the shader.
    azimuth = [math.tau * ((x + 0.5) / width - 0.5) for x in range(width)]
    longitude = [(math.cos(phi), -math.sin(phi)) for phi in azimuth]
    with path.open("wb") as out:
        out.write(
            f"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y {height} +X {width}\n".encode()
        )
        for y in range(height):
            theta = math.pi * (y + 0.5) / height
            horizontal, vertical = math.sin(theta), math.cos(theta)
            row = bytearray()
            for x, z in longitude:
                rgb = sample((horizontal * x, vertical, horizontal * z))
                exponent = math.frexp(max(rgb))[1]
                factor = math.ldexp(256, -exponent)
                row.extend((*[int(c * factor) for c in rgb], exponent + 128))
            out.write(bytes((2, 2, width >> 8, width & 255)))
            for channel in range(4):
                values = row[channel::4]
                for index in range(0, width, 128):
                    chunk = values[index : index + 128]
                    out.write(bytes((len(chunk),)))
                    out.write(chunk)


@cache
def stage_sky(project, skybox, dest):
    material_guid, record_id = skybox
    material = read_records(project.assets[material_guid])[record_id].data
    shader_guid, _ = refkey(material["m_Shader"])
    if shader_guid == EMBER_SHADER:
        name, sample = "ember-dusk", ember_sky
    elif shader_guid == ANFIELD_SHADER:
        name = "anfield-dusk"
        colors = {
            key: vector(value, ("r", "g", "b"))
            for entry in material["m_SavedProperties"]["m_Colors"]
            for key, value in entry.items()
        }
        palette = tuple(
            colors[key]
            for key in ("_Zenith", "_Twilight", "_Horizon", "_Sunset", "_Night")
        )

        def sample(direction):
            return anfield_sky(direction, palette)
    else:
        raise ValueError(f"Unsupported Unity sky shader {shader_guid}")
    asset_id = guid(name + "-environment")
    path = dest / f"{name}.hdr"
    write_hdr(path, sample)
    path.with_suffix(".hdr.meta.json").write_text(
        json.dumps({"guid": asset_id, "role": "environment"}) + "\n"
    )
    return {"mode": "Map", "map": asset_id, "strength": 12_000}
