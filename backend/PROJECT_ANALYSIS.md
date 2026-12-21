# Fashion Ontology System review

Snapshot `706fd00` · 53 tracked files · 34 Python sources · 9 result samples

**The usable core is a rule-based text tagger with a process-local search index.** The Django API exposes that core. Image analysis, feedback learning and large CSV jobs live outside the request path. Treat this as a proof of concept. The highest-value fix is to make recognized terms reliably produce searchable concepts.

## Architecture and ownership

```text
HTTP → config/urls.py → api/urls.py → api/views.py
                                        ↓ shared extractor per process
name + description + meta_info → lexical layer → concept layer → instance dictionary
                                 aliases          hierarchy       product ID → record
                                                     ↓                 ↓
                                               display paths     exact search

Local CSV → BatchProcessor → supplied extractor → statistics + cache + JSON sample
Demo orchestrator → separate layers + learning engine + legacy vision (broken import)
OpenCLIP pipeline → VisualResult (missing module, no API consumer)
```

The layers are Python objects in a single application. There is no external graph store, inference service, task queue or frontend in this checkout. SQLite supports Django infrastructure. Neither app defines a product model. Each extractor constructs its own vocabulary, concept hierarchy and product store. A CLI import cannot populate a web worker's search results.

### Product lifecycle

1. The API creates one extractor at module import (api/views.py:22). Extraction joins nonempty product name, description and meta_info. Brand and category are metadata. feature_image is stored as a URL. No image inference occurs here.
2. The lexical layer lowercases, tokenizes with ASCII letters and digits, tries three words, then two, then one, normalizes aliases and removes duplicate terms in encounter order (core/ontology_engine.py:129–196). A few French and Spanish aliases exist. Accented text and longer phrases need explicit tests.
3. The concept layer contains 65 nodes under garment and attribute. Attribute families cover sleeve length, neckline, fit, length, pattern, material and closure. A scan compares each term with concept IDs and explicit mappings. A hierarchy entry alone does not make a word extractable.
4. Each match writes one child ID under its parent ID (395–402). Later distinct matches for the same parent overwrite earlier ones. This loses mixed materials and conflicting evidence. Preserve candidates and their origins if multiple values matter.
5. Each product replaces the prior record for that ID (341–343), even when no feature maps. Search scans every record and requires equality for every requested pair (349–355). Empty criteria match everything. Parent paths help display results but do not expand search to descendants.

## Functional contract

Routes below are derived from config/urls.py, api/urls.py and api/views.py. HTTP behavior was reviewed statically.

| Method and path | Input and behavior | Important edge |
|---|---|---|
| GET /api/ontology/ | Returns the tree, canonical terms, aliases, languages and counts | The docstring mentions POST but the view only implements GET |
| POST /api/extract/ | Requires product_id and product_name keys. Returns lexical terms, concept IDs, paths and metadata | Presence checks allow empty values. A successful call changes search state |
| POST /api/batch/ | Nonempty products list. Returns per-product paths and indexed errors | Runs serially. Does not enforce the single-item schema. A non-object item can break error handling at line 166 |
| POST /api/upload-csv/ | Multipart file. Parses with pandas, processes first 100 rows, previews first ten results and ten errors | total_rows counts the clipped frame. No meta_info fallback. Missing cells may become the string nan |
| POST /api/search/ | query object mapping parent IDs to child IDs. Returns matching product summaries | No pagination or ownership filter. Batch paths cannot be used directly as IDs |
| GET /api/concept-path/ | concept_id query parameter. Returns name, type, path and child count | Missing ID gives 400, unknown ID gives 404 |
| /admin/ | Django administration | No domain models registered |

For a reproducible API acceptance test, submit `{"product_id":"p1","product_name":"Short Sleeve Loose Fit Shirt"}` to extract, then submit `{"query":{"sleeve_length":"sleeve_length_short_sleeve"}}` to search in the same worker. Expect p1. A corresponding fit query currently misses it.

## Evidence from the text engine

I syntax-compiled all 34 Python files with Python 3.14.7 and exercised the dependency-free engine directly. I checked the two tree roots, enumerated canonical mappings, reused an ID across four extractions and observed one record on empty search. Django, DRF, pandas, torch and open_clip were unavailable in this interpreter. No HTTP, container, model, throughput or end-to-end tests ran. The two tracked bytecode files were inventoried as artifacts only.

