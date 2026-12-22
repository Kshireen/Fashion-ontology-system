"""Read one release for both the lexical and concept layers."""

import json
import re
from pathlib import Path

from .compiler import compile_release

DEFAULT_PATH = Path(__file__).parent / "definitions" / "ontology.json"
REGISTRY = Path(__file__).parent / "releases"


class OntologyLoadError(ValueError):
    """The requested release could not be loaded safely."""


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique_keys)
    except (OSError, ValueError) as exc:
        raise OntologyLoadError(f"Cannot read {path}: {exc}") from exc


def read_manifest(directory):
    manifest = read_json(Path(directory) / "manifest.json")
    try:
        entries = manifest["releases"]
        if not isinstance(entries, dict) or manifest["active"] not in entries:
            raise ValueError("unknown active release")
        for version, entry in entries.items():
            if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
                raise ValueError("invalid release identifier")
            if not re.fullmatch(r"[0-9a-f]{64}", entry["digest"]):
                raise ValueError(f"invalid digest for {version}")
        if not isinstance(manifest["history"], list):
            raise ValueError("invalid history")
    except (KeyError, TypeError, ValueError) as exc:
        raise OntologyLoadError(f"Invalid release manifest: {exc}") from exc
    return manifest


def _read(path, *, compiled, version=None, directory=REGISTRY):
    """Pin one manifest read so an activation cannot mix release files."""
    if path is not None and version is not None:
        raise OntologyLoadError("Specify a file or a release version, not both")
    if path is None:
        manifest = read_manifest(directory)
        version = manifest["active"] if version is None else version
        if version not in manifest["releases"]:
            raise OntologyLoadError(f"Unknown ontology release {version!r}")
        source = Path(directory) / f"{version}.json"
    else:
        source = Path(path)
    data = read_json(source)
    try:
        release = compile_release(data)
        if path is None and (version != release.release or
                             release.digest != manifest["releases"][version]["digest"]):
            raise ValueError("release version or digest mismatch")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise OntologyLoadError(f"Cannot load ontology from {source}: {exc}") from exc
    return release if compiled else data


def load_ontology(path=None, *, version=None, directory=REGISTRY):
    """Return editable JSON data for tooling and release authors."""
    return _read(path, compiled=False, version=version, directory=directory)


def load_release(path=None, *, version=None, directory=REGISTRY):
    """Validate and compile the runtime release once per extractor."""
    return _read(path, compiled=True, version=version, directory=directory)
