# SPDX-License-Identifier: Apache-2.0
"""Geometry and material conversion for Unity-authored BalanceBall maps."""

import json
import math
import struct
import subprocess
import zlib
from collections import defaultdict
from dataclasses import dataclass, field
from functools import cache

from stage_assets import Mesh, guid
from unity_scene import (
    add,
    cross,
    dot,
    read_records,
    refkey,
    reflect,
    scale,
    transform_vector,
    unit,
    vector,
)


def reversed_faces(indices):
    for a, b, c in zip(indices[::3], indices[1::3], indices[2::3]):
        yield from (a, c, b)


@dataclass
class Geometry:
    positions: list
    normals: list
    uv: list
    parts: list
    colors: list = field(default_factory=list)

    def append(self, source, world, part=0):
        origin, basis = world
        n_axes = [
            cross(basis[1], basis[2]),
            cross(basis[2], basis[0]),
            cross(basis[0], basis[1]),
        ]
        orientation = 1 if dot(n_axes[0], basis[0]) > 0 else -1
        indices = source.parts[part]
        remap = {}
        for index in dict.fromkeys(indices):
            remap[index] = len(self.positions)
            self.positions.append(
                reflect(add(origin, transform_vector(basis, source.positions[index])))
            )
            self.normals.append(
                reflect(
                    unit(
                        scale(
                            transform_vector(n_axes, source.normals[index]), orientation
                        )
                    )
                )
            )
            u, v = source.uv[index]
            self.uv.append((u, 1 - v))
            self.colors.append(source.colors[index] if source.colors else (1, 1, 1, 1))
        self.parts[0].extend(
            remap[i] for i in (reversed_faces(indices) if orientation > 0 else indices)
        )

    @classmethod
    def empty(cls):
        return cls([], [], [], [[]])


