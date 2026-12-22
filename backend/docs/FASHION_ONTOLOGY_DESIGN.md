# Fashion ontology engine

This document combines implemented behavior with the proposed commercial architecture. The [legacy snapshot](ontology-legacy.json) is the frozen migration fixture. The [release manifest](../core/ontology/releases/manifest.json) selects the current runtime snapshot. The [release guide](ONTOLOGY_RELEASES.md) explains publishing, activation, replay and rollback.

### Loading a release

Edit the [draft](../core/ontology/definitions/ontology.json), compare it against the newest published release, then publish and activate it. Each extractor pins the release at construction. A trusted offline caller can pass `MultimodalFeatureExtractor(ontology_path=path)` for an unpublished draft or `ontology_version="0.3.0"` for an archived snapshot. Keep filesystem paths out of request data.

Add a canonical term under `terms` with an existing concept ID as `target`, plus lists for `aliases` and `languages`. Use lowercase underscore-separated phrases for compatibility with the current tokenizer. The loader derives canonical links from targets. The concept field `lexical_mappings` preserves additional direct lookup names. Definitions can appear in any order. Invalid references and cycles fail startup.

Run `python -m unittest discover -s core/ontology -v` from the backend directory. For intentional vocabulary changes, keep the historical fixture unchanged and review the expected differences in tests.

### Schema version 2 and category policies

The current release is `0.4.0`. It uses profile `relational` and extends the version 1 fields with `category_root`, `applicability`, `relationships` and optional `category_aliases`. The version 1 loader remains available for historical inputs and produces no category policies.

The existing category parent encodes **is a**. The parent of a value encodes **value of**. The product tree starts at `garment`, so the synthetic `attribute` display root is excluded. Applicability records bind a category to an attribute. The closest explicit rule wins, independent of record order. A rule carries the category that declared it. A symmetric `shares_features_with` link is descriptive only. It is neither transitive nor inherited and cannot override a rule.

| Example | Effective mode | Declared by |
|---|---|---|
| Shirt → sleeve length | required | shirt |
| Blouse → sleeve length | allowed | upper_body |
| Sneakers → sleeve length | forbidden | footwear |
| Sneakers → material | allowed | garment |
| Sneakers → fit | unconfigured | none |

These are initial catalog policies for evaluation. Required means coverage is expected, including an explicit sleeveless value where appropriate. It does not justify inventing a prediction. A missing rule remains unresolved.

### Phase 1.6 seed coverage and migration

Release 0.4.0 is a curated starting vocabulary. It contains 110 product categories including grouping nodes, 35 attribute families and 306 values. The synthetic attribute root brings the total to 452 concepts. There are 534 feature spellings (531 distinct after normalization), 241 normalized category phrases, 89 applicability rules and eight symmetric links. The historic `garment` ID remains the product root for compatibility with existing paths.

| Product family | Examples of supported distinctions |
|---|---|
| Apparel and outerwear | Sleeve shape versus length, collar versus neckline, fit, cut, rise, leg shape, silhouette |
| South Asian apparel | Saree, kurta, lehenga and dupatta with named crafts such as chikankari, ikat and zari |
| Footwear | Toe shape, heel type and height, boot height, sole versus upper material |
| Bags and accessories | Strap type, bag shape, watch movement, eyewear frame |
| Jewellery | Metal, plating, gemstone, earring style and backing, ring style and chain type |
| Shared attributes | Color, pattern, material, fabric structure, finish, style, occasion and closure |

**Migration.** Existing concept IDs, parent paths and canonical targets remain stable. Re-extract affected rows before comparing catalogs across releases. The following changes affect the interpretation of text.

- Jeans alone no longer implies denim. Ankle length and floor length have independent values. Tank alone no longer implies sleeveless.
- Gold and silver without a qualifier are treated as color evidence. More specific phrases such as sterling silver, 18k gold and gold plated distinguish a stated metal from plating. These are text claims, not material verification.
- Category detection skips a shorter category embedded in an incompatible attribute phrase. Cap sleeve does not make a dress a cap. Hoop earrings can still supply both a category and an earring style.
- The seed is English-first with selected French, Spanish and Hindi terms. It does not translate arbitrary text. Multiple materials and colors still trigger review under the single-value output contract. Category discovery and automatic publication remain out of scope.

**Maintaining the seed.** Edit the draft JSON. Give each value an owning attribute, a canonical term, and at least one applicable category. Add plural forms explicitly. Check category names against attribute phrases in realistic titles. The seed tests exercise ID continuity, lookup and search for every spelling, category resolution, representative product descriptions and ambiguous evidence. These checks measure defined vocabulary coverage. Accuracy on retailer data requires a separate labeled evaluation.

