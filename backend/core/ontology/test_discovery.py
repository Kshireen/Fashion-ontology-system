import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from core.ontology.cli import _products
from core.ontology.discovery import discover
from core.ontology.evidence import EvidenceStore
from core.ontology.loader import load_release


class DiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.release = load_release(version="0.4.0")

    def test_all_seed_names_are_excluded(self):
        for phrase in (*self.release.phrases.owners, *self.release.category_phrases.owners):
            with self.subTest(phrase=phrase):
                self.assertFalse(discover({"product_name": phrase.replace("_", " ")}, self.release))

    def test_known_head_and_unknown_modifier(self):
        row = {"product_name": "Balletcore lantern-sleeves, cotton shirt"}
        terms = {o["phrase"] for o in discover(row, self.release)}
        self.assertIn("lantern_sleeve", terms)
        self.assertIn("balletcore", terms)
        self.assertFalse(terms.intersection({"sleeves", "cotton", "shirt"}))

    def test_noise_and_record_identifiers(self):
        row = dict(product_name="Cloud House SS2026 Navy shirt, size XL, 100% cotton",
                   description="Contact team@example.com https://example.org/deal",
                   brand="Cloud House", retailer_name="Style Market", sku="Cloud-Dusk",
                   meta_info="Style Market, Cloud-Dusk, free shipping")
        self.assertEqual(discover(row, self.release), [])

    def test_field_boundaries_and_normalization(self):
        row = dict(product_name="Balletcore BALLETCORE", description="ＢＡＬＬＥＴＣＯＲＥ",
                   category_name="Coquette", meta_info="कशीदा, sparkle")
        counts = {(o["field"], o["phrase"]): o["occurrences"] for o in discover(row, self.release)}
        self.assertEqual(counts, {("product_name", "balletcore"): 2,
                                  ("description", "balletcore"): 1,
                                  ("category_name", "coquette"): 1,
                                  ("meta_info", "कशीदा"): 1,
                                  ("meta_info", "sparkle"): 1})


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "demo.sqlite3"
        self.store = EvidenceStore(self.path, load_release(version="0.4.0"))
        self.a = dict(product_id="private-id", channel_id="A", retailer_name="Store A",
                      product_name="Balletcore dress", description="Balletcore balletcore")
        self.b = dict(product_Id="private-id", channel_Id="B", retailer_name="Store B",
                      product_name="Balletcore skirt")

    def test_occurrences_do_not_inflate_support(self):
        self.store.ingest([self.a, self.a])
        self.assertEqual(self.store.report()["candidates"], [])
        self.store.ingest([self.b])
        self.assertEqual(self.store.report()["candidates"], [{
            "phrase": "balletcore", "products": 2, "retailers": 2, "occurrences": 4,
            "category_products": {"dress": 1, "skirt": 1},
            "field_occurrences": {"description": 2, "product_name": 2},
        }])
        with closing(sqlite3.connect(self.path)) as db:
            stored = repr(db.execute("SELECT * FROM observations").fetchall())
        for token in ("private-id", "Store A", "Balletcore dress"):
            self.assertNotIn(token, stored)

    def test_replacement_and_batch_rollback(self):
        self.store.ingest([self.a, self.b])
        replacement = dict(self.a, product_name="Cotton shirt", description="")
        with self.assertRaises(ValueError):
            self.store.ingest([replacement, {}])
        self.assertEqual(len(self.store.report()["candidates"]), 1)
        self.store.ingest([replacement])
        self.assertEqual(self.store.report()["candidates"], [])
        self.assertEqual(self.store.report(1)["candidates"][0]["products"], 1)

    def test_release_isolation_and_newly_known_terms(self):
        row = dict(product_id=0, product_name="Cotton shirt")
        previous = EvidenceStore(self.path, load_release(version="0.3.0"))
        previous.ingest([row])
        self.store.ingest([row])
        self.assertEqual(previous.report(1)["candidates"][0]["phrase"], "cotton")
        self.assertEqual(self.store.report(1)["candidates"], [])

    def test_tied_compound_ranks_ahead_of_its_modifier(self):
        self.store.ingest([dict(product_id=i, product_name="Lantern sleeve shirt")
                           for i in range(2)])
        report = self.store.report(limit=1)
        self.assertEqual(report["candidates"][0]["phrase"], "lantern_sleeve")

    def test_csv_jsonl_and_stable_ranking(self):
        csv = self.path.with_suffix(".csv")
        csv.write_text("product_Id,product_name\n01,Balletcore dress\n02,Coquette dress\n",
                       encoding="utf-8-sig")
        lines = self.path.with_suffix(".jsonl")
        lines.write_text(json.dumps(dict(product_id="03", product_name="Coquette skirt")))
        self.assertEqual(self.store.ingest(_products(csv)), 2)
        self.assertEqual(self.store.report(1, 1)["candidates"][0]["phrase"], "balletcore")
        self.store.ingest(_products(lines))
        self.assertEqual(self.store.report(1, 1)["candidates"][0]["phrase"], "coquette")
        for args in [(0, 10), (1, 0), (1, 1001)]:
            with self.assertRaises(ValueError):
                self.store.report(*args)
