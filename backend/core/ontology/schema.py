"""Closed schemas for legacy and relational ontology releases."""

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
    version_id = data.get("schema_version") if isinstance(data, dict) else None
    if type(version_id) is not int or version_id not in (1, 2):
        raise ValueError("schema_version: expected integer 1 or 2")
    extra = ("category_root", "applicability", "relationships") if version_id == 2 else ()
    if version_id == 2 and "category_aliases" in data:
        extra += ("category_aliases",)
    _fields(data, "release", "schema_version", "profile", "release", "concepts", "terms", *extra)
    profile = "relational" if version_id == 2 else "legacy"
    if data["profile"] != profile:
        raise ValueError(f"profile: expected {profile}")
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

    if version_id == 2:
        _validate_relationships(data)


def _validate_relationships(data):
    nodes = data["concepts"]
    root = data["category_root"]
    _identifier(root, "category_root")
    if root not in nodes or nodes[root]["parent"] is not None:
        raise ValueError("category_root: expected a root category")
    children = {}
    for key, node in nodes.items():
        if node["kind"] == "category":
            children.setdefault(node["parent"], []).append(key)
    categories = set()
    pending = [root]
    while pending:
        key = pending.pop()
        categories.add(key)
        pending.extend(children.get(key, ()))

    aliases = data.get("category_aliases", {})
    if not isinstance(aliases, dict):
        raise ValueError("category_aliases: expected object")
    for category, names in aliases.items():
        if category not in categories:
            raise ValueError(f"category_aliases.{category}: expected product category")
        _strings(names, f"category_aliases.{category}")

    for field in ("applicability", "relationships"):
        if not isinstance(data[field], list):
            raise ValueError(f"{field}: expected list")
    scopes = set()
    for i, rule in enumerate(data["applicability"]):
        path = f"applicability[{i}]"
        _fields(rule, path, "category_id", "attribute_id", "mode")
        category, attribute = rule["category_id"], rule["attribute_id"]
        _identifier(category, path + ".category_id")
        _identifier(attribute, path + ".attribute_id")
        if category not in categories or nodes.get(attribute, {}).get("kind") != "attribute":
            raise ValueError(f"{path}: expected product category and attribute")
        if rule["mode"] not in ("allowed", "required", "forbidden"):
            raise ValueError(f"{path}.mode: invalid applicability mode")
        if (category, attribute) in scopes:
            raise ValueError(f"{path}: duplicate rule for {category}.{attribute}")
        scopes.add((category, attribute))

    pairs = set()
    for i, edge in enumerate(data["relationships"]):
        path = f"relationships[{i}]"
        _fields(edge, path, "source", "type", "target")
        if edge["type"] != "shares_features_with":
            raise ValueError(f"{path}.type: unsupported relationship")
        for end in ("source", "target"):
            _identifier(edge[end], f"{path}.{end}")
            if edge[end] not in categories:
                raise ValueError(f"{path}.{end}: expected product category")
        pair = frozenset((edge["source"], edge["target"]))
        if len(pair) != 2 or pair in pairs:
            raise ValueError(f"{path}: self-link or duplicate relationship")
        pairs.add(pair)
