"""Single-directory release store for trusted, offline ontology maintainers."""

import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from .changes import diff_releases
from .loader import REGISTRY, load_ontology, load_release, read_manifest


def _number(version):
    return tuple(map(int, version.split(".")))


def _write(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as f:
        temp = Path(f.name)
    try:
        with temp.open("w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def _edit(directory, note):
    if not note.strip():
        raise ValueError("A release or migration note is required")
    lock = directory / ".writer.lock"
    with lock.open("x"):
        pass
    try:
        manifest = read_manifest(directory)
        yield manifest
        _write(directory / "manifest.json", manifest)
    finally:
        lock.unlink()


def _record(manifest, action, version, note):
    manifest["history"].append({
        "action": action, "version": version, "previous_active": manifest["active"],
        "note": note, "at": datetime.now(timezone.utc).isoformat(),
    })


def publish(path, note, *, directory=REGISTRY):
    """Seal a validated snapshot. Activation is always a separate operation."""
    directory = Path(directory)
    data = load_ontology(path)
    version = data["release"]
    with _edit(directory, note) as manifest:
        entries = manifest["releases"]
        latest = max(entries, key=_number)
        previous, candidate = _number(latest), _number(version)
        if candidate <= previous:
            raise ValueError(f"Release must be newer than {latest}")
        baseline = load_ontology(version=latest, directory=directory)
        report = diff_releases(baseline, data)
        actual = next(i for i in range(3) if previous[i] != candidate[i])
        if actual > ("major", "minor", "patch").index(report["minimum_bump"]):
            raise ValueError(f"Requires a {report['minimum_bump']} version bump")
        if any(set(entry.get("retired", ())).intersection(data["concepts"])
               for entry in entries.values()):
            raise ValueError("Retired concept IDs cannot be reused")
        for pair in report["changes"]["concepts"]["modified"].values():
            if pair["before"]["kind"] != pair["after"]["kind"]:
                raise ValueError("Concept kind is immutable. Allocate a new ID")
        snapshot = directory / f"{version}.json"
        # An interrupted manifest write may leave an unregistered snapshot.
        # Retrying the exact release is safe. Never overwrite different bytes.
        if snapshot.exists() and load_release(snapshot).digest != report["to_digest"]:
            raise FileExistsError(snapshot)
        entries[version] = {
            "digest": report["to_digest"], "base": latest,
            "retired": report["changes"]["concepts"]["removed"],
            "minimum_bump": report["minimum_bump"],
        }
        _record(manifest, "publish", version, note)
        if not snapshot.exists():
            _write(snapshot, data)
    return report


def activate(version, note, *, rollback=False, directory=REGISTRY):
    directory = Path(directory)
    with _edit(directory, note) as manifest:
        load_release(version=version, directory=directory)
        current = manifest["active"]
        if version == current:
            raise ValueError("Release already active")
        if rollback != (_number(version) < _number(current)):
            raise ValueError("Use rollback for older releases and activate for newer ones")
        _record(manifest, "rollback" if rollback else "activate", version, note)
        manifest["active"] = version
    return {"previous_active": current, "active": version}
