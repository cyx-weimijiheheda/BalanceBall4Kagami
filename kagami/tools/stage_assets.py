#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Build the textured render meshes from the authored scenes; physics stays in the scene."""
import argparse
from collections import defaultdict
import itertools
import json
import math
from pathlib import Path
import shutil
import struct
import uuid
import zlib

AXES = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
TILE_METERS = 2.2
SURFACE_TILE_METERS = {"brine": 11.0, "iron": 2.6}
SPHERE = "6f8ff703-ea5e-496f-9471-67200f3dd5ab"
CUBE = "9048cc54-320a-4cd7-ab46-fd3c5ee2dc9b"
FOOTBALL = "ae884d96-b5d9-425a-9d72-d6adc5e80510"
POLYHEDRA = {
    "tetrahedron": ("ae884d96-b5d9-425a-9d72-d6adc5e80511", "amber", .47),
    "octahedron": ("ae884d96-b5d9-425a-9d72-d6adc5e80512", "aqua", .52),
    "dodecahedron": ("ae884d96-b5d9-425a-9d72-d6adc5e80513", "salt", .59),
    "icosahedron": ("ae884d96-b5d9-425a-9d72-d6adc5e80514", "enamel", .55),
}


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def mul(a, scale):
    return tuple(x * scale for x in a)


def cross(a, b):
    ax, ay, az = a
    bx, by, bz = b
    return ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx


def rotate(v, rotation):
    x, y, z, w = rotation
    axis = x, y, z
    twice_cross = mul(cross(axis, v), 2)
    return add(add(v, mul(twice_cross, w)), cross(axis, twice_cross))


def common_area(a, b):
    width = min(a[2], b[2]) - max(a[0], b[0])
    depth = min(a[3], b[3]) - max(a[1], b[1])
    return width * depth if width > 1e-7 and depth > 1e-7 else 0


def subtract(rect, covered):
    """Return the non-overlapping parts of a rectangle after removing a covered patch."""
    a, b, c, d = rect
    x, y, u, v = covered
    left, bottom, right, top = max(a, x), max(b, y), min(c, u), min(d, v)
    if right - left <= 1e-7 or top - bottom <= 1e-7:
        return [rect]
    strips = [(a, b, left, d), (right, b, c, d),
              (left, b, right, bottom), (left, top, right, d)]
    return [(l, b, r, t) for l, b, r, t in strips if r - l > 1e-7 and t - b > 1e-7]


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def unit(v):
    return mul(v, 1 / math.sqrt(dot(v, v)))


def solid_points(name, radius):
    phi = (1 + math.sqrt(5)) / 2
    signs = tuple(itertools.product((-1, 1), repeat=3))
    if name == "tetrahedron":
        vertices = [v for v in signs if math.prod(v) == 1]
    elif name == "octahedron":
        vertices = [mul(axis, sign) for axis in AXES for sign in (-1, 1)]
    else:
        a, b = (1 / phi, phi) if name == "dodecahedron" else (1, phi)
        vertices = [v for x, y in itertools.product((-1, 1), repeat=2)
                    for v in ((0, x * a, y * b), (x * a, y * b, 0), (y * b, 0, x * a))]
        if name == "dodecahedron":
            vertices += signs
    return [mul(unit(v), radius) for v in vertices]


