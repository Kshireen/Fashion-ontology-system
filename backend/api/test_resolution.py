from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from rest_framework.test import APIClient

from core.ontology_engine import MultimodalFeatureExtractor


class ResolutionAPITests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.engine = MultimodalFeatureExtractor()
        replacement = patch("api.views.extractor", self.engine)
        replacement.start()
        self.addCleanup(replacement.stop)

    def test_explanation_is_opt_in(self):
        product = {"product_id": "P1", "product_name": "Short sleeve floral shirt"}
        default = self.client.post("/api/extract/", product, format="json")
        self.assertEqual(default.status_code, 200)
        data = default.json()["data"]
        self.assertEqual(set(data), {"product_id", "product_name", "extracted_features", "metadata"})
        expanded = self.client.post("/api/extract/?explain=true", product, format="json").json()["data"]
        resolution = expanded.pop("resolution")
        self.assertEqual(expanded, data)
        self.assertEqual(resolution["category"]["id"], "shirt")
        self.assertEqual(resolution["decisions"]["sleeve_length"]["status"], "accepted")

    def test_discovery_preview_does_not_modify_extraction(self):
        product = {"product_id": "P2", "product_name": "Balletcore floral dress"}
        baseline = self.client.post("/api/extract/?explain=true", product, format="json").json()["data"]
        preview = self.client.post("/api/extract/?explain=true&discover=true",
                                   product, format="json").json()["data"]
        discovery = preview.pop("discovery")
        self.assertEqual(preview, baseline)
        self.assertEqual(discovery["ontology_digest"], baseline["resolution"]["ontology_digest"])
        self.assertEqual(discovery["observations"], [
            {"phrase": "balletcore", "field": "product_name", "occurrences": 1}])
        self.assertNotIn("balletcore", self.engine.lexical_layer.terms)

    def test_batch_and_search_exclude_rejected_values(self):
        products = [{"product_id": "S1", "product_name": "Long sleeve shirt"},
                    {"product_id": "S2", "product_name": "Sneakers with long sleeve packaging"}]
        batch = self.client.post("/api/batch/", {"products": products}, format="json")
        self.assertEqual(batch.json()["data"]["processed"], 2)
        query = {"query": {"sleeve_length": "sleeve_length_long_sleeve"}}
        search = self.client.post("/api/search/", query, format="json")
        self.assertEqual([p["product_id"] for p in search.json()["data"]["results"]], ["S1"])

    def test_seed_categories_share_searchable_features(self):
        ontology = self.client.get("/api/ontology/").json()["data"]
        roots = ontology["concept_layer"]["garment"]["children"]
        self.assertIn("earrings", roots["jewellery"]["children"])
        self.assertIn("tote_bag", roots["bags"]["children"])
        for key, title in [("B1", "Black leather tote bag"), ("F1", "Black ankle boots"),
                           ("J1", "Gold-plated hoop earrings")]:
            response = self.client.post("/api/extract/?explain=true", {
                "product_id": key, "product_name": title
            }, format="json")
            data = response.json()["data"]
            self.assertEqual(data["resolution"]["category"]["status"], "resolved")
        result = self.client.post("/api/search/", {"query": {"color": "color_black"}}, format="json")
        self.assertEqual({p["product_id"] for p in result.json()["data"]["results"]}, {"B1", "F1"})

    def test_csv_passes_category_name_and_metadata(self):
        csv = SimpleUploadedFile("sample.csv", (
            b"product_id,product_name,category_name,meta_info\n"
            b"C1,Long sleeve packaging,Sneakers,floral\n"
        ), content_type="text/csv")
        response = self.client.post("/api/upload-csv/", {"file": csv}, format="multipart")
        self.assertEqual(response.json()["data"]["processed"], 1)
        item = self.engine.instance_layer.get_instance("C1")
        self.assertEqual(item.features, {"pattern": "pattern_floral"})
