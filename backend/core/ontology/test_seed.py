"""Release-level checks for coverage, compatibility and cross-category behavior."""

import json
import unittest
from pathlib import Path

from core.ontology_engine import MultimodalFeatureExtractor


class SeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = MultimodalFeatureExtractor()
        cls.release = cls.engine.resolver.release

    def extract(self, title):
        return self.engine.extract_features({"product_id": "demo", "product_name": title})

    def test_legacy_ids_parents_and_canonical_targets_survive(self):
        path = Path(__file__).resolve().parents[2] / "docs" / "ontology-legacy.json"
        legacy = json.loads(path.read_text(encoding="utf-8"))
        for key, old in legacy["concepts"].items():
            node = self.release.concepts[key]
            for field in ("parent", "label", "kind"):
                self.assertEqual(node[field], old[field], (key, field))
        for key, old in legacy["terms"].items():
            self.assertEqual(self.release.terms[key]["target"], old["target"])

    def test_all_values_have_terms_and_applicable_categories(self):
        values = {k for k, v in self.release.concepts.items() if v["kind"] == "value"}
        self.assertEqual(values, {t["target"] for t in self.release.terms.values()})
        attributes = {k for k, v in self.release.concepts.items() if v["kind"] == "attribute"}
        self.assertEqual(attributes, {self.release.concepts[key]["parent"] for key in values})
        self.assertEqual(attributes, {
            key for policy in self.release.policies.values()
            for key, rule in policy.rules.items() if rule.mode in ("allowed", "required")
        })

    def test_every_feature_phrase_round_trips_through_search(self):
        for key, term in self.release.terms.items():
            target = term["target"]
            attribute = self.release.concepts[target]["parent"]
            for phrase in (key, *term["aliases"]):
                with self.subTest(phrase=phrase):
                    item = self.extract(phrase.replace("_", " "))
                    self.assertEqual(item.features.get(attribute), target)
                    self.assertEqual(self.engine.instance_layer.query_by_features(
                        {attribute: target}), [item])

    def test_every_category_phrase_resolves(self):
        for phrase, category in self.release.category_phrases.owners.items():
            with self.subTest(phrase=phrase):
                item = self.extract(phrase.replace("_", " "))
                self.assertEqual(item.resolution["category"]["id"], category)

    def test_realistic_titles(self):
        cases = [
            ("Navy striped cotton button-up shirt", "shirt",
             {"color_navy", "pattern_striped", "material_cotton", "closure_button"}),
            ("Black cap sleeve A-line dress", "dress",
             {"color_black", "sleeve_shape_cap", "silhouette_a_line"}),
            ("Wool shawl collar cardigan", "cardigan", {"material_wool", "collar_shawl"}),
            ("High-waisted boot cut jeans", "jeans", {"rise_high", "leg_shape_bootcut"}),
            ("Ankle length pleated skirt", "skirt", {"length_ankle_length", "finish_pleated"}),
            ("White lace-up sneakers with rubber sole", "sneakers",
             {"color_white", "closure_lace_up", "sole_material_rubber"}),
            ("Faux leather tote bag with detachable strap", "tote_bag",
             {"material_faux_leather", "strap_type_detachable"}),
            ("Gold-plated pearl drop earrings", "earrings",
             {"plating_gold", "gemstone_pearl", "earring_style_drop"}),
            ("Sterling silver rope chain bracelet", "bracelet", {"metal_silver", "chain_type_rope"}),
            ("Black cat-eye sunglasses", "sunglasses", {"color_black", "frame_shape_cat_eye"}),
            ("सूती chikankari kurta", "kurta", {"material_cotton", "craft_chikankari"}),
            ("Camisa de algodón manga larga", "shirt", {"material_cotton", "sleeve_length_long_sleeve"}),
            ("Casual floral satin midi dress", "dress",
             {"style_casual", "pattern_floral", "fabric_structure_satin", "length_midi"}),
        ]
        for title, category, expected in cases:
            with self.subTest(title=title):
                item = self.extract(title)
                self.assertEqual(item.resolution["category"]["id"], category)
                self.assertEqual(set(item.features.values()), expected)

    def test_insufficient_or_conflicting_evidence(self):
        self.assertNotIn("material", self.extract("Jeans").features)
        self.assertNotIn("metal", self.extract("Gold tone earrings").features)
        self.assertNotIn("sleeve_length", self.extract("Tank top").features)
        item = self.extract("Cotton polyester shirt")
        self.assertNotIn("material", item.features)
        self.assertEqual(item.resolution["decisions"]["material"]["reason"], "conflicting_values")
        self.assertNotIn("sleeve_shape", self.extract("Bag with puff sleeve detail").features)
