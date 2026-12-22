import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from core.ontology.changes import affected_products, diff_releases
from core.ontology.loader import (REGISTRY, OntologyLoadError, load_ontology,
                                  load_release, read_manifest)
from core.ontology.registry import activate, publish
from core.ontology_engine import MultimodalFeatureExtractor


class RegistryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.draft = self.root / "draft.json"
        self.data = load_ontology(version="0.4.0")
        # Independent of later production releases and activation decisions.
        shutil.copy(REGISTRY / "0.4.0.json", self.root)
        self.manifest = self.root / "manifest.json"
        entry = read_manifest(REGISTRY)["releases"]["0.4.0"]
        self.manifest.write_text(json.dumps({
            "active": "0.4.0", "releases": {"0.4.0": entry}, "history": []
        }))

    def publish(self, version):
        self.data["release"] = version
        self.draft.write_text(json.dumps(self.data), encoding="utf-8")
        return publish(self.draft, "Test migration", directory=self.root)

    def test_publish_activate_pin_and_rollback(self):
        old = load_release(directory=self.root)
        self.data["terms"]["cotton"]["aliases"].append("test cotton label")
        with self.assertRaisesRegex(ValueError, "minor"):
            self.publish("0.4.1")
        self.publish("0.5.0")
        self.assertEqual(load_release(directory=self.root).digest, old.digest)
        activate("0.5.0", "Pilot", directory=self.root)
        new = load_release(directory=self.root)
        self.assertIn("test_cotton_label", new.phrases.owners)
        self.assertNotIn("test_cotton_label", old.phrases.owners)
        with self.assertRaises(ValueError):
            activate("0.4.0", "Wrong direction", directory=self.root)
        activate("0.4.0", "Restore", rollback=True, directory=self.root)
        self.assertEqual(load_release(directory=self.root).digest, old.digest)
        with self.assertRaises(ValueError):
            self.publish("0.5.0")
        history = read_manifest(self.root)["history"]
        self.assertEqual([e["action"] for e in history], ["publish", "activate", "rollback"])

    def test_retirement_requires_major_and_blocks_id_reuse(self):
        node = self.data["concepts"].pop("material_cotton")
        term = self.data["terms"].pop("cotton")
        with self.assertRaisesRegex(ValueError, "major"):
            self.publish("0.5.0")
        report = self.publish("1.0.0")
        self.assertEqual(report["changes"]["concepts"]["removed"], ["material_cotton"])
        self.data["concepts"]["material_cotton"] = node
        self.data["terms"]["cotton"] = term
        with self.assertRaisesRegex(ValueError, "Retired"):
            self.publish("2.0.0")

    def test_tamper_and_unknown_version_fail_closed(self):
        self.data["concepts"]["material_cotton"]["label"] = "Cotton fabric"
        self.assertEqual(self.publish("0.4.1")["minimum_bump"], "patch")
        (self.root / "0.4.1.json").write_text((self.root / "0.4.0.json").read_text(encoding="utf-8"),
                                              encoding="utf-8")
        for version in ["0.4.1", "../draft"]:
            with self.assertRaises(OntologyLoadError):
                activate(version, "Bad target", directory=self.root)
        self.assertEqual(load_release(directory=self.root).release, "0.4.0")

    def test_locked_or_failed_write_keeps_pointer(self):
        self.publish("0.4.1")
        lock = self.root / ".writer.lock"
        lock.touch()
        with self.assertRaises(FileExistsError):
            activate("0.4.1", "Locked", directory=self.root)
        lock.unlink()
        with patch("core.ontology.registry.os.replace", side_effect=OSError("write failed")):
            with self.assertRaises(OSError):
                activate("0.4.1", "Unavailable", directory=self.root)
        self.assertFalse(lock.exists())
        self.assertEqual(load_release(directory=self.root).release, "0.4.0")

    def test_interrupted_publication_can_only_retry_same_content(self):
        self.data["release"] = "0.4.1"
        orphan = self.root / "0.4.1.json"
        orphan.write_text(json.dumps(self.data), encoding="utf-8")
        self.data["concepts"]["material_cotton"]["label"] = "Different"
        with self.assertRaises(FileExistsError):
            self.publish("0.4.1")
        self.data = json.loads(orphan.read_text(encoding="utf-8"))
        self.publish("0.4.1")
        self.assertEqual(load_release(version="0.4.1", directory=self.root).release, "0.4.1")

    def test_diff_includes_descendants_and_ignores_order(self):
        previous = load_ontology(version="0.4.0")
        self.data["applicability"].reverse()
        self.assertFalse(diff_releases(previous, self.data)["breaking"])
        for rule in self.data["applicability"]:
            if rule["category_id"] == "footwear" and rule["attribute_id"] == "sleeve_length":
                rule["mode"] = "allowed"
        report = diff_releases(previous, self.data)
        self.assertIn("sneakers.sleeve_length", report["changes"]["rules"]["modified"])
        self.assertEqual(report["minimum_bump"], "major")

    def test_impact_and_explanation(self):
        rows = [{"product_id": "changed", "product_name": "Cotton shirt"},
                {"product_id": "same", "product_name": "Floral shirt"}]
        old, new = (load_release(version=v) for v in ("0.3.0", "0.4.0"))
        impact = list(affected_products(old, new, iter(rows)))
        self.assertEqual([r["product_id"] for r in impact], ["changed"])
        self.assertIn("features", impact[0]["changed"])
        engine = MultimodalFeatureExtractor(ontology_version="0.3.0")
        self.assertEqual(engine.extract_features(rows[0]).resolution["ontology_digest"], old.digest)
