import json
import os
import sqlite3
import unittest
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from core.ontology.clustering import cluster
from core.ontology.embeddings import MiniLM
from core.ontology.evidence import EvidenceStore
from core.ontology.loader import load_ontology, load_release
from core.ontology.proposals import propose
from core.ontology_engine import MultimodalFeatureExtractor


class ProposalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.release = load_release(version="0.4.0")
        cls.data = load_ontology(version="0.4.0")

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "catalog.sqlite3"
        self.store = EvidenceStore(self.path, self.release)

    def report(self, *names):
        return {
            "ontology_digest": self.release.digest, "ontology_version": self.release.release,
            "algorithm": "fixture", "model": "fixture", "min_products": 2,
            "candidate_count": len(names), "threshold": .75, "clusters": [],
            "ungrouped": [
                {"reason": "no_comparison", "candidate": {
                    "phrase": name, "products": 2, "category_products": {"shirt": 2},
                    "field_occurrences": {"product_name": 2},
                }} for name in names
            ],
        }

    def test_group_preview_and_determinism(self):
        report = self.report("voluminous_lantern_sleeve", "lantern_sleeve", "lantern_shaped_sleeve")
        members = [u["candidate"] for u in report["ungrouped"]]
        report["clusters"] = [{"members": members, "weakest_pair": {"score": .81}}]
        report["ungrouped"] = []
        original = deepcopy(self.data)
        result = propose(self.data, report)
        members.reverse()
        self.assertEqual(result, propose(self.data, report))
        self.assertEqual(self.data, original)
        proposal, = result["proposals"]
        self.assertEqual(proposal["status"], "pending_review")
        self.assertEqual(proposal["validation"]["minimum_bump"], "minor")
        self.assertEqual(proposal["patch"]["terms"]["lantern_sleeve"]["aliases"],
                         ["lantern_shaped_sleeve"])
        for section, additions in proposal["patch"].items():
            original[section].update(additions)
        draft = self.path.with_suffix(".json")
        draft.write_text(json.dumps(original))
        item = MultimodalFeatureExtractor(ontology_path=draft).extract_features(
            {"product_id": "P", "product_name": "Lantern shaped sleeve blouse"})
        self.assertEqual(item.features["sleeve_shape"], "sleeve_shape_lantern")
        self.assertEqual(item.resolution["ontology_digest"], proposal["validation"]["preview_digest"])
        self.assertNotIn("sleeve_shape_lantern", self.release.concepts)

    def test_alias_only_and_no_meaning_change(self):
        result = propose(self.data, self.report("balloon_shaped_sleeve"))
        self.assertEqual(result["proposals"][0]["patch"],
                         {"extend_aliases": {"balloon_sleeve": ["balloon_shaped_sleeve"]}})
        self.assertNotIn("balloon_shaped_sleeve", self.data["terms"]["balloon_sleeve"]["aliases"])

    def test_abstention_and_retirement(self):
        report = self.report("lantern_sleeve", "elbow_sleeve", "trumpet_sleeve", "balletcore",
                             "rainproof", "bell_sleeve", "tulip_sleeve", "wing_sleeve")
        items = report["ungrouped"]
        items[2]["candidate"]["category_products"] = {"sneakers": 2}
        items[4]["reason"] = "unsupported_tokens"
        items[6]["candidate"]["products"] = 1
        items[7]["candidate"]["category_products"] = {"conflict": 2}
        result = propose(self.data, report, retired={"sleeve_shape_lantern"})
        self.assertFalse(result["proposals"])
        self.assertEqual({d["reason"] for d in result["deferred"]}, {
            "retired_identifier", "ambiguous_sleeve_length", "attribute_not_applicable",
            "no_attribute_anchor", "unsupported_tokens", "already_known", "insufficient_products",
            "unresolved_category",
        })

    def test_competing_ids_are_deferred(self):
        result = propose(self.data, self.report("keyhole_neck", "keyhole_neckline"))
        self.assertFalse(result["proposals"])
        self.assertEqual([d["reason"] for d in result["deferred"]], ["competing_identifier"] * 2)

    def test_stale_digest(self):
        report = self.report("lantern_sleeve")
        report["ontology_digest"] = "other"
        with self.assertRaisesRegex(ValueError, "disagree"):
            propose(self.data, report)

    def test_exact_labels_only_and_old_store_migration(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("""CREATE TABLE observations (
                digest TEXT, item TEXT, phrase TEXT, field TEXT, occurrences INTEGER,
                category TEXT, retailer TEXT, PRIMARY KEY (digest, item, phrase, field))""")
            db.execute("INSERT INTO observations VALUES (?,?,?,?,?,?,?)",
                       (self.release.digest, "old", "windbreaker", "category_name", 3, "jacket", None))
            db.commit()
        self.assertEqual(self.store.report(1, include_labels=True)["candidates"][0]["exact_label_products"], 0)
        rows = [dict(product_id=i, product_name="Jacket", category_name="Windbreaker")
                for i in range(2)]
        self.store.ingest(rows + rows)
        evidence = self.store.report(include_labels=True)["candidates"][0]
        self.assertEqual(evidence["exact_label_products"], 2)
        report = self.report("windbreaker")
        report["ungrouped"][0]["candidate"] = evidence
        proposal, = propose(self.data, report)["proposals"]
        self.assertEqual(proposal["patch"]["concepts"]["windbreaker"]["parent"], "jacket")
        self.store.ingest([dict(rows[1], category_name="Windbreaker jacket")])
        report["ungrouped"][0]["candidate"] = self.store.report(include_labels=True)["candidates"][0]
        self.assertEqual(propose(self.data, report)["deferred"][0]["reason"], "insufficient_exact_labels")

    @unittest.skipUnless(os.environ.get("MINILM_DIR"), "Set MINILM_DIR for CPU integration")
    def test_real_pipeline_is_read_only(self):
        titles = ["Lantern sleeve shirt", "Lantern shaped sleeve blouse",
                  "Voluminous lantern sleeves dress", "Balloon shaped sleeve blouse",
                  "Rainproof jacket", "Waterproof jacket", "Blue jacket"]
        self.store.ingest(dict(product_id=i, product_name=t,
                               category_name="Windbreaker" if t == "Blue jacket" else "")
                          for i, t in enumerate(titles * 2))
        before = self.store.report(include_labels=True)
        report = cluster(before, self.release, MiniLM(os.environ["MINILM_DIR"]))
        result = propose(self.data, report)
        self.assertEqual({p["type"] for p in result["proposals"]},
                         {"new_alias", "new_attribute_value", "new_category"})
        self.assertTrue(any("rainproof" in d["phrases"] for d in result["deferred"]))
        self.assertEqual(before, self.store.report(include_labels=True))
