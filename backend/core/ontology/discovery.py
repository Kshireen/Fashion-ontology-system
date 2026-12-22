"""Generate lexical candidates against a pinned release without editing it."""

import re
from collections import Counter

from .compiler import normalize


FIELDS = ("product_name", "category_name", "description", "meta_info")
STOP = frozenset("""
a an the and or of in on to for with without from by as is this that it its our your
at has have can be are made featuring features comes includes designed crafted wear
women woman womens men man mens ladies girls boys kids unisex baby adult youth
new latest premium quality stylish trendy fashion fashionable collection beautiful
perfect comfortable comfort soft lightweight best sale offer price discount off free
shipping delivery returns available limited edition pack set pair pcs piece pieces
product item model brand code sku size sizes small medium large extra one plus
contact customer service email phone call visit shop now ultra super best buy care
nan null none missing unknown standard original online price percent only
xs xxs xl xxl xxxl cm mm inch inches wash machine hand dry clean only imported
color colour colors colours material fabric design style pattern details detail
de la el le les des en con et pour para una un
""".split())

# These heads carry meaning when an unfamiliar modifier precedes a known token.
HEADS = frozenset("""
sleeve collar neckline neck hem leg waist fit cut silhouette toe heel strap print
""".split())
NOISE = re.compile(r"(?i)(?:https?://|www\.)\S+|\S+@\S+|<[^>]*>")
BOUNDARY = re.compile(r"[,;.!?\n\r|:/()\[\]{}]+")


def _phrases(segment, release, excluded):
    words = normalize(segment).split("_")
    known = set()
    for index in (release.phrases, release.category_phrases):
        for _, start, end in index.matches(segment):
            known.update(range(start, end))
    for field in excluded:
        parts = field.split("_")
        for i, word in enumerate(words):
            if word == parts[0] and words[i:i + len(parts)] == parts:
                known.update(range(i, i + len(parts)))

    pending = []
    for pos, word in enumerate(words + [""]):
        head = word.rstrip("s") if word.rstrip("s") in HEADS else None
        if word in STOP or len(word) < 2 or len(word) > 48:
            pending.clear()
            continue
        if head and pending:
            for width in range(1, min(len(pending), 2) + 1):
                yield "_".join(pending[-width:] + [head])
            pending.clear()
        elif pos in known or head or any(c.isdigit() for c in word):
            pending.clear()
        else:
            if word in pending:
                pending.clear()
            pending = pending[-2:] + [word]
            # Keep single terms as well as phrases so recurring vocabulary can
            # surface across different neighboring words.
            for width in range(1, min(len(pending), 3) + 1):
                yield "_".join(pending[-width:])


def discover(product, release):
    """Return field-level counts. Never include source text or product IDs."""
    excluded = set()
    for field in ("brand", "retailer_name", "sku", "product_id", "product_Id"):
        value = normalize(str(product.get(field) or ""))
        if value:
            excluded.add(value)
    counts = Counter()
    for field in FIELDS:
        text = product.get(field)
        if not isinstance(text, str):
            continue
        for segment in BOUNDARY.split(NOISE.sub("|", text)):
            if not segment.strip():
                continue
            for phrase in _phrases(segment, release, excluded):
                if phrase not in release.phrases.owners and phrase not in release.category_phrases.owners:
                    counts[phrase, field] += 1
    return [
        {"phrase": phrase, "field": field, "occurrences": count}
        for (phrase, field), count in sorted(counts.items())
    ]
