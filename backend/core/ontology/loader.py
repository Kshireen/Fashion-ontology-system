"""Read one release for both the lexical and concept layers."""

import json
from graphlib import CycleError, TopologicalSorter
from pathlib import Path


DEFAULT_PATH = Path(__file__).parent / "definitions" / "ontology.json"


class OntologyLoadError(ValueError):
    """The requested release could not be loaded safely."""


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _strings(record, field, key):
    values = record[field]
    if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
        raise ValueError(f"{key}.{field} must be a list of nonempty strings")


def _validate(data):
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("expected schema_version 1")
    concepts, terms = data["concepts"], data["terms"]
    if not all(isinstance(group, dict) and group for group in (concepts, terms)):
        raise ValueError("concepts and terms must be nonempty objects")

    graph = TopologicalSorter()
    for key, node in concepts.items():
        if not key or not isinstance(node["label"], str) or not node["label"].strip():
            raise ValueError(f"invalid concept ID or label for {key!r}")
        if node["kind"] not in ("category", "attribute", "value"):
            raise ValueError(f"{key}: invalid concept kind")
        _strings(node, "lexical_mappings", key)
        parent = node["parent"]
        if parent is not None:
            if parent not in concepts:
                raise ValueError(f"{key}: unknown parent {parent!r}")
            graph.add(key, parent)
        for mapping in node["lexical_mappings"]:
            if mapping in terms and terms[mapping]["target"] != key:
                raise ValueError(f"{key}: conflicting mapping for {mapping}")
    try:
        graph.prepare()
    except CycleError as exc:
        raise ValueError(f"parent cycle {exc.args[1]}") from exc

    owners = {}
    for key, term in terms.items():
        target = term["target"]
        if not key or target not in concepts:
            raise ValueError(f"{key}: invalid term or unknown target {target!r}")
        if key in concepts and key != target:
            raise ValueError(f"{key}: term conflicts with existing concept ID")
        _strings(term, "aliases", key)
        _strings(term, "languages", key)
        for phrase in [key, *term["aliases"]]:
            if owners.setdefault(phrase, key) != key:
                raise ValueError(f"{key}: conflicting alias {phrase!r}")


def load_ontology(path=None):
    """Return a fresh validated document. Never fall back after a load error."""
    source = DEFAULT_PATH if path is None else Path(path)
    try:
        data = json.loads(source.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
        _validate(data)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise OntologyLoadError(f"Cannot load ontology from {source}: {exc}") from exc
    return data