### Phase 1.5 resolution contract

Use `POST /api/extract/?explain=true` with a product such as `{"product_id":"P1","product_name":"White sneakers with protective sleeve packaging"}`. The additional `data.resolution` object contains the release version, category evidence and decisions keyed by attribute. The example returns category `sneakers` and a rejected sleeve length inherited from `footwear`. Without the flag, the response shape stays the same. The accepted values can change. Search, batch and CSV processing use those same accepted values.

1. The resolver recognizes exact internal category IDs, category labels, explicit aliases and title phrases. It retains the caller's category ID separately. Title category matching stops at the first standalone English “with”. Compatible ancestors yield to the most specific category. Competing categories send observed attributes for review.
2. Title, description and meta_info are matched independently. Each candidate keeps its source fields and canonical terms. Forbidden values are rejected. Unconfigured attributes on known categories require review. Unknown categories retain the existing unscoped fallback for single values, marked `legacy_unscoped`.
3. Specific sleeve lengths supersede generic mentions. A required sleeve length with only a generic mention is missing. Other distinct candidates for one attribute require review. Only accepted decisions enter the feature map. Review is a status in memory, without a persistent queue.

This first resolver has no retailer mapping service, visual evidence, general negation model or multi-value export. Ambiguous title words can cause category conflicts. Run `python manage.py test api.test_resolution core.ontology` with the web dependencies installed.

### Phase 1.8 discovery

The [discovery workflow](UNKNOWN_TERM_DISCOVERY.md) compares product fields with the compiled category and feature indexes. The API can preview unmatched phrases. Offline scans retain release-specific candidate evidence in a separate SQLite file. Discovery cannot edit a release or influence which features the resolver accepts.

```python
from core.ontology_engine import ConceptLayer

graph = ConceptLayer()
policy = graph.get_category_policy("shirt")
assert policy.parent == "upper_body"
assert "jacket" in policy.shares_features_with
rule = graph.get_attribute_rule("sneakers", "sleeve_length")
assert (rule.mode, rule.source_category) == ("forbidden", "footwear")
```

To add a category, declare a category node under a product parent. Add only the exceptions to inherited applicability, then compile and test the release. Duplicate rules at one scope, invalid endpoints, unsupported links, self-links and reversed duplicate links fail validation. Publication remains manual.

### Schema version 1 and compiled lookups

The version 1 document requires exactly schema_version (integer 1), profile (legacy), release (numeric major.minor.patch), concepts and terms. A concept has label, kind, parent and lexical_mappings. A term has aliases, languages and target. IDs use lowercase ASCII letters, digits and single underscore separators, starting with a letter. Unknown fields, duplicate entries, bad references and cycles fail loading. A category can be a root or belong to a category. An attribute belongs to a category and a value belongs to an attribute.

Use `load_release()` for immutable compiled records and `load_ontology()` for a validated editable copy. The extractor shares one compiled release between layers. Concept IDs, direct mappings and canonical term targets use a dictionary. Retail phrases use a token trie for greedy longest matches without a three-word limit. These are distinct namespaces. The frozen legacy profile maps jeans to denim. The current seed recognizes jeans only as a product category.

Both vocabulary and input use Unicode NFKC, case folding and punctuation as separators. Distinct spellings of the same canonical term may converge. Two terms claiming the same normalized phrase fail compilation. This changes behavior for some Unicode inputs including ¾ sleeve. Local add_term edits rebuild only the local phrase index and do not publish a release or create new ontology links. Treat the compatibility concept objects as read-only. Recompile a release to change mappings.

## Product contract

Given a retailer's product, return a category and applicable attributes with stable IDs, evidence and reasons for unresolved choices. A catalog manager must be able to correct one product without changing every other catalog. A developer must be able to replay a batch after a vocabulary update and explain which outputs changed.

Start with shirts and sneakers. They share material and pattern but differ in construction. This pair tests cross-category reuse and inappropriate attribute suppression. Expand categories once these behaviors are measured. No requirement to replace Django or provision a graph database for this step.

## Boundary and flow

```mermaid
flowchart TD
    A[Reviewed definition files] --> B[Validate and compile]
    B --> C[Immutable release]
    C --> D[Resolver]
    E[Retailer category and field mappings] --> D
    F[Text and visual observations] --> D
    D --> G[Category and applicability]
    G --> H[Value selection and conflict checks]
    H --> I[Versioned decisions]
    I --> J[Search and catalog export]
    I --> K[Review queue]
    K --> L[Product correction or proposed rule change]
    L --> A
```

The ontology defines meaning and valid relationships. Model adapters supply observations. The resolver is deterministic for a fixed input, policy and release. The product repository owns persistence. Both Django and background jobs call the same resolver. Image retrieval and model inference stay outside the ontology process logic.

