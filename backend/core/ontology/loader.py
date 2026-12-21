"""Read one release for both the lexical and concept layers."""

import json
from pathlib import Path

from .compiler import compile_release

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


def _read(path, *, compiled):
    """Return a fresh validated document. Never fall back after a load error."""
    source = DEFAULT_PATH if path is None else Path(path)
    try:
        data = json.loads(source.read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
        release = compile_release(data)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise OntologyLoadError(f"Cannot load ontology from {source}: {exc}") from exc
    return release if compiled else data


def load_ontology(path=None):
    """Return editable JSON data for tooling and release authors."""
    return _read(path, compiled=False)


def load_release(path=None):
    """Validate and compile the runtime release once per extractor."""
    return _read(path, compiled=True)