| Input | Canonical terms returned | Stored feature values |
|---|---|---|
| Short Sleeve Loose Fit Shirt | short_sleeve, loose_fit | sleeve_length_short_sleeve |
| Three Quarter Sleeve Floral Shirt | three_quarter_sleeve, floral | pattern_floral |
| Long Sleeve Button Up Casual Shirt | long_sleeve, button_up | sleeve_length_long_sleeve |
| red blue cotton denim striped | denim | material_denim |

**11 of 18 canonical terms have a direct target.** The seven gaps are sleeve, oversized_fit, loose_fit, fitted, regular_fit, three_quarter_sleeve and button_up. The vocabulary uses loose_fit while the concept builder registers loose for fit_loose (48–82 and 266–273). Three-quarter sleeve is declared twice. Cotton and striped exist in the hierarchy but lack lexical entries. Shirt is also absent from the vocabulary. Jeans is a denim alias, so a garment word can imply a material.

Add explicit canonical-to-concept links, validate them at startup and distinguish intentionally generic terms such as sleeve. Decide whether fitted means slim before mapping it. Test round trips from each alias through extraction to search, including ambiguous and negative examples.

### What the saved data establishes

All nine snapshots report 20 successful Shirts rows each. The earliest six have zero mapped rows. The last three have identical parsed results, 15 rows with features and 24 assignments (11 fit, 9 length, 2 pattern, 2 material). These are repeated samples. **75% is row coverage.** There are no reference labels to establish correctness or support the README's 92%+ accuracy claim. The saved fit results also warrant a version check because current canonical fit terms fail direct lookup. The source CSV is absent, so the historical runs cannot be reproduced from this checkout alone.

## Separate subsystems

- **Offline processing.** core/scalable_processor.py reads chunks, falls back from missing descriptions to meta_info, selects category configuration and records per-row success. Priority handling is a pass at line 183. The main loop calls process_chunk directly (343–362), bypassing the separate parallel helper. All results accumulate in memory alongside a success cache and the extractor's instances. Only the first 100 results reach the timestamped JSON file (417–435). A large run needs a durable full export and a separate preview.
- **Feedback.** core/learning_system.py groups corrections after three observations and identifies repeated proposed terms after two occurrences. These are count-based suggestions. Context discovery and synonym updates are placeholders (231–238, 355–358). Adding a lexical term alone supplies no concept link. No feedback route, persistent review history or automatic API retraining exists.
- **Legacy vision.** core/visual_extractor.py combines dominant colors, hand-coded pattern tests and pretrained ResNet features. Style labels depend on feature statistics (249–271). core/complete_system.py:15 imports VisualExtractor, which the module does not define. This blocks even the text-only demo at import. Renaming alone leaves a method mismatch between extract_multimodal_features and the batch processor's extract_features. Text-only mode constructs separate state from the learning engine (33–65).
- **OpenCLIP vision.** core/visual/visual_pipeline.py:23 imports a missing color_extractor module. Intended flow is URL → RGB thumbnail → normalized image embedding → cached text-label similarity → top pattern, style, material and fit. The average winning similarity is uncalibrated. VisualResult omits the embedding from its dictionary. Integration needs a tested adapter from predicted labels to ontology IDs and a conflict policy for text versus image evidence.

## Non-functional requirements and gaps

These are proposed acceptance criteria based on observed behavior. No measured service-level targets were supplied.

| Quality | Current consequence | Acceptance check |
|---|---|---|
| Correctness | Silent unmapped terms and last-value wins | Labeled fixtures measure per-family precision, recall, empty rows and conflicts separately |
| Reliability | Restarts discard products. Workers disagree. Duplicate IDs overwrite | Extract in one worker, search in another and repeat after restart with defined update semantics |
| Capacity | Concept matching scans terms × nodes. Search scans products × predicates. Upload parses the whole CSV before clipping | Measure p95 latency and peak memory at agreed sizes. Bound input, paginate search and stream full exports |
| Access and privacy | No explicit API access restrictions or tenant scoping. Raw product text is printed and exceptions reach clients | Define intended sharing, enforce permissions, redact logs and return stable error codes |
| Deployment | Hardcoded secret, DEBUG enabled, empty host list and Docker runserver | Externalize and replace the key, configure hosts, disable debug and run deployment checks with a production server |
| Image handling | Experimental loaders retrieve remote content | Before exposing them, restrict sources and enforce download, decode and timeout limits |
| Reproducibility | Docker uses Python 3.11. Django scaffolding cites 5.2.13 while requirements pin 4.2.7. Some ML packages float | Build a clean locked environment, isolate optional vision dependencies and pin model artifacts |
| Testability | Import-time scripts depend on local files or network. No repeatable API assertions | Run offline fixture tests in CI, mock image downloads and separate model integration tests |
| Observability | Success can mean zero features. Samples include local paths | Track mapping misses, zero-feature rate, failed rows, duration and extractor version per run |

