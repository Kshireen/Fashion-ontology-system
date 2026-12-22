"""Conservative review groups for release-scoped lexical discoveries."""

from collections import Counter
from math import hypot, isfinite

from .discovery import HEADS


DEFAULT_THRESHOLD = 0.75
MAX_CANDIDATES = 500
WEIGHTS = {"semantic": 0.80, "wording": 0.10, "context": 0.10}


def _context(candidate, release):
    """Share mass with the immediate product family, excluding the generic root."""
    counts = Counter()
    for key, n in candidate["category_products"].items():
        policy = release.policies.get(key)
        if not policy or not policy.parent:
            continue
        counts[key] += n
        if release.policies[policy.parent].parent:
            counts[policy.parent] += n
    length = hypot(*counts.values())
    return {key: n / length for key, n in counts.items()}


def _compare(left, right, semantic):
    a, words_a, head_a, ctx_a = left
    b, words_b, head_b, ctx_b = right
    if not isfinite(semantic) or not -1.001 <= semantic <= 1.001:
        raise ValueError("Expected finite cosine similarities")
    semantic = max(-1.0, min(1.0, semantic))
    wording = len(words_a & words_b) / len(words_a | words_b)
    context = None
    if ctx_a and ctx_b:
        context = sum(value * ctx_b.get(key, 0) for key, value in ctx_a.items())

    reason = None
    if head_a != head_b:
        reason = "different_attribute_heads"
    elif context == 0:
        reason = "disjoint_categories"
    elif semantic < 0.70:
        reason = "weak_semantic_similarity"
    elif not head_a and (words_a < words_b or words_b < words_a) and min(len(words_a), len(words_b)) == 1:
        reason = "possible_fragment"

    score = (WEIGHTS["semantic"] * semantic + WEIGHTS["wording"] * wording
             + WEIGHTS["context"] * (context if context is not None else 0.5))
    return {
        "phrases": [a, b], "semantic": round(semantic, 5), "wording": round(wording, 5),
        "context": None if context is None else round(context, 5),
        "score": round(score, 5), "blocked_by": reason,
    }


def _profile(candidate, release):
    phrase = candidate["phrase"]
    tokens = phrase.split("_")
    head = tokens[-1] if tokens[-1] in HEADS else None
    words = set(tokens[:-1] if head and len(tokens) > 1 else tokens)
    return phrase, words, head, _context(candidate, release)


def _groups(size, edges):
    """Merge strongest pairs first, requiring every cross-pair to qualify."""
    compatible = [0] * size
    groups = {i: {i} for i in range(size)}
    owner = list(range(size))
    for _, i, j in edges:
        compatible[i] |= 1 << j
        compatible[j] |= 1 << i
    for _, i, j in sorted(edges):
        a, b = owner[i], owner[j]
        if a == b:
            continue
        if len(groups[a]) < len(groups[b]):
            a, b = b, a
        if any(not (compatible[a] & (1 << k)) for k in groups[b]):
            continue
        compatible[a] &= compatible[b]
        for k in groups[b]:
            owner[k] = a
        groups[a].update(groups.pop(b))
    return [sorted(group) for group in groups.values()]


def cluster(report, release, encoder, threshold=DEFAULT_THRESHOLD):
    if report["ontology_digest"] != release.digest or report["ontology_version"] != release.release:
        raise ValueError("Candidate evidence belongs to another release")
    if not 0 <= threshold <= 1:
        raise ValueError("threshold must be between 0 and 1")
    rows = sorted(report["candidates"], key=lambda row: row["phrase"])
    if len(rows) > MAX_CANDIDATES:
        raise ValueError(f"Limit clustering to {MAX_CANDIDATES} candidates")
    profiles = [_profile(row, release) for row in rows]
    matrix, unsupported = encoder.similarities([p[0] for p in profiles])

    def compare(i, j):
        return _compare(profiles[i], profiles[j], float(matrix[i][j]))

    edges, nearest = [], {}
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            if i in unsupported or j in unsupported:
                continue
            pair = compare(i, j)
            for k in (i, j):
                if k not in nearest or pair["score"] > nearest[k]["score"]:
                    nearest[k] = pair
            if not pair["blocked_by"] and pair["score"] >= threshold:
                edges.append((-pair["score"], i, j))

    clusters, ungrouped = [], []
    for members in _groups(len(rows), edges):
        if len(members) == 1:
            i = members[0]
            pair = nearest.get(i)
            if i in unsupported:
                reason = "unsupported_tokens"
            elif pair is None:
                reason = "no_comparison"
            elif pair["blocked_by"]:
                reason = pair["blocked_by"]
            elif pair["score"] < threshold:
                reason = "below_threshold"
            else:
                reason = "incomplete_group_support"
            ungrouped.append({"candidate": rows[i], "nearest": pair, "reason": reason})
            continue
        # Favor well-supported phrases and keep ties independent of ingestion order.
        rep = min(members, key=lambda i: (-rows[i]["products"], -rows[i]["retailers"], i))
        weakest = min((compare(i, j) for i in members for j in members if i < j),
                      key=lambda pair: pair["score"])
        clusters.append({
            "representative": rows[rep]["phrase"],
            "members": [rows[i] for i in members],
            "comparisons": [compare(rep, i) for i in members if i != rep],
            "weakest_pair": weakest,
        })
    return {
        "ontology_version": release.release, "ontology_digest": release.digest,
        "algorithm": "candidate_similarity_v1", "model": encoder.model_id,
        "threshold": threshold, "weights": dict(WEIGHTS), "min_products": report["min_products"],
        "candidate_count": len(rows), "clusters": clusters, "ungrouped": ungrouped,
    }
