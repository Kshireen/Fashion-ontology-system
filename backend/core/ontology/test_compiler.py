import unittest

from core.ontology.compiler import compile_release
from core.ontology.loader import load_ontology
from core.ontology_engine import ConceptLayer, LexicalLayer, LexicalTerm


class CompilerTests(unittest.TestCase):
    def setUp(self):
        self.data = load_ontology()

    def test_strict_fields_and_graph_types(self):
        for path, value in [
            ("schema_version", True),
            ("schema_version", 1.0),
            ("release", "1.0"),
            ("profile", "unknown"),
            ("concepts.shirt.extra", True),
            ("concepts.shirt.parent", "fit"),
            ("concepts.fit_slim.parent", "shirt"),
            ("concepts.fit.parent", None),
            ("concepts.fit.label", " "),
            ("terms.denim.languages", []),
            ("terms.denim.aliases", ["jeans", "jeans"]),
            ("terms.denim.target", "bad id"),
        ]:
            with self.subTest(path=path, value=value):
                data = load_ontology()
                *parents, field = path.split(".")
                record = data
                for key in parents:
                    record = record[key]
                record[field] = value
                with self.assertRaises(ValueError):
                    compile_release(data)

    def test_collisions_and_unmatchable_aliases(self):
        for alias in ["FULL–SLEEVE", "Ｓｌｉｍ fit", "3 / 4 sleeve", "..."]:
            with self.subTest(alias=alias):
                self.data["terms"]["denim"]["aliases"] = [alias]
                with self.assertRaisesRegex(ValueError, "denim"):
                    compile_release(self.data)

    def test_direct_mapping_collision(self):
        self.data["concepts"]["fit_slim"]["lexical_mappings"].append("cotton")
        with self.assertRaisesRegex(ValueError, "cotton"):
            compile_release(self.data)

    def test_longest_match_unicode_and_fallback(self):
        self.data["terms"]["floral"]["aliases"].extend(
            ["sleeve with a flower print", "फूल", "fleur imprimée"]
        )
        layer = LexicalLayer(definitions=self.data)
        for text in ["sleeve with a flower print", "फूल", "FLEUR IMPRIME\u0301E"]:
            self.assertEqual(layer.extract_terms(text), ["floral"])
        self.assertEqual(layer.extract_terms("फल"), [])
        self.assertEqual(layer.extract_terms("sleeve with a denim detail"), ["sleeve", "denim"])
        self.assertEqual(layer.extract_terms("¾ sleeve 3/4 sleeve"), ["three_quarter_sleeve"])

    def test_compiled_release_is_isolated(self):
        release = compile_release(self.data)
        self.data["terms"]["denim"]["aliases"].clear()
        self.assertIn("denim_fabric", release.terms["denim"]["aliases"])
        with self.assertRaises(TypeError):
            release.concepts["shirt"]["label"] = "Other"
        with self.assertRaises(TypeError):
            release.targets["denim"] = "shirt"
        self.assertEqual(release.phrases.extract("denim fabric"), ["denim"])
        layer = ConceptLayer(definitions=release)
        self.assertEqual(layer.find_concept_by_lexical("jeans"), ["jeans"])
        self.assertEqual(layer.find_concept_by_lexical("denim"), ["material_denim"])
        self.assertEqual(layer.find_concept_by_lexical("absent"), [])

    def test_local_edit_rejects_collision_without_partial_update(self):
        layer = LexicalLayer()
        layer.add_term(LexicalTerm("cotton", {"pure cotton"}))
        with self.assertRaises(ValueError):
            layer.add_term(LexicalTerm("cotton", {"Full sleeve"}))
        self.assertEqual(layer.terms["cotton"].aliases, {"pure cotton"})
        self.assertEqual(layer.extract_terms("pure cotton full sleeve"), ["cotton", "long_sleeve"])

    def test_all_index_results_match_legacy_scan(self):
        layer = ConceptLayer()
        keys = set(layer.concepts)
        for node in layer.concepts.values():
            keys.update(node.lexical_mappings)
        for key in keys:
            expected = [node.id for node in layer.concepts.values()
                        if key == node.id or key in node.lexical_mappings]
            self.assertEqual(layer.find_concept_by_lexical(key), expected)