## Definition model

Author reviewed JSON in Git initially. Compile into read-only indexes once per release. IDs are permanent lowercase ASCII identifiers. Labels and paths can change. Never infer a parent by splitting an ID on underscores.

| Record | Required fields | Rule |
|---|---|---|
| Release | schema_version, release, content_digest, status | Published content is immutable. Compute SHA-256 on canonical UTF-8 JSON excluding digest and deployment metadata |
| Category | id, labels, parent_id | One navigation parent, nullable at roots. Separate related categories from inheritance |
| Attribute | id, labels, cardinality, scope | One or many values per product, variant or component. Start with enumerated values |
| Value | id, attribute_id, labels, status | Exactly one owning attribute. Retired IDs remain readable |
| Lexeme | id, phrase, locale, target_id, field_scope, category_scope | One target per record. Multiple records may describe a documented ambiguity |
| Applicability | category_id, attribute_id, mode | Allowed, required or forbidden. Nearest explicit ancestor wins |
| Replacement | retired_id, successor_ids, migration_note | Splits require re-evaluation. Never silently choose a successor |
| Retailer mapping | tenant_id, channel_id, external_id, internal_id, mapping_version | Separate from shared definitions. Explicitly scope by tenant and channel |

The compatibility fixture retains the two legacy roots, single parent pointers, direct lexical mappings and term-level language sets. The target schema separates the navigation tree from attribute ownership. Keep the synthetic attribute root for old API displays. Do not infer a specific alias language from a set attached to a whole term.

### Example target records

Illustrative fragment. Referenced parent categories and other attributes are defined elsewhere.

```json
{
  "categories": [
    {"id":"shirt","labels":{"en":"Shirt"},"parent_id":"upper_body"},
    {"id":"sneakers","labels":{"en":"Sneakers"},"parent_id":"footwear"}
  ],
  "attributes": [
    {"id":"sleeve_length","labels":{"en":"Sleeve length"},"cardinality":"one","scope":"product"}
  ],
  "values": [
    {"id":"sleeve_length_short_sleeve","attribute_id":"sleeve_length","labels":{"en":"Short sleeve"},"status":"active"}
  ],
  "lexemes": [
    {"id":"half_sleeve_en","phrase":"half sleeve","locale":"en","target_id":"sleeve_length_short_sleeve","field_scope":["title","description"],"category_scope":["upper_body"]}
  ],
  "applicability": [
    {"category_id":"upper_body","attribute_id":"sleeve_length","mode":"allowed"},
    {"category_id":"footwear","attribute_id":"sleeve_length","mode":"forbidden"}
  ]
}
```

### Compilation and lookup

1. Reject duplicate JSON keys, duplicate IDs, unsupported schema versions, missing references, wrong target types, cycles and contradictory rules at the same scope. Report record ID, field and reason.
2. Normalize phrases with Unicode NFKC, case folding and consistent separators. Preserve original evidence offsets. Keep fractions such as 3/4 intact. Match complete token sequences in a phrase trie with no three-word limit.
3. Build ID, children, ancestor, attribute-value and effective applicability indexes. Compile phrase candidates by language and field. Reject unresolved collisions unless an explicit ambiguity policy exists. Sort output by stable IDs.
4. Use direct mappings for enumeration lookup. Avoid scanning every ontology node per token. Cache shared indexes by digest and customer mappings by tenant, channel and mapping version. Fail readiness on an invalid initial release. Keep serving the last valid release after a failed refresh.

## Decision rules

1. Resolve the retailer category using its scoped mapping. Preserve the external ID. When title and category evidence disagree, record both and request review before using category-dependent rules. Unknown categories permit only explicitly universal attributes.
2. Keep title, description, metadata and image evidence separate. Suppress negated mentions and references to other products. Prefer the longest phrase within a field. A generic sleeve mention cannot erase a concrete length.
3. Filter by applicability. A required but absent feature is missing. A forbidden feature is inapplicable. An unconfigured feature is unresolved. Preserve rejected evidence for diagnostics.
4. Merge agreeing evidence by value ID. Keep multiple materials. For a single-valued attribute, retain incompatible candidates for review instead of using input order. A verified correction wins within its declared product or variant scope.
5. Store model scores with model ID and calibration version. Leave confidence null for uncalibrated rules. Do not average unrelated scores. Material composition needs declared evidence or review.