## Recommended sequence

1. **Repair text mappings first.** Add a small labeled fixture and regression tests for the four examples above. Report unmapped terms and make extraction, batch and CSV share validation and normalization.
2. **Make search dependable before shared use.** Define product ownership and duplicate handling, persist products and indexed feature pairs, bound uploads and complete the deployment checks above.
3. **Make offline jobs reproducible.** Stream full results, retain a separate preview, reset run state and compare against labeled data before making performance claims.
4. **Choose one visual path.** Resolve imports and state ownership, test without network access, then evaluate image-only and combined results. Add reviewed, versioned feedback changes after baseline quality is measurable.

## File-by-file index

Paths are repository-relative. Python entries include top-level definitions and their source lines where present. Snapshot counts were computed from each file.

### Repository and build

- `LICENSE` — Apache 2.0 license and redistribution terms.
- `README.md` — Project goals, setup, API examples and proposed Next.js UI. Performance claims lack a checked-in evaluation.
- `backend/.dockerignore` — Excludes caches, Git, .env and venv from Docker context. Outputs and .venv remain eligible.
- `backend/.gitignore` — Ignores SQLite, secrets and environments. Duplicate rules do not remove already tracked caches.
- `backend/Dockerfile` — Builds the Python 3.11 backend and launches Django development server on port 8000.

### REST API

- `backend/api/__init__.py` — Empty API package marker.
- `backend/api/admin.py` — Admin scaffold without registrations.
- `backend/api/apps.py` — Django app metadata for api. ApiConfig (L4).
- `backend/api/migrations/__init__.py` — Migration package marker. No API migrations.
- `backend/api/models.py` — Empty Django model scaffold.
- `backend/api/tests.py` — Django test scaffold without test cases.
- `backend/api/urls.py` — Registers all six REST routes with trailing slashes.
- `backend/api/views.py` — Request handling, shared extractor, CSV preview and response formatting. Central location for schema drift. OntologyView (L25), FeatureExtractionView (L69), BatchProcessView (L127), CSVUploadView (L189), SearchView (L262), ConceptPathView (L309).

### Django configuration

- `backend/config/__init__.py` — Empty project package marker.
- `backend/config/__pycache__/__init__.cpython-311.pyc` — Generated Python 3.11 package cache. Remove from version control.
- `backend/config/__pycache__/settings.cpython-311.pyc` — Generated settings cache. May retain configuration literals. Remove from version control.
- `backend/config/asgi.py` — ASGI entry point loading config.settings.
- `backend/config/settings.py` — App registration, middleware, SQLite, timezone and development defaults.
- `backend/config/urls.py` — Mounts admin and api.urls at the root.
- `backend/config/wsgi.py` — WSGI entry point loading config.settings.

### Core domain and jobs

