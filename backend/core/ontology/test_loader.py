import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from core.ontology.loader import OntologyLoadError, load_ontology
from core.ontology_engine import MultimodalFeatureExtractor


class LoaderTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "example.json"

    def test_legacy_graph_and_vocabulary(self):
        fixture = Path(__file__).resolve().parents[2] / "docs" / "ontology-legacy.json"
        legacy = json.loads(fixture.read_text(encoding="utf-8"))
        engine = MultimodalFeatureExtractor()
        graph = engine.concept_layer
        self.assertEqual(graph.root_concepts, {"garment", "attribute"})
        self.assertEqual(graph.concepts.keys(), legacy["concepts"].keys())
        self.assertEqual(engine.lexical_layer.terms.keys(), legacy["terms"].keys())
        for key, expected in legacy["concepts"].items():
            node = graph.concepts[key]
            self.assertEqual((node.name, node.type.value, node.parent),
                             (expected["label"], expected["kind"], expected["parent"]))
            self.assertEqual(node.lexical_mappings, set(expected["lexical_mappings"]))
            if node.parent:
                self.assertIn(key, graph.concepts[node.parent].children)
        for key, expected in legacy["terms"].items():
            term = engine.lexical_layer.terms[key]
            self.assertEqual(term.languages, set(expected["languages"]))
            self.assertEqual(term.aliases, set(expected["aliases"]))
            for phrase in [key, *expected["aliases"]]:
                with self.subTest(phrase=phrase), redirect_stdout(io.StringIO()):
                    product = engine.extract_features({
                        "product_id": phrase, "product_name": phrase.replace("_", " ")
                    })
                    target = expected["target"]
                    query = {legacy["concepts"][target]["parent"]: target}
                    self.assertEqual(product.features, query)
                    self.assertIn(product, engine.instance_layer.query_by_features(query))

    def test_custom_release_and_reordered_nodes(self):
        data = load_ontology()
        data["concepts"] = dict(reversed(data["concepts"].items()))
        data["terms"]["cotton"] = {
            "aliases": ["coton"], "languages": ["en", "fr"], "target": "material_cotton"
        }
        self.path.write_text(json.dumps(data), encoding="utf-8")
        custom = MultimodalFeatureExtractor(ontology_path=self.path)
        default = MultimodalFeatureExtractor()
        self.assertEqual(custom._build_concept_tree(), default._build_concept_tree())
        self.assertFalse(default.lexical_layer.has_term("coton"))
        with redirect_stdout(io.StringIO()):
            product = custom.extract_features({"product_id": "p", "product_name": "Coton"})
        self.assertEqual(product.features, {"material": "material_cotton"})

    def test_invalid_release_fails_without_fallback(self):
        with self.assertRaises(OntologyLoadError):
            load_ontology(self.path)
        for raw in ("{", '{"schema_version":1,"schema_version":1}', '{"schema_version":2}'):
            self.path.write_text(raw, encoding="utf-8")
            with self.assertRaises(OntologyLoadError):
                load_ontology(self.path)
        for group, key, field, value in [
            ("concepts", "shirt", "parent", "unknown"),
            ("concepts", "upper_body", "parent", "shirt"),
            ("terms", "denim", "target", "unknown"),
            ("terms", "denim", "aliases", ["floral"]),
        ]:
            with self.subTest(key=key, value=value):
                data = load_ontology()
                data[group][key][field] = value
                self.path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(OntologyLoadError):
                    MultimodalFeatureExtractor(ontology_path=self.path)
