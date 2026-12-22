"""Run with python -m core.ontology.cli from the backend directory."""

import argparse
import csv
import json
import sqlite3
from pathlib import Path

from .changes import affected_products, diff_releases
from .clustering import DEFAULT_THRESHOLD, MAX_CANDIDATES, cluster
from .embeddings import MiniLM
from .evidence import EvidenceStore
from .loader import REGISTRY, load_ontology, load_release, read_manifest
from .proposals import propose
from .registry import activate, publish


def _products(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix.lower() == ".csv":
            yield from csv.DictReader(stream, strict=True)
        elif path.suffix.lower() == ".jsonl":
            for line in stream:
                if line.strip():
                    yield json.loads(line)
        else:
            raise ValueError("Expected a .csv or .jsonl product file")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=REGISTRY)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("history")
    commands.add_parser("verify")
    for name in ("discover", "candidates", "clusters", "proposals"):
        cmd = commands.add_parser(name)
        cmd.add_argument("--store", type=Path, required=True, help="Dedicated catalog .sqlite3 file")
        cmd.add_argument("--version", help="Registered release, defaults to active")
        if name == "discover":
            cmd.add_argument("products", type=Path)
        else:
            cmd.add_argument("--min-products", type=int, default=2)
            cmd.add_argument("--limit", type=int, default=50)
            if name in ("clusters", "proposals"):
                cmd.add_argument("--model-dir", type=Path, required=True)
                cmd.add_argument("--threshold", type=float, default=DEFAULT_THRESHOLD)
    for name in ("diff", "impact"):
        cmd = commands.add_parser(name)
        cmd.add_argument("before")
        cmd.add_argument("after", help="registered version or draft .json path")
        if name == "impact":
            cmd.add_argument("products", type=Path, help="JSON Lines, one product per line")
    for name in ("publish", "activate", "rollback"):
        cmd = commands.add_parser(name)
        cmd.add_argument("target", help="draft path for publish, otherwise registered version")
        cmd.add_argument("--note", required=True)
    args = parser.parse_args()
    root = args.directory
    try:
        if args.action in ("discover", "candidates", "clusters", "proposals"):
            if args.store.suffix.lower() != ".sqlite3":
                raise ValueError("Use a dedicated .sqlite3 file for discovery")
            release = load_release(version=args.version, directory=root)
            store = EvidenceStore(args.store, release)
            if args.action == "discover":
                count = store.ingest(_products(args.products))
                result = {"rows_processed": count, "ontology_version": release.release,
                          "ontology_digest": release.digest}
            else:
                if not args.store.is_file():
                    raise ValueError("Run discover first to create the catalog store")
                if args.action in ("clusters", "proposals") and args.limit > MAX_CANDIDATES:
                    raise ValueError(f"Clustering limit cannot exceed {MAX_CANDIDATES}")
                result = store.report(args.min_products, args.limit, include_labels=args.action == "proposals")
                if args.action in ("clusters", "proposals"):
                    result = cluster(result, release, MiniLM(args.model_dir), args.threshold)
                    if args.action == "proposals":
                        data = load_ontology(version=release.release, directory=root)
                        entries = read_manifest(root)["releases"]
                        retired = {key for entry in entries.values() for key in entry.get("retired", [])}
                        result = propose(data, result, retired=retired)
                    result["limit"] = args.limit
        elif args.action == "history":
            result = read_manifest(root)
        elif args.action == "verify":
            result = {v: load_release(version=v, directory=root).digest
                      for v in read_manifest(root)["releases"]}
        elif args.action == "publish":
            result = publish(args.target, args.note, directory=root)
        elif args.action in ("activate", "rollback"):
            result = activate(args.target, args.note, rollback=args.action == "rollback", directory=root)
        else:
            load = load_release if args.action == "impact" else load_ontology
            before = load(version=args.before, directory=root)
            after = (load(args.after) if args.after.endswith(".json")
                     else load(version=args.after, directory=root))
            if args.action == "impact":
                with args.products.open(encoding="utf-8") as stream:
                    rows = (json.loads(line) for line in stream if line.strip())
                    for item in affected_products(before, after, rows):
                        print(json.dumps(item))
                return
            result = diff_releases(before, after)
        print(json.dumps(result, indent=2))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
