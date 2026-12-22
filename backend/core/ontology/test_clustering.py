import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from core.ontology.clustering import cluster
from core.ontology.embeddings import MiniLM, _verify
from core.ontology.evidence import EvidenceStore
from core.ontology.loader import load_release


class FixedScores:
    """Deterministic pair scores for testing review policy without model files."""

    model_id = "test"

    def __init__(self, score, unsupported=()):
        self.score = score
        self.unsupported = set(unsupported)

    def similarities(self, phrases):
        return [[self.score for _ in phrases] for _ in phrases], self.unsupported


class ClusteringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.release = load_release(version="0.4.0")

    def report(self, *phrases):
        return dict(ontology_digest=self.release.digest, ontology_version=self.release.release,
                    min_products=2, candidates=[
                        dict(phrase=p, category_products={"shirt": 2}, products=2, retailers=1)
                        for p in phrases
                    ])

    def test_semantic_match_with_no_shared_words(self):
        report = self.report("waterproof", "rainproof")
        report["candidates"][0]["products"] = 3
        result = cluster(report, self.release, FixedScores(0.9))
        group = result["clusters"][0]
        self.assertEqual(group["representative"], "waterproof")
        self.assertEqual(group["weakest_pair"]["wording"], 0)
        self.assertEqual(group["weakest_pair"]["context"], 1)
        self.assertEqual(result["ontology_digest"], self.release.digest)
        report["candidates"].reverse()
        self.assertEqual(cluster(report, self.release, FixedScores(0.9)), result)

    def test_semantic_floor_and_threshold(self):
        report = self.report("rainproof", "waterproof")
        for score, threshold, reason in [(0.69, 0.1, "weak_semantic_similarity"),
                                         (0.85, 0.9, "below_threshold")]:
            result = cluster(report, self.release, FixedScores(score), threshold)
            self.assertEqual(result["clusters"], [])
            self.assertEqual(result["ungrouped"][0]["reason"], reason)

    def test_incompatible_evidence_overrides_high_score(self):
        for other, context, reason in [
            ("lantern_collar", "shirt", "different_attribute_heads"),
            ("tulip_sleeve", "sneakers", "disjoint_categories"),
            ("lantern", "shirt", "different_attribute_heads"),
        ]:
            report = self.report("lantern_sleeve", other)
            report["candidates"][1]["category_products"] = {context: 2}
            result = cluster(report, self.release, FixedScores(1))
            self.assertEqual(result["ungrouped"][0]["reason"], reason)

    def test_no_chain_merge(self):
        class Chain:
            model_id = "chain"

            def similarities(self, phrases):
                return [[1, .96, .64], [.96, 1, .91], [.64, .91, 1]], set()

        result = cluster(self.report("alpha", "beta", "gamma"), self.release, Chain())
        self.assertEqual(len(result["clusters"][0]["members"]), 2)
        self.assertEqual(result["ungrouped"][0]["candidate"]["phrase"], "gamma")
        self.assertEqual(result["ungrouped"][0]["reason"], "incomplete_group_support")

    def test_empty_singleton_and_unsupported(self):
        self.assertEqual(cluster(self.report(), self.release, FixedScores(1))["candidate_count"], 0)
        result = cluster(self.report("one"), self.release, FixedScores(1))
        self.assertEqual(result["ungrouped"][0]["reason"], "no_comparison")
        result = cluster(self.report("one", "two"), self.release, FixedScores(1, [0]))
        self.assertEqual(result["clusters"], [])
        self.assertEqual(result["ungrouped"][0]["reason"], "unsupported_tokens")

    def test_validation(self):
        with self.assertRaisesRegex(ValueError, "checksum"):
            _verify("tokenizer.json", b"broken")
        report = self.report("alpha", "beta")
        with self.assertRaises(ValueError):
            cluster(report, self.release, FixedScores(float("nan")))
        with self.assertRaises(ValueError):
            cluster(report, self.release, FixedScores(1), threshold=2)
        with self.assertRaises(ValueError):
            cluster(self.report(*map(str, range(501))), self.release, FixedScores(1))
        report["ontology_digest"] = "wrong"
        with self.assertRaises(ValueError):
            cluster(report, self.release, FixedScores(1))

    @unittest.skipUnless(os.environ.get("MINILM_DIR"), "Set MINILM_DIR for CPU integration")
    def test_real_catalog_and_model(self):
        titles = ["Lantern sleeve shirt", "Lantern-shaped sleeve blouse",
                  "Voluminous lantern sleeves dress", "Trumpet sleeve shirt",
                  "Lantern collar shirt", "Rainproof jacket", "Waterproof jacket",
                  "Balletcore dress", "Gorpcore jacket"]
        encoder = MiniLM(os.environ["MINILM_DIR"])
        with TemporaryDirectory() as temp:
            store = EvidenceStore(Path(temp) / "test.sqlite3", self.release)
            store.ingest(dict(product_id=i, product_name=t) for i, t in enumerate(titles * 2))
            report = store.report()
            result = cluster(report, self.release, encoder)
            self.assertEqual(store.report(), report)
        groups = [{m["phrase"] for m in c["members"]} for c in result["clusters"]]
        self.assertIn({"lantern_sleeve", "lantern_shaped_sleeve", "voluminous_lantern_sleeve"}, groups)
        self.assertIn({"waterproof", "rainproof"}, groups)
        singles = {u["candidate"]["phrase"] for u in result["ungrouped"]}
        self.assertTrue({"trumpet_sleeve", "lantern_collar", "balletcore", "gorpcore"} <= singles)
        self.assertEqual(sum(map(len, groups)) + len(singles), len(report["candidates"]))
        rejected = cluster(self.report("చీర", "పట్టు"), self.release, encoder)
        self.assertEqual([u["reason"] for u in rejected["ungrouped"]], ["unsupported_tokens"] * 2)