class Mesh:
    def __init__(self):
        self.positions = []
        self.normals = []
        self.uvs = []
        self.indices = []
        self.trimmed = 0

    def quad(self, corners, normal, uvs):
        first = len(self.positions)
        self.positions.extend(corners)
        self.normals.extend([normal] * 4)
        self.uvs.extend(uvs)
        self.indices.extend(first + i for i in (0, 1, 2, 0, 2, 3))

    def box(self, center, size, rotation=None, coverage=None, texture_size=None,
            tile_meters=TILE_METERS):
        for axis, sign in itertools.product(range(3), (-1, 1)):
            u, v = (axis + 1) % 3, (axis + 2) % 3
            plane = center[axis] + sign * size[axis] / 2
            rect = (center[u] - size[u] / 2, center[v] - size[v] / 2,
                    center[u] + size[u] / 2, center[v] + size[v] / 2)
            visible = [rect]
            if coverage is not None and rotation is None:
                key = axis, sign, round(plane, 6)
                for occupied in coverage[key]:
                    visible = [part for item in visible for part in subtract(item, occupied)]
                self.trimmed += visible != [rect]
                coverage[key].extend(visible)
            for a, b, c, d in visible:
                uv = [(a, b), (c, b), (c, d), (a, d)]
                if sign < 0:
                    uv.reverse()
                corners = []
                for x, y in uv:
                    p = list(center)
                    p[axis], p[u], p[v] = plane, x, y
                    if rotation is not None:
                        p = add(center, rotate(tuple(k - j for k, j in zip(p, center)), rotation))
                    corners.append(p)
                normal = mul(AXES[axis], sign)
                if rotation is not None:
                    normal = rotate(normal, rotation)
                tile_u, tile_v = ((texture_size[u], texture_size[v])
                                  if texture_size else (1, 1))
                self.quad(corners, normal, [(x * tile_u / tile_meters, y * tile_v / tile_meters)
                                            for x, y in uv])

    def convex_solid(self, points):
        faces = {}
        for a, b, c in itertools.combinations(points, 3):
            normal = cross(add(b, mul(a, -1)), add(c, mul(a, -1)))
            if dot(normal, normal) < 1e-10:
                continue
            normal = unit(normal)
            if dot(normal, a) < 0:
                normal = mul(normal, -1)
            d = dot(normal, a)
            if any(dot(normal, p) > d + 1e-7 for p in points):
                continue
            face = tuple(i for i, p in enumerate(points) if abs(dot(normal, p) - d) < 1e-7)
            faces.setdefault(face, normal)

        for face, normal in sorted(faces.items()):
            vertices = [points[i] for i in face]
            center = tuple(sum(p[i] for p in vertices) / len(vertices) for i in range(3))
            u = unit(add(vertices[0], mul(center, -1)))
            v = cross(normal, u)
            vertices.sort(key=lambda p: math.atan2(dot(p, v), dot(p, u)))
            first = len(self.positions)
            self.positions.extend(vertices)
            self.normals.extend([normal] * len(vertices))
            self.uvs.extend((dot(p, u) / TILE_METERS, dot(p, v) / TILE_METERS) for p in vertices)
            for i in range(1, len(vertices) - 1):
                self.indices.extend((first, first + i, first + i + 1))

    def sphere(self, radius=.5):
        rings, segments = 12, 24
        for ring in range(rings + 1):
            tilt = math.pi * ring / rings
            for segment in range(segments + 1):
                phase = math.tau * segment / segments
                n = math.sin(tilt) * math.cos(phase), math.cos(tilt), math.sin(tilt) * math.sin(phase)
                self.positions.append(mul(n, radius))
                self.normals.append(n)
                self.uvs.append((segment / segments, ring / rings))
        for ring in range(rings):
            for segment in range(segments):
                a = ring * (segments + 1) + segment
                b = a + segments + 1
                if ring > 0:
                    self.indices.extend((a, a + 1, b + 1))
                if ring + 1 < rings:
                    self.indices.extend((a, b + 1, b))


def guid(name):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "dev.balanceball/render-mesh/" + name))


def football_panels():
    """Ink panels at the twelve icosahedral directions on an ivory ball."""
    width, height = 256, 128
    phi = (1 + math.sqrt(5)) / 2
    scale = math.hypot(1, phi)
    centers = [tuple(value / scale for value in direction) for a, b in itertools.product((-1, 1), repeat=2)
               for direction in ((0, a, b * phi), (a, b * phi, 0), (b * phi, 0, a))]
    rows = bytearray()
    for y in range(height):
        tilt = math.pi * (y + .5) / height
        rows.append(0)
        for x in range(width):
            phase = math.tau * (x + .5) / width
            normal = math.sin(tilt) * math.cos(phase), math.cos(tilt), math.sin(tilt) * math.sin(phase)
            panel = max(sum(a * b for a, b in zip(normal, center)) for center in centers)
            rows.extend((27, 33, 43) if panel > .944 else (235, 229, 205))
    def chunk(name, data):
        return (struct.pack(">I", len(data)) + name + data
                + struct.pack(">I", zlib.crc32(name + data)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def write_glb(path, mesh, textures, material, color_override=None, convex=False):
    binary = bytearray()
    views = []
    accessors = []

    def buffer(data, target=None):
        binary.extend(b"\0" * (-len(binary) % 4))
        view = {"buffer": 0, "byteOffset": len(binary), "byteLength": len(data)}
        if target:
            view["target"] = target
        views.append(view)
        binary.extend(data)
        return len(views) - 1

    def accessor(values, count, kind, component, fmt, target, bounds=False):
        data = struct.pack("<" + fmt * len(values), *values)
        item = {"bufferView": buffer(data, target), "componentType": component,
                "count": count, "type": kind}
        if bounds:
            item["min"] = [min(values[i::3]) for i in range(3)]
            item["max"] = [max(values[i::3]) for i in range(3)]
        accessors.append(item)
        return len(accessors) - 1

    def vectors(values, kind, bounds=False):
        return accessor(list(itertools.chain.from_iterable(values)), len(values), kind,
                        5126, "f", 34962, bounds)

    attributes = {"POSITION": vectors(mesh.positions, "VEC3", True),
                  "NORMAL": vectors(mesh.normals, "VEC3"),
                  "TEXCOORD_0": vectors(mesh.uvs, "VEC2")}
    indices = accessor(mesh.indices, len(mesh.indices), "SCALAR", 5125, "I", 34963)
    images = [{"bufferView": buffer(color_override if channel == "color" and color_override else
                          (textures / f"{material}-{channel}.png").read_bytes()),
               "mimeType": "image/png"} for channel in ("color", "normal", "surface")]
    pbr = {"baseColorTexture": {"index": 0}, "metallicRoughnessTexture": {"index": 2}}
    shader = {"pbrMetallicRoughness": pbr, "normalTexture": {"index": 1, "scale": .78}}
    if material in ("amber", "aqua"):
        shader["emissiveTexture"] = {"index": 0}
        shader["emissiveFactor"] = [.62, .62, .62]
    doc = {"asset": {"version": "2.0"}, "scene": 0, "scenes": [{"nodes": [0]}],
           "nodes": [{"mesh": 0}], "meshes": [{"primitives": [
               {"attributes": attributes, "indices": indices, "material": 0}]}],
           "materials": [shader], "images": images,
           "textures": [{"source": i, "sampler": 0} for i in range(3)],
           "samplers": [{"wrapS": 10497, "wrapT": 10497}],
           "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": len(binary)}]}
    chunk_json = json.dumps(doc, separators=(",", ":")).encode()
    chunk_json += b" " * (-len(chunk_json) % 4)
    binary.extend(b"\0" * (-len(binary) % 4))
    path.write_bytes(struct.pack("<4sII", b"glTF", 2, 28 + len(chunk_json) + len(binary))
                     + struct.pack("<I4s", len(chunk_json), b"JSON") + chunk_json
                     + struct.pack("<I4s", len(binary), b"BIN\0") + binary)
    id = guid(path.stem)
    meta = {"guid": id}
    if convex:
        meta["collision"] = {"mode": "hull"}
    path.with_suffix(".glb.meta.json").write_text(json.dumps(meta) + "\n")
    return id


