"""Closed schema for the version 1 compatibility profile."""

import re
from graphlib import CycleError, TopologicalSorter


def _fields(record, path, *names):
    if not isinstance(record, dict):
        raise ValueError(f"{path}: expected object")
    missing = set(names) - record.keys()
    extra = record.keys() - set(names)
    if missing or extra:
        raise ValueError(f"{path}: missing {sorted(missing)}, unexpected {sorted(extra)}")


def _identifier(value, path):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", value):
        raise ValueError(f"{path}: invalid identifier {value!r}")


def _strings(values, path):
    if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError(f"{path}: expected list of nonempty strings")
    if len(set(values)) != len(values):
        raise ValueError(f"{path}: duplicate entries")


def validate_schema(data):
    _fields(data, "release", "schema_version", "profile", "release", "concepts", "terms")
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise ValueError("schema_version: expected integer 1")
    if data["profile"] != "legacy":
        raise ValueError("profile: expected legacy")
    version = data["release"]
    if not isinstance(version, str) or not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        raise ValueError("release: expected numeric major.minor.patch")
    for name in ("concepts", "terms"):
        if not isinstance(data[name], dict) or not data[name]:
            raise ValueError(f"{name}: expected nonempty object")

    nodes = data["concepts"]
    graph = TopologicalSorter()
    for key, node in nodes.items():
        path = f"concepts.{key}"
        _identifier(key, path)
        _fields(node, path, "kind", "label", "parent", "lexical_mappings")
        if not isinstance(node["label"], str) or not node["label"].strip():
            raise ValueError(f"{path}.label: expected nonempty string")
        if node["kind"] not in ("category", "attribute", "value"):
            raise ValueError(f"{path}.kind: invalid kind")
        _strings(node["lexical_mappings"], f"{path}.lexical_mappings")
        for mapping in node["lexical_mappings"]:
            _identifier(mapping, f"{path}.lexical_mappings")
        parent = node["parent"]
        if parent is not None:
            _identifier(parent, f"{path}.parent")
            if parent not in nodes:
                raise ValueError(f"{path}.parent: unknown parent {parent}")
            graph.add(key, parent)
    try:
        graph.prepare()
    except CycleError as exc:
        raise ValueError(f"parent cycle {exc.args[1]}") from exc

    for key, node in nodes.items():
        parent = node["parent"]
        if parent is None:
            if node["kind"] != "category":
                raise ValueError(f"concepts.{key}: only categories can be roots")
            continue
        required = "attribute" if node["kind"] == "value" else "category"
        if nodes[parent]["kind"] != required:
            raise ValueError(f"concepts.{key}.parent: expected {required}")

    for key, term in data["terms"].items():
        path = f"terms.{key}"
        _identifier(key, path)
        _fields(term, path, "target", "languages", "aliases")
        _identifier(term["target"], f"{path}.target")
        if term["target"] not in nodes:
            raise ValueError(f"{path}.target: unknown target {term['target']}")
        _strings(term["aliases"], f"{path}.aliases")
        _strings(term["languages"], f"{path}.languages")
        if not term["languages"] or not all(
            re.fullmatch(r"[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})*", lang)
            for lang in term["languages"]
        ):
            raise ValueError(f"{path}.languages: expected language tags")
