"""Generate review-only, additive ontology changes from a pinned cluster report."""

import re
from copy import deepcopy

from .changes import diff_releases
from .compiler import compile_release, content_digest


# Restrict automatic placement to heads with a specific interpretation in the
# seed. A reviewer's job includes checking that interpretation against products.
HEAD_ATTRIBUTES = {
    "sleeve": "sleeve_shape", "collar": "collar", "neckline": "neckline",
    "neck": "neckline", "toe": "toe_shape", "leg": "leg_shape",
    "strap": "strap_type", "print": "pattern", "fit": "fit",
}
GENERIC = {"shaped", "length", "style", "type", "detail", "cut", "size"}
RATIONALE = {
    "new_category": "Repeated full retailer label with a single resolved parent category.",
    "new_alias": "Removing 'shaped' yields an existing term under the applicable attribute.",
    "new_attribute_value": "Observed modifier and fashion head with an applicable attribute.",
}


class _Defer(Exception):
    """An expected evidence gap, not a failure of the whole run."""


def _node(kind, key, parent):
    return dict(kind=kind, label=key.replace("_", " ").title(), parent=parent, lexical_mappings=[])


def _draft(rows, release, minimum):
    names = sorted(row["phrase"] for row in rows)
    if any(row["products"] < minimum for row in rows):
        raise _Defer("insufficient_products")
    if any(not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", p) for p in names):
        raise _Defer("needs_canonical_id")
    if any(p in release.phrases.owners or p in release.category_phrases.owners for p in names):
        raise _Defer("already_known")
    categories = sorted({key for row in rows for key in row["category_products"]})
    if not categories or any(key not in release.policies for key in categories):
        raise _Defer("unresolved_category")

    if any("category_name" in row["field_occurrences"] for row in rows):
        if len(rows) != 1 or len(categories) != 1:
            raise _Defer("ambiguous_category_placement")
        if rows[0].get("exact_label_products", 0) < minimum:
            raise _Defer("insufficient_exact_labels")
        key = names[0]
        if key in release.targets:
            raise _Defer("identifier_collision")
        return "new_category", {"concepts": {key: _node("category", key, categories[0])}}, categories

    # Prefer the shortest observed form. Similarity alone cannot establish an alias.
    canonical = min(names, key=lambda p: (p.count("_"), len(p), p))
    parts = canonical.split("_")
    head = parts[-1]
    if len(parts) < 2 or head not in HEAD_ATTRIBUTES:
        raise _Defer("no_attribute_anchor")
    modifier = parts[0]
    if modifier in GENERIC or any(
        name.split("_")[-1] != head or modifier not in name.split("_")[:-1] for name in names
    ):
        raise _Defer("ambiguous_modifiers")
    attribute = HEAD_ATTRIBUTES[head]
    if any(not (rule := release.policies[c].rules.get(attribute)) or rule.mode == "forbidden"
           for c in categories):
        raise _Defer("attribute_not_applicable")

    # Preserve descriptive modifiers for review rather than collapsing their meaning.
    base = f"{modifier}_{head}"
    variant = f"{modifier}_shaped_{head}"
    owner = release.phrases.owners.get(base)
    if owner:
        target = release.terms[owner]["target"]
        if release.concepts[target]["parent"] != attribute or names != [variant]:
            raise _Defer("existing_target_needs_review")
        return "new_alias", {"extend_aliases": {owner: names}}, categories
    if canonical != base:
        raise _Defer("missing_base_phrase")
    if head == "sleeve" and modifier in {"elbow", "wrist", "quarter", "three", "half", "full"}:
        raise _Defer("ambiguous_sleeve_length")
    target = f"{attribute}_{modifier}"
    if target in release.targets or canonical in release.targets:
        raise _Defer("identifier_collision")
    return "new_attribute_value", {
        "concepts": {target: _node("value", modifier, attribute)},
        "terms": {canonical: {
            "target": target, "aliases": [variant] if variant in names else [],
            "languages": ["und"],
        }},
    }, categories


def _preview(data, patch):
    candidate = deepcopy(data)
    for section in ("concepts", "terms"):
        for key, record in patch.get(section, {}).items():
            if key in candidate[section]:
                raise _Defer("identifier_collision")
            candidate[section][key] = record
    for term, aliases in patch.get("extend_aliases", {}).items():
        candidate["terms"][term]["aliases"].extend(aliases)
    try:
        delta = diff_releases(data, candidate)
    except ValueError as exc:
        raise _Defer("invalid_candidate") from exc
    if delta["breaking"]:
        raise _Defer("breaking_change")
    return {"compiled": True, "minimum_bump": delta["minimum_bump"],
            "preview_digest": delta["to_digest"]}


def propose(data, report, *, retired=()):
    release = compile_release(data)
    if (report["ontology_digest"], report["ontology_version"]) != (release.digest, release.release):
        raise ValueError("Cluster report and base ontology disagree")
    minimum = max(2, report["min_products"])
    proposals, deferred = [], []
    seen = set()

    def defer(rows, reason):
        deferred.append({"phrases": sorted(row["phrase"] for row in rows), "reason": reason})

    def consider(rows, weakest=None):
        rows = sorted(rows, key=lambda row: row["phrase"])
        try:
            kind, patch, categories = _draft(rows, release, minimum)
            if set(patch.get("concepts", {})).intersection(retired):
                raise _Defer("retired_identifier")
            validation = _preview(data, patch)
        except _Defer as exc:
            defer(rows, str(exc))
            return
        identity = content_digest({"base": release.digest, "patch": patch})
        if identity not in seen:
            seen.add(identity)
            proposals.append({
                "proposal_id": identity, "status": "pending_review", "type": kind,
                "rationale": RATIONALE[kind],
                "base_digest": release.digest, "patch": patch, "validation": validation,
                "observed_categories": categories, "evidence": rows, "weakest_pair": weakest,
            })

    for group in report["clusters"]:
        # Discovery also emits nested fragments such as "shaped sleeve".
        rows = []
        for row in group["members"]:
            if row["phrase"].split("_")[0] in GENERIC:
                defer([row], "generic_fragment")
            else:
                rows.append(row)
        if rows:
            consider(rows, group["weakest_pair"] if len(rows) > 1 else None)
    for item in report["ungrouped"]:
        row = item["candidate"]
        if item["reason"] == "unsupported_tokens":
            defer([row], item["reason"])
        else:
            consider([row])

    # Independent neck and neckline candidates can suggest the same ID.
    ids = {}
    for item in proposals:
        for key in item["patch"].get("concepts", {}):
            ids[key] = ids.get(key, 0) + 1
    unique = []
    for item in proposals:
        if any(ids[key] > 1 for key in item["patch"].get("concepts", {})):
            defer(item["evidence"], "competing_identifier")
        else:
            unique.append(item)

    return {
        "ontology_version": release.release, "ontology_digest": release.digest,
        "policy": "review_only_v1", "model": report["model"], "algorithm": report["algorithm"],
        "threshold": report["threshold"], "min_products": minimum,
        "candidate_count": report["candidate_count"],
        "proposals": sorted(unique, key=lambda p: p["proposal_id"]),
        "deferred": sorted(deferred, key=lambda d: d["phrases"]),
    }
