"""Semantic release comparison and offline product replay."""

from dataclasses import asdict

from .compiler import compile_release


def _delta(before, after):
    return {
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "modified": {
            key: {"before": before[key], "after": after[key]}
            for key in sorted(before.keys() & after.keys()) if before[key] != after[key]
        },
    }


def _records(records):
    return {key: {k: sorted(v) if isinstance(v, list) else v for k, v in record.items()}
            for key, record in records.items()}


def _rules(release):
    return {f"{category}.{attr}": asdict(rule)
            for category, policy in release.policies.items()
            for attr, rule in policy.rules.items()}


def _links(release):
    return {f"{a}.{b}": True for a, policy in release.policies.items()
            for b in policy.shares_features_with if a < b}


def diff_releases(before, after):
    """Compare IDs, effective inherited policies and normalized lookup behavior."""
    old, new = compile_release(before), compile_release(after)
    changes = {
        "concepts": _delta(_records(before["concepts"]), _records(after["concepts"])),
        "terms": _delta(_records(before["terms"]), _records(after["terms"])),
        "targets": _delta(old.targets, new.targets),
        "phrases": _delta(old.phrases.owners, new.phrases.owners),
        "category_phrases": _delta(old.category_phrases.owners, new.category_phrases.owners),
        "rules": _delta(_rules(old), _rules(new)),
        "relationships": _delta(_links(old), _links(new)),
        "schema": _delta({k: before.get(k) for k in ("profile", "schema_version", "category_root")},
                         {k: after.get(k) for k in ("profile", "schema_version", "category_root")}),
    }
    breaking = []
    for group, delta in changes.items():
        breaking.extend(f"{group}: removed {key}" for key in delta["removed"])
        for key, pair in delta["modified"].items():
            if group == "concepts":
                if all(pair["before"][f] == pair["after"][f] for f in ("kind", "parent")):
                    continue
            if group == "terms" and pair["before"]["target"] == pair["after"]["target"]:
                continue
            breaking.append(f"{group}: changed {key}")
    for key in changes["rules"]["added"]:
        if key.split(".")[0] in old.policies and _mode(new, key) != "allowed":
            breaking.append(f"rules: new constraint {key}")
    additive = any(delta["added"] for delta in changes.values())
    if changes["terms"]["modified"] or changes["concepts"]["added"]:
        additive = True
    return {
        "from": old.release, "to": new.release, "from_digest": old.digest,
        "to_digest": new.digest, "changes": changes, "breaking": breaking,
        "minimum_bump": "major" if breaking else "minor" if additive else "patch",
    }


def _mode(release, key):
    category, attr = key.split(".")
    return release.policies[category].rules[attr].mode


def affected_products(before, after, products):
    """Stream differences for supplied product rows without indexing or mutating products."""
    from ..ontology_engine import ConceptLayer, LexicalLayer
    from .resolver import ContextResolver

    def evaluator(release):
        resolver = ContextResolver(release)
        lexical = LexicalLayer(definitions=release)
        graph = ConceptLayer(definitions=release)

        def evaluate(row):
            features, terms, result = resolver.resolve(row, lexical)
            category = result["category"]
            return {
                "features": features, "terms": terms, "category": category,
                "decisions": result["decisions"],
                "paths": {key: graph.get_concept_path(key)
                          for key in [category["id"], *features.values()] if key},
            }
        return evaluate

    previous, candidate = evaluator(before), evaluator(after)
    for row in products:
        product_id = row["product_id"]
        left, right = previous(row), candidate(row)
        changed = [key for key in left if left[key] != right[key]]
        if changed:
            yield {"product_id": product_id, "changed": changed}
