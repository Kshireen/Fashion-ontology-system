"""Local, release-scoped evidence for offline catalog discovery."""

import hashlib
import json
import sqlite3
from contextlib import closing

from .compiler import normalize
from .discovery import discover
from .resolver import ContextResolver


def _key(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


def _identity(row):
    product = row.get("product_id", row.get("product_Id"))
    if type(product) not in (str, int) or not str(product).strip():
        raise ValueError("Each row needs a nonempty product_id or product_Id")
    retailer = str(row.get("retailer_name") or "").strip().casefold()
    channel = str(row.get("channel_id", row.get("channel_Id", ""))).strip()
    return _key(channel or retailer, str(product).strip()), _key(retailer) if retailer else None


class EvidenceStore:
    """One trusted operator and catalog per SQLite file. No web-facing state."""

    def __init__(self, path, release):
        self.path = path
        self.release = release
        self.resolver = ContextResolver(release)

    def _rows(self, product):
        if not isinstance(product, dict):
            raise ValueError("Expected a product object")
        item, retailer = _identity(product)
        category = self.resolver.resolve_category(product)
        context = category["id"] or category["status"]
        observations = discover(product, self.release)
        label = normalize(str(product.get("category_name") or ""))
        return item, [
            (self.release.digest, item, o["phrase"], o["field"], o["occurrences"], context, retailer,
             int(o["field"] == "category_name" and o["phrase"] == label))
            for o in observations
        ]

    def ingest(self, products):
        """Refresh each input identity atomically. An empty result clears stale evidence."""
        count = 0
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS observations (
                digest TEXT NOT NULL, item TEXT NOT NULL, phrase TEXT NOT NULL,
                field TEXT NOT NULL, occurrences INTEGER NOT NULL, category TEXT NOT NULL,
                retailer TEXT, exact_label INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (digest, item, phrase, field)
            ) WITHOUT ROWID""")
            if not _has_labels(db):
                db.execute("ALTER TABLE observations ADD COLUMN exact_label INTEGER NOT NULL DEFAULT 0")
            db.execute("""CREATE INDEX IF NOT EXISTS by_phrase
                          ON observations(digest, phrase, item)""")
            for product in products:
                item, rows = self._rows(product)
                db.execute("DELETE FROM observations WHERE digest=? AND item=?",
                           (self.release.digest, item))
                db.executemany("INSERT INTO observations VALUES (?,?,?,?,?,?,?,?)", rows)
                count += 1
        return count

    def report(self, min_products=2, limit=50, *, include_labels=False):
        if min_products < 1 or not 1 <= limit <= 1000:
            raise ValueError("min_products must be positive and limit must be 1 to 1000")
        digest = self.release.digest
        candidates = []
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("BEGIN")
            labels = include_labels and _has_labels(db)
            ranked = db.execute("""
                SELECT phrase, COUNT(DISTINCT item) AS products, SUM(occurrences),
                       COUNT(DISTINCT retailer) AS retailers
                FROM observations WHERE digest=? GROUP BY phrase
                HAVING COUNT(DISTINCT item) >= ?
                ORDER BY products DESC, retailers DESC,
                         (instr(phrase, '_') > 0) DESC, phrase LIMIT ?
            """, (digest, min_products, limit))
            for phrase, products, occurrences, retailers in ranked:
                fields = dict(db.execute("""
                    SELECT field, SUM(occurrences) FROM observations
                    WHERE digest=? AND phrase=? GROUP BY field ORDER BY field
                """, (digest, phrase)))
                categories = dict(db.execute("""
                    SELECT category, COUNT(DISTINCT item) FROM observations
                    WHERE digest=? AND phrase=? GROUP BY category ORDER BY category
                """, (digest, phrase)))
                candidates.append(dict(
                    phrase=phrase, products=products, retailers=retailers,
                    occurrences=occurrences, field_occurrences=fields,
                    category_products=categories,
                ))
                if include_labels:
                    candidates[-1]["exact_label_products"] = db.execute("""
                        SELECT COUNT(*) FROM observations
                        WHERE digest=? AND phrase=? AND exact_label=1
                    """, (digest, phrase)).fetchone()[0] if labels else 0
        return {"ontology_version": self.release.release, "ontology_digest": digest,
                "min_products": min_products, "candidates": candidates}


def _has_labels(db):
    return any(row[1] == "exact_label" for row in db.execute("PRAGMA table_info(observations)"))
