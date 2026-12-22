import json
import unittest

from core.ontology.compiler import compile_release
from core.ontology.loader import load_ontology
from core.ontology_engine import MultimodalFeatureExtractor


class ResolverTests(unittest.TestCase):
    def setUp(self):
        self.engine = MultimodalFeatureExtractor()

    def extract(self, name, **fields):
        return self.engine.extract_features(dict(product_id="item", product_name=name, **fields))

    def test_forbidden_feature_keeps_evidence_but_is_not_searchable(self):
        item = self.extract("White sneakers with protective sleeve packaging")
        decision = item.resolution["decisions"]["sleeve_length"]
        self.assertEqual(decision["source_category"], "footwear")
        self.assertEqual(decision["status"], "rejected")
        self.assertEqual(item.raw_textual_features, ["white", "sleeve"])
        self.assertEqual(item.features, {"color": "color_white"})
        self.assertNotIn("sleeve_length", item.features)
        self.assertFalse(self.engine.instance_layer.query_by_features(
            {"sleeve_length": "sleeve_length_unspecified"}))
        json.dumps(item.resolution)

    def test_short_is_not_shorts_and_only_specific_value_is_selected(self):
        item = self.extract("Short sleeve shirt", description="sleeve detail")
        self.assertEqual(item.resolution["category"]["id"], "shirt")
        self.assertEqual(item.features, {"sleeve_length": "sleeve_length_short_sleeve"})
        self.assertEqual(self.extract("Shorts with sleeve packaging").features, {})

    def test_incomplete_and_sleeveless_shirts(self):
        for title in ("Floral shirt", "Shirt with sleeve detail"):
            item = self.extract(title)
            self.assertEqual(item.resolution["decisions"]["sleeve_length"]["status"], "missing")
            self.assertNotIn("sleeve_length", item.features)
        self.assertEqual(self.extract("Sleeveless Shirt").features["sleeve_length"],
                         "sleeve_length_sleeveless")

    def test_conflicts_do_not_depend_on_field_order(self):
        for first, second in [("short", "long"), ("long", "short")]:
            item = self.extract(f"{first} sleeve shirt", description=f"{second} sleeve floral")
            decision = item.resolution["decisions"]["sleeve_length"]
            self.assertEqual(decision["reason"], "conflicting_values")
            self.assertEqual(len(decision["evidence"]), 2)
            self.assertEqual(item.features, {"pattern": "pattern_floral"})

    def test_agreement_across_fields_preserves_sources(self):
        item = self.extract("Long sleeve shirt", meta_info="full sleeve")
        decision = item.resolution["decisions"]["sleeve_length"]
        self.assertEqual(decision["status"], "accepted")
        self.assertEqual([e["field"] for e in decision["evidence"]["sleeve_length_long_sleeve"]],
                         ["product_name", "meta_info"])

    def test_category_sources_and_conflict(self):
        item = self.extract("Floral shirt", category_id="upper_body", category_name="Shirts")
        self.assertEqual(item.category_id, "upper_body")
        self.assertEqual(item.resolution["category"]["id"], "shirt")
        item = self.extract("Floral shirt", category_id="sneakers")
        self.assertEqual(item.resolution["category"]["status"], "conflict")
        self.assertEqual(item.features, {})
        self.assertEqual(item.resolution["decisions"]["pattern"]["reason"], "category_conflict")

    def test_unmapped_retailer_id_and_unconfigured_rule(self):
        item = self.extract("Loose fit", category_id="R77", category_name="Sneakers")
        self.assertEqual(item.category_id, "R77")
        self.assertEqual(item.resolution["decisions"]["fit"]["reason"], "unconfigured_attribute")
        self.assertEqual(item.features, {})

    def test_category_phrase_matching(self):
        for title, expected in [("High-top sneakers", "sneakers"), ("Floral T-shirt", "t_shirt"),
                                ("Dresses", "dress"), ("Shirt with jacket", "shirt")]:
            self.assertEqual(self.extract(title).resolution["category"]["id"], expected)

    def test_unknown_category_and_field_boundaries(self):
        item = self.extract("Floral short", description="sleeve")
        self.assertEqual(item.resolution["category"]["status"], "unknown")
        self.assertEqual(item.features["sleeve_length"], "sleeve_length_unspecified")
        self.assertEqual(item.resolution["decisions"]["pattern"]["reason"], "legacy_unscoped")

    def test_invalid_category_aliases(self):
        for key, aliases in [("material", ["fabric"]), ("shirt", ["T-Shirt"])]:
            data = load_ontology()
            data["category_aliases"][key] = aliases
            with self.assertRaises(ValueError):
                compile_release(data)