@cache
def primitive(key):
    mesh = Mesh()
    if key == "10202":
        mesh.box((0, 0, 0), (1, 1, 1))
    elif key == "10206":
        # Unity's built-in cylinder has a one-meter diameter and two-meter height.
        sectors = 20
        for i in range(sectors):
            a, b = [theta * math.tau / sectors for theta in (i, i + 1)]
            x, z = math.cos(a), math.sin(a)
            u, v = math.cos(b), math.sin(b)
            foot_a, foot_b = (0.5 * x, -1, 0.5 * z), (0.5 * u, -1, 0.5 * v)
            cap_a, cap_b = (0.5 * x, 1, 0.5 * z), (0.5 * u, 1, 0.5 * v)
            first = len(mesh.positions)
            mesh.positions.extend((foot_a, cap_a, cap_b, foot_b))
            mesh.normals.extend(((x, 0, z), (x, 0, z), (u, 0, v), (u, 0, v)))
            mesh.uvs.extend(
                (
                    (i / sectors, 0),
                    (i / sectors, 1),
                    ((i + 1) / sectors, 1),
                    ((i + 1) / sectors, 0),
                )
            )
            mesh.indices.extend(first + j for j in (0, 1, 2, 0, 2, 3))
            for y, start, end, facing in (
                (-1, foot_a, foot_b, -1),
                (1, cap_b, cap_a, 1),
            ):
                first = len(mesh.positions)
                mesh.positions.extend(((0, y, 0), start, end))
                mesh.normals.extend(((0, facing, 0),) * 3)
                mesh.uvs.extend(
                    (
                        (0.5, 0.5),
                        (start[0] + 0.5, start[2] + 0.5),
                        (end[0] + 0.5, end[2] + 0.5),
                    )
                )
                mesh.indices.extend(range(first, first + 3))
    else:
        raise ValueError(f"Unsupported Unity primitive {key}")
    # Built-in shapes use a full UV tile on each hard face.
    uv = mesh.uvs
    if key == "10202":
        uv = [(0, 0), (1, 0), (1, 1), (0, 1)] * (len(mesh.positions) // 4)
    return Geometry(mesh.positions, mesh.normals, uv, [mesh.indices])


def read_mesh(data):
    vertices = data["m_VertexData"]
    count = int(vertices["m_VertexCount"])
    raw = bytes.fromhex(vertices["_typelessdata"])
    layouts = []
    strides = defaultdict(int)
    formats = {0: ("f", 4, 1), 1: ("e", 2, 1), 2: ("B", 1, 255)}
    for channel in vertices["m_Channels"]:
        dim = int(channel["dimension"]) & 15
        if not dim:
            layouts.append(None)
            continue
        stream = int(channel["stream"])
        fmt, width, normalization = formats[int(channel["format"])]
        offset = int(channel["offset"])
        strides[stream] = max(strides[stream], offset + dim * width)
        layouts.append((stream, offset, fmt, dim, normalization))
    offsets = {}
    byte = 0
    for stream, stride in sorted(strides.items()):
        offsets[stream] = byte
        byte = (byte + count * stride + 15) & ~15

    def channel(index, fallback=None):
        if index >= len(layouts) or layouts[index] is None:
            return [fallback] * count if fallback is not None else []
        stream, offset, fmt, dim, divisor = layouts[index]
        fmt = "<" + fmt * dim
        start = offsets[stream] + offset
        return [
            tuple(
                x / divisor
                for x in struct.unpack_from(fmt, raw, start + i * strides[stream])
            )
            for i in range(count)
        ]

    index_format = "I" if data["m_IndexFormat"] == "1" else "H"
    width = struct.calcsize(index_format)
    parts = []
    for part in data["m_SubMeshes"]:
        if part["topology"] != "0":
            raise ValueError(f"{data['m_Name']}: expected triangle topology")
        start, num, base = [
            int(part[field]) for field in ("firstByte", "indexCount", "baseVertex")
        ]
        encoded = data["m_IndexBuffer"][2 * start : 2 * (start + num * width)]
        parts.append(
            [
                v + base
                for v in struct.unpack("<" + index_format * num, bytes.fromhex(encoded))
            ]
        )
    return Geometry(
        channel(0), channel(1, (0, 1, 0)), channel(4, (0, 0)), parts, channel(3)
    )


def rgba_png(width, height, pixels):
    def chunk(tag, content):
        return (
            struct.pack(">I", len(content))
            + tag
            + content
            + struct.pack(">I", zlib.crc32(tag + content))
        )

    stride = width * 4
    rows = b"".join(
        b"\0" + pixels[y * stride : (y + 1) * stride] for y in reversed(range(height))
    )
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


class SourceAssets:
    def __init__(self, project, scratch):
        self.project = project
        self.scratch = scratch
        self.mesh = cache(self.mesh)
        self.texture = cache(self.texture)
        self.physics_material = cache(self.physics_material)
        self.material = cache(self.material)

    def mesh(self, key):
        asset_guid, id = key
        if asset_guid == "0000000000000000e000000000000000":
            return primitive(id)
        file = self.project.assets[asset_guid]
        if file.suffix.lower() == ".fbx":
            return self.fbx(file)
        return read_mesh(read_records(file)[id].data)

    def fbx(self, file):
        # Assimp reads the supplied FBX. Material assignments come from Unity's prefab overrides.
        path = self.scratch / (file.stem + ".gltf")
        subprocess.run(
            ["assimp", "export", str(file), str(path), "-f", "gltf2"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        doc = json.loads(path.read_text())
        shapes = [node for node in doc["nodes"] if "mesh" in node]
        if len(shapes) != 1 or any(
            k in shapes[0] for k in ("matrix", "translation", "rotation", "scale")
        ):
            raise ValueError(f"{file}: expected a single untransformed model node")
        payloads = [
            (path.parent / entry["uri"]).read_bytes() for entry in doc["buffers"]
        ]

        def read(accessor):
            item = doc["accessors"][accessor]
            view = doc["bufferViews"][item["bufferView"]]
            dim = {"SCALAR": 1, "VEC2": 2, "VEC3": 3}[item["type"]]
            fmt = "<" + {5126: "f", 5125: "I", 5123: "H"}[item["componentType"]] * dim
            width = view.get("byteStride", struct.calcsize(fmt))
            offset = view.get("byteOffset", 0) + item.get("byteOffset", 0)
            return [
                struct.unpack_from(fmt, payloads[view["buffer"]], offset + i * width)
                for i in range(item["count"])
            ]

        primitives = doc["meshes"][shapes[0]["mesh"]]["primitives"]
        if len(primitives) != 1:
            raise ValueError(f"{file}: expected one material slot")
        primitive_doc = primitives[0]
        attrs = primitive_doc["attributes"]
        return Geometry(
            [reflect(v) for v in read(attrs["POSITION"])],
            [reflect(v) for v in read(attrs["NORMAL"])],
            [(u, 1 - v) for u, v, *_ in read(attrs["TEXCOORD_0"])],
            [list(reversed_faces([i for (i,) in read(primitive_doc["indices"])]))],
        )

    def texture(self, key):
        asset_guid, id = key
        file = self.project.assets[asset_guid]
        if file.suffix.lower() in (".png", ".jpg", ".jpeg"):
            return (
                file.read_bytes(),
                "image/png" if file.suffix.lower() == ".png" else "image/jpeg",
            )
        t = read_records(file)[id].data
        width, height = int(t["m_Width"]), int(t["m_Height"])
        if t["m_TextureFormat"] != "4":
            raise ValueError(f"{file}: expected RGBA32 texture {id}")
        pixels = bytes.fromhex(t["_typelessdata"][: width * height * 8])
        return rgba_png(width, height, pixels), "image/png"

    def physics_material(self, key, dest):
        asset_guid, id = key
        source = self.project.assets.get(asset_guid)
        if source is None:
            return "default", None
        data = read_records(source)[id].data
        label = data["m_Name"]
        stem = "unity-surface-" + asset_guid
        path = dest / (stem + ".physmat.json")
        material_id = guid(stem)
        path.write_text(
            json.dumps(
                {
                    "friction": float(data["m_DynamicFriction"]),
                    "restitution": float(data["m_Bounciness"]),
                    "surface": label,
                }
            )
            + "\n"
        )
        path.with_name(path.name + ".meta.json").write_text(
            json.dumps({"guid": material_id}) + "\n"
        )
        return label, material_id

    def material(self, key):
        asset_guid, id = key
        if asset_guid not in self.project.assets:
            return {
                "name": "default",
                "pbrMetallicRoughness": {"metallicFactor": 0},
            }, ()
        file = self.project.assets[asset_guid]
        material = read_records(file)[id].data
        props = material["m_SavedProperties"]
        fluids = {
            k: float(v) for item in props.get("m_Floats", []) for k, v in item.items()
        }
        colors = {k: v for item in props.get("m_Colors", []) for k, v in item.items()}
        maps = {k: v for item in props.get("m_TexEnvs", []) for k, v in item.items()}
        base = vector(
            colors.get("_BaseColor", colors.get("_Color", {})),
            ("r", "g", "b", "a"),
            (1, 1, 1, 1),
        )
        base = tuple(max(0, min(x, 1)) for x in base)
        pbr = {
            "baseColorFactor": base,
            "roughnessFactor": 1 - fluids.get("_Smoothness", 0.3),
            "metallicFactor": fluids.get("_Metallic", 0),
        }
        out = {
            "name": material["m_Name"],
            "pbrMetallicRoughness": pbr,
            "doubleSided": fluids.get("_Cull", 2) == 0,
        }
        if fluids.get("_AlphaClip", 0):
            out["alphaMode"] = "MASK"
            out["alphaCutoff"] = fluids.get("_Cutoff", 0.5)
        elif fluids.get("_Surface", 0):
            out["alphaMode"] = "BLEND"
        textures = []
        for src, dst, binding in (
            (("_BaseMap", "_MainTex"), pbr, "baseColorTexture"),
            (("_BumpMap",), out, "normalTexture"),
            (("_EmissionMap",), out, "emissiveTexture"),
        ):
            for name in src:
                tex = maps.get(name, {})
                texture = refkey(tex.get("m_Texture", {}))
                if texture[0] in self.project.assets:
                    textures.append((binding, texture))
                    break
        emissive = vector(colors.get("_EmissionColor", {}), ("r", "g", "b"))
        if any(emissive):
            strength = max(1, *emissive)
            out["emissiveFactor"] = [max(0, x) / strength for x in emissive]
            if strength > 1:
                out["extensions"] = {
                    "KHR_materials_emissive_strength": {"emissiveStrength": strength}
                }
        return out, textures


def write_glb(path, batches, assets, collision=False):
    source_id = guid(path.stem)
    meta = {"guid": source_id}
    if collision:
        meta["collision"] = {"mode": "mesh"}
    binary = bytearray()
    doc = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": []}],
        "materials": [],
        "bufferViews": [],
        "accessors": [],
        "images": [],
        "textures": [],
        "buffers": [],
    }

    def buffer(payload, target=None):
        binary.extend(b"\0" * (-len(binary) % 4))
        view = {"buffer": 0, "byteOffset": len(binary), "byteLength": len(payload)}
        if target:
            view["target"] = target
        index = len(doc["bufferViews"])
        doc["bufferViews"].append(view)
        binary.extend(payload)
        return index

    def accessor(data, dim, fmt="f", bounds=False):
        values = [x for row in data for x in row] if dim > 1 else data
        payload = struct.pack("<" + str(len(values)) + fmt, *values)
        entry = {
            "bufferView": buffer(payload, 34962 if fmt == "f" else 34963),
            "count": len(data),
            "type": f"VEC{dim}" if dim > 1 else "SCALAR",
            "componentType": 5126 if fmt == "f" else 5125,
        }
        if bounds:
            entry["min"] = [min(values[i::dim]) for i in range(dim)]
            entry["max"] = [max(values[i::dim]) for i in range(dim)]
        index = len(doc["accessors"])
        doc["accessors"].append(entry)
        return index

    textures = {}
    for key, mesh in batches.items():
        if collision:
            label, material_id = assets.physics_material(key, path.parent)
            if material_id:
                meta["collision"].setdefault("materials", {})[label] = material_id
            mat, bindings = {"name": label}, ()
        else:
            mat, bindings = assets.material(key)
            mat = json.loads(json.dumps(mat))
        for binding, texture in bindings:
            if texture not in textures:
                payload, mime = assets.texture(texture)
                image = len(doc["images"])
                doc["images"].append({"bufferView": buffer(payload), "mimeType": mime})
                textures[texture] = len(doc["textures"])
                doc["textures"].append({"source": image})
            target = (
                mat["pbrMetallicRoughness"] if binding == "baseColorTexture" else mat
            )
            target[binding] = {"index": textures[texture]}
        material = len(doc["materials"])
        doc["materials"].append(mat)
        for extension in mat.get("extensions", {}):
            used = doc.setdefault("extensionsUsed", [])
            if extension not in used:
                used.append(extension)
        attributes = {"POSITION": accessor(mesh.positions, 3, bounds=True)}
        if not collision:
            attributes.update(
                NORMAL=accessor(mesh.normals, 3), TEXCOORD_0=accessor(mesh.uv, 2)
            )
            if any(color != (1, 1, 1, 1) for color in mesh.colors):
                attributes["COLOR_0"] = accessor(mesh.colors, 4)
        doc["meshes"][0]["primitives"].append(
            {
                "attributes": attributes,
                "indices": accessor(mesh.parts[0], 1, "I"),
                "material": material,
            }
        )
    binary.extend(b"\0" * (-len(binary) % 4))
    doc["buffers"].append({"byteLength": len(binary)})
    header = json.dumps(doc, separators=(",", ":")).encode()
    header += b" " * (-len(header) % 4)
    path.write_bytes(
        struct.pack("<4sII", b"glTF", 2, 28 + len(header) + len(binary))
        + struct.pack("<I4s", len(header), b"JSON")
        + header
        + struct.pack("<I4s", len(binary), b"BIN\0")
        + binary
    )
    path.with_suffix(".glb.meta.json").write_text(json.dumps(meta) + "\n")
    return source_id