def stage(source, dest, textures):
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(source, dest)
    out = dest / "generated"
    out.mkdir()
    palette = {json.loads(p.read_text())["guid"]: p.name.split(".")[0]
               for p in source.rglob("*.procmesh.json.meta.json")}
    sphere = Mesh()
    sphere.sphere()
    cube = Mesh()
    cube.box((0, 0, 0), (1, 1, 1))
    football = Mesh()
    football.sphere(.47)
    forms = {
        SPHERE: write_glb(out / "textured-roller.glb", sphere, textures, "enamel"),
        CUBE: write_glb(out / "textured-cube.glb", cube, textures, "copper"),
        FOOTBALL: write_glb(out / "textured-football.glb", football, textures, "enamel", football_panels()),
    }
    for shape, (asset, material, radius) in POLYHEDRA.items():
        mesh = Mesh()
        mesh.convex_solid(solid_points(shape, radius))
        forms[asset] = write_glb(out / f"form-{shape}.glb", mesh, textures, material, convex=True)
    instances = {}
    for name, folder in (("level1", "campaign"), ("level2", "campaign"), ("level3", "level3")):
        path = dest / folder / f"{name}.scene.json"
        scene = json.loads(path.read_text())
        meshes = defaultdict(Mesh)
        coverage = defaultdict(list)
        for entity in scene["entities"]:
            parts = entity["components"]
            model = parts.get("Model")
            if not model:
                continue
            asset = model["asset"]
            if asset in forms:
                model["asset"] = forms[asset]
                continue
            material = palette[asset]
            transform = parts["Transform"]
            size = tuple(transform.get("scale", (1, 1, 1)))
            movable = parts.get("RigidBody", {}).get("motion") == "Kinematic"
            name_of_entity = parts["Name"]["value"]
            movable |= "gate" in name_of_entity and parts.get("RigidBody") is not None
            movable |= name_of_entity.startswith("aim marker ")
            movable |= name_of_entity == "tower key"
            if movable:
                key = material, size
                if key not in instances:
                    mesh = Mesh()
                    mesh.box((0, 0, 0), (1, 1, 1), texture_size=size)
                    label = f"{material}-{len(instances)}"
                    instances[key] = write_glb(out / f"moving-{label}.glb", mesh, textures, material)
                model["asset"] = instances[key]
            else:
                meshes[material].box(tuple(transform["position"]), size, transform.get("rotation"),
                                     coverage, tile_meters=SURFACE_TILE_METERS.get(material, TILE_METERS))
                del parts["Model"]
        for rectangles in coverage.values():
            if any(common_area(a, b) for a, b in itertools.combinations(rectangles, 2)):
                raise ValueError(f"{name}: coplanar render faces overlap after clipping")
        trimmed = sum(mesh.trimmed for mesh in meshes.values())
        print(f"{name}: clipped {trimmed} coplanar faces; verified {len(coverage)} plane groups")
        next_id = max(entity["id"] for entity in scene["entities"]) + 1
        for offset, (material, mesh) in enumerate(sorted(meshes.items())):
            if not mesh.indices:
                continue
            id = write_glb(out / f"{name}-{material}.glb", mesh, textures, material)
            scene["entities"].append({"id": next_id + offset, "components": {
                "Name": {"value": material + " scenery"},
                "Transform": {}, "Model": {"asset": id},
            }})
        path.write_text(json.dumps(scene, separators=(",", ":")) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("textures", type=Path)
    args = parser.parse_args()
    if args.output.resolve() == args.source.resolve() or args.output.name != "textured-sources":
        parser.error("output must be the build tree's textured-sources directory")
    stage(args.source, args.output, args.textures)


if __name__ == "__main__":
    main()