- `backend/core/__init__.py` — Empty core package marker.
- `backend/core/complete_system.py` — Demo workflows and reporting. Broken visual import and split text state. CompleteFashionOntologySystem (L24), workflow_1_basic_extraction (L263), workflow_2_visual_extraction (L286), workflow_3_learning_loop (L308), workflow_4_full_pipeline (L323).
- `backend/core/learning_system.py` — Feedback indexing, pattern discovery, vocabulary changes and suggestions. FeedbackType (L17), FeedbackSource (L26), Feedback (L35), LearningPattern (L62), FeedbackCollector (L84), PatternLearner (L136), OntologyEvolver (L297), LearningEngine (L372), demo_learning_system (L484).
- `backend/core/migrations/__init__.py` — Migration package marker. No core migrations.
- `backend/core/models.py` — Django scaffold. ProductInstance is defined separately as a dataclass.
- `backend/core/ontology_engine.py` — Vocabulary, concept graph, instance store and live text extraction. LexicalTerm (L19), LexicalLayer (L37), ConceptType (L199), Concept (L207), ConceptLayer (L222), ProductInstance (L310), InstanceLayer (L332), MultimodalFeatureExtractor (L360), demo (L452).
- `backend/core/outputs/processed_results_20260709_180144.json` — Shirts sample with 20 rows, 0 mapped rows and 0 assignments.
- `backend/core/scalable_processor.py` — Chunk reader, category policies, processing statistics, cache and sample writer. ProcessingStats (L35), CategoryConfig (L67), BatchProcessor (L86), CategoryManager (L211), ScalableProcessingPipeline (L303), demo_scalable_processing (L472).
- `backend/core/tests.py` — Import-time CSV script with unqualified imports and machine-specific path. No assertions.
- `backend/core/urls.py` — Commented duplicate URL definitions. Inactive.
- `backend/core/views.py` — Empty file. HTTP handlers live in api.

### Visual package

- `backend/core/visual/__init__.py` — Empty visual package marker.
- `backend/core/visual/clip_encoder.py` — Loads OpenCLIP on CPU or CUDA, normalizes embeddings and computes dot products. CLIPEncoder (L24).
- `backend/core/visual/docs/visual_extractor_engineering_log.md` — Engineering notes on imports, CPU compatibility and model downloads.
- `backend/core/visual/image_loader.py` — Fetches remote images with timeout, converts to RGB and returns None on failure. ImageLoader (L8).
- `backend/core/visual/preprocessing.py` — Creates an aspect-preserving thumbnail within 224 × 224 by default. ImagePreprocessor (L4).
- `backend/core/visual/test_clip_encoder.py` — Remote-image encoder smoke script. Runs at import without assertions.
- `backend/core/visual/test_zero_shot_classifier.py` — Remote-image label ranking demonstration. Requires network and model weights.
- `backend/core/visual/visual_pipeline.py` — Composes loading, encoding, color and four classification tasks. Missing color module. VisualPipeline (L30).
- `backend/core/visual/visual_result.py` — Prediction dataclass and dictionary export excluding embedding. VisualResult (L7).
- `backend/core/visual/zero_shot_classifier.py` — Caches category prompt vectors and sorts cosine scores for top-k results. Prediction (L20), ZeroShotClassifier (L26).

### Legacy vision, notes and launcher

- `backend/core/visual_extractor.py` — Older computer vision, ResNet and text fusion implementation. Separate from OpenCLIP. ColorExtractor (L21), PatternDetector (L109), DeepFeatureExtractor (L193), VisualFeatureExtractor (L274), MultimodalFeatureExtractor (L359), demo_visual_extraction (L456).
- `backend/docs/DEBUGG.md` — Debug history for setup, routing, missing CSV cells, phrase matching, CLIP and Git hygiene.
- `backend/manage.py` — Django management command launcher. main (L7).

### Saved runs

- `backend/outputs/processed_results_20260709_172413.json` — Shirts sample with 20 rows, 0 mapped rows and 0 assignments.
- `backend/outputs/processed_results_20260709_173527.json` — Shirts sample with 20 rows, 0 mapped rows and 0 assignments.
- `backend/outputs/processed_results_20260709_174218.json` — Shirts sample with 20 rows, 0 mapped rows and 0 assignments.
- `backend/outputs/processed_results_20260709_175554.json` — Shirts sample with 20 rows, 0 mapped rows and 0 assignments.
- `backend/outputs/processed_results_20260709_204807.json` — Shirts sample with 20 rows, 0 mapped rows and 0 assignments.
- `backend/outputs/processed_results_20260709_205853.json` — Shirts sample with 20 rows, 15 mapped rows and 24 assignments.
- `backend/outputs/processed_results_20260709_210704.json` — Shirts sample with 20 rows, 15 mapped rows and 24 assignments.
- `backend/outputs/processed_results_20260709_210934.json` — Shirts sample with 20 rows, 15 mapped rows and 24 assignments.

### Dependencies

- `backend/requirements.txt` — Web, data and vision dependencies installed together. CORS and dotenv packages are listed but not configured in settings.
