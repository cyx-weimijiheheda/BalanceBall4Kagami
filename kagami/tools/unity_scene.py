# SPDX-License-Identifier: Apache-2.0
"""Read Unity's text serialization, including the scene's nested prefab instances."""

import re
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from functools import cache

import yaml

HEADER = re.compile(r"^--- !u!(\d+) &(-?\d+)( stripped)?\s*$", re.MULTILINE)
PROPERTY = re.compile(r"\.Array\.data\[(\d+)\]")


@dataclass
class Record:
    kind: int
    id: str
    data: dict
    stripped: bool = False


@cache
def read_records(path):
    source = path.read_text()
    records = {}
    headers = list(HEADER.finditer(source))
    for index, match in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(source)
        kind, key, stripped = match.groups()
        # A base loader preserves numeric-looking GUIDs, hex blobs, and reference IDs exactly.
        fields = yaml.load(source[match.end() : end], Loader=yaml.CBaseLoader)
        records[key] = Record(
            int(kind), key, next(iter(fields.values())), bool(stripped)
        )
    return records


def reference(data, field):
    return data.get(field, {}).get("fileID", "0")


def vector(data, components=("x", "y", "z"), default=(0, 0, 0)):
    return tuple(
        float(data.get(component, fallback))
        for component, fallback in zip(components, default)
    )


def refkey(data):
    return data.get("guid", ""), data.get("fileID", "0")


def apply_property(record, modification):
    path = PROPERTY.sub(r".\1", modification["propertyPath"]).split(".")
    current = record
    for field in path[:-1]:
        if isinstance(current, list):
            index = int(field)
            if index >= len(current):
                return
            current = current[index]
        else:
            if field not in current:
                return
            current = current[field]
    field = path[-1]
    value = modification.get("value", "")
    target = modification.get("objectReference", {})
    if isinstance(current, list):
        index = int(field)
        if index < len(current):
            current[index] = target if isinstance(current[index], dict) else value
    elif (
        field in current
        and isinstance(current[field], dict)
        and "fileID" in current[field]
    ):
        current[field] = target
    else:
        current[field] = value


def remap_references(value, prefix):
    if isinstance(value, dict):
        if "fileID" in value and not value.get("guid") and value["fileID"] in prefix:
            value["fileID"] = prefix[value["fileID"]]
        else:
            for child in value.values():
                remap_references(child, prefix)
    elif isinstance(value, list):
        for child in value:
            remap_references(child, prefix)


