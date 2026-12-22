import unittest
from pathlib import Path

from core.ontology.compiler import AttributeRule, compile_release
from core.ontology.loader import load_ontology, load_release
from core.ontology_engine import ConceptLayer


class RelationshipTests(unittest.TestCase):
    def setUp(self):
        self.graph = ConceptLayer()

    def test_inheritance_and_provenance(self):
        rule = self.graph.get_attribute_rule
        for category in ("shirt", "sneakers"):
            self.assertEqual(rule(category, "material"), AttributeRule("allowed", "garment"))
        self.assertEqual(rule("shirt", "sleeve_length"), AttributeRule("required", "shirt"))
        self.assertEqual(rule("blouse", "sleeve_length"), AttributeRule("allowed", "upper_body"))
        self.assertEqual(rule("sneakers", "sleeve_length"), AttributeRule("forbidden", "footwear"))
        self.assertIsNone(rule("sneakers", "fit"))
        self.assertIsNone(rule("missing", "material"))
        self.assertIsNone(self.graph.get_category_policy("attribute"))

    def test_shared_features_are_symmetric_without_inheritance(self):
        shirt = self.graph.get_category_policy("shirt")
        jacket = self.graph.get_category_policy("jacket")
        self.assertEqual(shirt.parent, "upper_body")
        self.assertEqual(shirt.shares_features_with, ("blouse", "jacket"))
        self.assertEqual(jacket.shares_features_with, ("shacket", "shirt"))
        self.assertEqual(jacket.rules["sleeve_length"], AttributeRule("allowed", "outerwear"))
        with self.assertRaises(TypeError):
            shirt.rules["fit"] = None

    def test_new_category_inherits_nearest_rule_independent_of_order(self):
        data = load_ontology()
        data["concepts"]["denim_shirt"] = {
            "kind": "category", "label": "Denim shirt", "parent": "shirt", "lexical_mappings": []
        }
        data["concepts"] = dict(reversed(data["concepts"].items()))
        data["applicability"].reverse()
        graph = ConceptLayer(definitions=data)
        policy = graph.get_category_policy("denim_shirt")
        self.assertEqual(policy.rules["sleeve_length"], AttributeRule("required", "shirt"))
        self.assertEqual(policy.shares_features_with, ())
        self.assertIsNone(self.graph.get_category_policy("denim_shirt"))

    def test_reject_invalid_rules(self):
        for category, attribute, mode in [
            ("shirt", "sleeve_length", "allowed"),
            ("shirt", "sleeve_length", "required"),
            ("attribute", "fit", "allowed"),
            ("missing", "fit", "allowed"),
            ("shirt", "fit_slim", "allowed"),
            ("shirt", "fit", "sometimes"),
        ]:
            with self.subTest(category=category, attribute=attribute, mode=mode):
                data = load_ontology()
                data["applicability"].append(dict(category_id=category, attribute_id=attribute, mode=mode))
                with self.assertRaisesRegex(ValueError, "applicability"):
                    compile_release(data)

    def test_reject_invalid_links(self):
        for source, target, kind in [
            ("shirt", "shirt", "shares_features_with"),
            ("jacket", "shirt", "shares_features_with"),
            ("shirt", "fit", "shares_features_with"),
            ("shirt", "unknown", "shares_features_with"),
            ("shirt", "jacket", "is_a"),
        ]:
            with self.subTest(source=source, target=target, kind=kind):
                data = load_ontology()
                data["relationships"].append(dict(source=source, target=target, type=kind))
                with self.assertRaisesRegex(ValueError, "relationships"):
                    compile_release(data)

    def test_legacy_release_has_no_inferred_rules(self):
        fixture = Path(__file__).resolve().parents[2] / "docs" / "ontology-legacy.json"
        release = load_release(fixture)
        self.assertFalse(release.policies)
        self.assertEqual(release.targets["loose_fit"], "fit_loose")