| Input | Proposed behavior | Legacy behavior to preserve in compatibility mode |
|---|---|---|
| Jeans | Classify garment, require separate material evidence | Maps to denim |
| Ankle length | Prefer length_ankle_length when applicable | Maps to maxi |
| Short sleeve shirt with sleeve detail | Retain short sleeve | Retains short sleeve |
| Cotton and denim shirt | Keep both materials | Only denim recognized |
| Sneaker with sleeve packaging | Exclude garment sleeve attribute | Generic sleeve can be emitted |
| Long sleeve title, short sleeve description | Return conflict with both sources | Last distinct term wins |

## Persistence and service contract

Use PostgreSQL for operational data. Store published definitions by immutable digest, plus an active release pointer. Pin release, tenant mapping, policy and model versions when a job starts. Record input revision and image content hashes where available.

| Entity | Identity and behavior |
|---|---|
| Product | Unique tenant, channel and external product ID. Preserve retailer SKU separately |
| Variant | Product plus stable external variant ID. Never merge variants solely by matching names |
| Extraction run | Unique product or variant, input digest and full version bundle. Retry returns the same completed run |
| Observation | Run, source field or image reference, span or region, candidate, model version and score |
| Decision | Run, subject, attribute, selected value IDs, evidence IDs, status and reason |
| Correction | Tenant, reviewer, subject, prior decision, replacement, timestamp and rationale. Append only |

Commit decisions and update the current-result pointer atomically. Prevent stale jobs overwriting newer input revisions. Index current accepted values by tenant, attribute and value. Enforce tenant isolation in queries, background jobs, storage paths and caches. Use authenticated tenant context, never a caller-supplied tenant field alone. Keep raw catalog content out of logs.

Proposed Python interfaces for a new core/ontology package:

```python
compile_release(definitions) -> CompiledOntology
resolve_category(record, ontology, retailer_mapping) -> CategoryDecision
resolve_features(observations, category, ontology, policy) -> list[Decision]
diff_releases(previous, candidate) -> ChangeSet
```

Keep the six existing endpoints and response shapes during migration. Introduce a versioned extraction endpoint for multiple values and evidence. Example response fragment for a shirt:

```json
{
  "product_id":"P1001",
  "ontology_version":"1.0.0",
  "category_id":"shirt",
  "decisions":[
    {"attribute_id":"material","value_ids":["material_cotton","material_denim"],"status":"accepted","evidence_ids":["e1","e2"],"confidence":null},
    {"attribute_id":"sleeve_length","value_ids":[],"status":"review_required","reason":"conflicting_lengths","evidence_ids":["e3","e4"],"confidence":null}
  ]
}
```

The full run stores the referenced observations. Legacy search continues to accept exact feature pairs. Versioned search matches any accepted value inside one attribute and intersects criteria across attributes. Exclude unresolved candidates from standard search.

## Release lifecycle

Draft → validation → labeled replay → reviewer approval → limited rollout → active → retired. Patch releases change presentation only. Minor releases add compatible definitions. Major releases change existing meaning, hierarchy semantics or resolution behavior. Record a diff and replay results for every release. Treat normalization and model changes as independently versioned inputs.

Unknown phrases enter a tenant-scoped review queue with counts and redacted examples. Reviewers distinguish a product correction, private alias, shared synonym and new concept. Promote shared changes only after permission and regression review. Never write incoming feedback directly into the serving vocabulary.

Estimate affected products using changed term, category and evidence indexes. New terms may match previously ignored text, so use a retained token index or rescan permitted inputs. Run backfills in resumable chunks. Roll back by switching release and result pointers to compatible versions. Retain prior runs subject to customer retention requirements.

## Implementation order and release checks

1. **Compatibility loader.** Load the legacy fixture behind existing classes. Verify 66 IDs, all paths and direct mappings, 18 canonical terms, alias behavior, both roots and the previous seven mapping fixes. Keep existing behavior until parity is demonstrated.
2. **Strict schema and compiler.** Add invalid fixtures for cycles, duplicate IDs, missing parents, conflicting rules and ambiguous phrases. Confirm deterministic builds and rejection without partial activation.
3. **Category-aware resolver.** Label shirt and sneaker examples. Test the decision table, missing inputs, multiple materials, negation and source conflicts. Compare per-attribute precision, recall, abstention and review rate against the legacy engine on held-out retailer data.
4. **Persistence and API.** Test restart recovery, cross-worker reads, tenant isolation, variant separation, duplicate jobs, simultaneous updates and rollback. Verify old client response fixtures.
5. **Pilot.** Run candidate and current releases side by side without changing customer exports. Measure p95 latency, peak memory, throughput, review cost and cost per product on representative data. Agree on per-category acceptance thresholds with pilot customers before enabling automatic exports.

Open product decisions include first pilot categories, retailer export formats, accepted review workload, supported languages and retention periods. The examples above are engineering defaults for design review, not measured service guarantees.