class Project:
    def __init__(self, path):
        self.path = path
        self.assets = {}
        for meta in (path / "Assets").rglob("*.meta"):
            match = re.search(r"^guid: ([a-f0-9]{32})$", meta.read_text(), re.MULTILINE)
            if match:
                self.assets[match[1]] = meta.with_suffix("")
        self.prefab_counts = defaultdict(int)
        self.scene = cache(self.scene)

    def asset(self, ref):
        guid, file_id = refkey(ref)
        path = self.assets.get(guid)
        if path and path.suffix in (".mat", ".asset", ".prefab"):
            return read_records(path).get(file_id)
        return None

    def model_prefab(self, path, guid):
        # The repository's single-node FBX decorations all override these file IDs.
        owner, transform, renderer = (
            "919132149155446097",
            "-8679921383154817045",
            "-7511558181221131132",
        )
        link = {"m_GameObject": {"fileID": owner}}
        material = next(
            g for g, asset in self.assets.items() if asset.name == "Dungeon Atlas.mat"
        )
        return {
            owner: Record(1, owner, {"m_Name": path.stem, "m_IsActive": "1"}),
            transform: Record(
                4,
                transform,
                dict(
                    link,
                    m_Father={"fileID": "0"},
                    m_LocalPosition={},
                    m_LocalRotation={},
                    m_LocalScale={},
                ),
            ),
            renderer: Record(
                23,
                renderer,
                dict(link, m_Materials=[{"guid": material, "fileID": "2100000"}]),
            ),
            "filter": Record(
                33, "filter", dict(link, m_Mesh={"guid": guid, "fileID": "fbx"})
            ),
        }

    def scene(self, path):
        source = read_records(path)
        expanded = {
            key: deepcopy(record)
            for key, record in source.items()
            if not record.stripped and record.kind != 1001
        }
        stripped = defaultdict(dict)
        for key, record in source.items():
            if record.stripped:
                inst = reference(record.data, "m_PrefabInstance")
                original = reference(record.data, "m_CorrespondingSourceObject")
                stripped[inst][original] = key

        for key, instance in source.items():
            if instance.kind != 1001:
                continue
            data = instance.data
            guid, _ = refkey(data["m_SourcePrefab"])
            filename = self.assets.get(guid)
            if filename is None:
                raise ValueError(f"{path.name}: missing prefab {guid}")
            if filename.suffix.lower() == ".fbx":
                prefab = self.model_prefab(filename, guid)
            elif filename.suffix == ".prefab":
                prefab = deepcopy(self.scene(filename))
            else:
                raise ValueError(f"{path.name}: unsupported prefab {filename}")
            overrides = data["m_Modification"]
            for change in overrides.get("m_Modifications", []):
                _, target = refkey(change["target"])
                if target in prefab:
                    apply_property(prefab[target].data, change)
            removed = {
                item["fileID"] for item in overrides.get("m_RemovedComponents", [])
            }
            mapping = {i: stripped[key].get(i, f"{key}/{i}") for i in prefab}
            for original, record in prefab.items():
                if original in removed:
                    continue
                root = record.kind == 4 and reference(record.data, "m_Father") == "0"
                remap_references(record.data, mapping)
                if root:
                    record.data["m_Father"] = overrides.get(
                        "m_TransformParent", {"fileID": "0"}
                    )
                record.id = mapping[original]
                expanded[record.id] = record
            self.prefab_counts[path.name] += 1
        return expanded


def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def scale(a, factor):
    return tuple(x * factor for x in a)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def length(a):
    return dot(a, a) ** 0.5


def unit(a):
    norm = length(a)
    return scale(a, 1 / norm) if norm > 1e-10 else (0, 1, 0)


def rotate_quaternion(value, q):
    axis, w = q[:3], q[3]
    t = scale(cross(axis, value), 2)
    return add(value, add(scale(t, w), cross(axis, t)))


def transform_vector(basis, value):
    return tuple(
        sum(column[i] * x for column, x in zip(basis, value)) for i in range(3)
    )


def reflect(point):
    return (point[0], point[1], -point[2])


class Hierarchy:
    def __init__(self, records):
        self.records = records
        self.world = cache(self.world)
        self.active = cache(self.active)
        self.components = defaultdict(dict)
        for record in records.values():
            owner = reference(record.data, "m_GameObject")
            if owner != "0":
                self.components[owner].setdefault(record.kind, []).append(record.data)

    def world(self, key):
        t = self.records[key].data
        position = vector(t["m_LocalPosition"])
        q = vector(t["m_LocalRotation"], ("x", "y", "z", "w"), (0, 0, 0, 1))
        signs = vector(t["m_LocalScale"], default=(1, 1, 1))
        basis = tuple(
            rotate_quaternion(tuple(s if i == j else 0 for j in range(3)), q)
            for i, s in enumerate(signs)
        )
        parent = reference(t, "m_Father")
        if parent == "0":
            return position, basis
        origin, space = self.world(parent)
        return add(origin, transform_vector(space, position)), tuple(
            transform_vector(space, column) for column in basis
        )

    def active(self, key):
        t = self.records[key].data
        owner = self.records.get(reference(t, "m_GameObject"))
        if not owner or owner.data.get("m_IsActive") == "0":
            return False
        parent = reference(t, "m_Father")
        return parent == "0" or self.active(parent)
