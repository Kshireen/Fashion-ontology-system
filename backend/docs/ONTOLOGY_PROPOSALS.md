# Generating ontology proposals

Use this offline command to turn one catalog's [discovery evidence](UNKNOWN_TERM_DISCOVERY.md) into reviewable additions to a specific [ontology release](ONTOLOGY_RELEASES.md). The command runs [semantic clustering](SEMANTIC_CLUSTERING.md) locally, then applies deterministic placement rules. It prints JSON to standard output. It does not write to the registry, change the draft, store approvals or modify the catalog.

## Run a review batch

Run from the backend directory with the optional clustering dependencies and verified MiniLM files. Use separate private paths per merchant catalog. The example assumes a 0.4.0 baseline and a catalog outside the checkout.

```sh
python -m core.ontology.cli discover ../../products.jsonl --store ../../catalog.sqlite3 --version 0.4.0
python -m core.ontology.cli proposals --store ../../catalog.sqlite3 --version 0.4.0 --model-dir .venv/models/minilm --min-products 2 --limit 50 --threshold 0.75
```

The first command refreshes discovery evidence. A store created before Phase 1.10 can still be read. Its historical category observations lack full-label evidence. Reingesting the original listings adds the exact-label flag in the existing transaction. A phrase counts as a full label only if it equals the entire normalized category_name. Longer labels containing that phrase do not qualify.

The second command processes at most 500 ranked candidates. Save its output in a private location if you need a durable record. The report can contain sensitive catalog terminology. The release digest pins the comparison baseline. Do not combine reports across merchants.

## How a candidate becomes a draft

Every contributing phrase needs at least two distinct listings, even when the discovery threshold is lower. Each observation must resolve to a known category. A standalone phrase can qualify independently of a cluster. A semantic score alone never authorizes an edit.

| Type | Required evidence | Suggested change |
|---|---|---|
| new_attribute_value | An observed modifier and supported fashion head, with an allowed or required rule in every observed category | Add a value node and a term. A matching shaped variant can become an alias |
| new_alias | Removing shaped from a phrase resolves to a known value under the same applicable attribute | Extend that term's aliases |
| new_category | One repeated full label and one resolved category across the observations | Add a child under the inferred parent, inheriting its rules |

The initial English placement rules cover sleeve shape, collar, neckline, toe shape, leg shape, strap type, pattern and fit. They are heuristics. Check whether sleeve language indicates length or shape and whether a proposed category is really a synonym. The default language tag `und` means undetermined. Verify language and merchant-specific usage before promotion.

For example, the three phrases lantern sleeve, lantern-shaped sleeve and voluminous lantern sleeve can supply evidence for this patch. Voluminous is retained in the evidence because collapsing it may remove a useful distinction.

```json
{
  "concepts": {
    "sleeve_shape_lantern": {
      "kind": "value", "label": "Lantern", "parent": "sleeve_shape", "lexical_mappings": []
    }
  },
  "terms": {
    "lantern_sleeve": {
      "target": "sleeve_shape_lantern", "aliases": ["lantern_shaped_sleeve"], "languages": ["und"]
    }
  }
}
```

## Read the output

- Each draft is pending_review. Its ID hashes the base release digest and patch, so more observations supporting the same change do not generate a new identity. Store the catalog scope alongside the ID. A new baseline produces a different ID.
- The evidence lists per-phrase support, retailers, fields, categories and exact-label counts. Do not sum member support because listings can contribute to several phrases. Observed categories describe evidence only. A new value under a shared attribute can affect other categories.
- A preview compiles the patch on an isolated copy and checks the semantic diff for breaking changes. Its digest includes the unchanged baseline version. It will differ once a new version is assigned. Previews are independent. A set of approved changes needs another combined validation and impact analysis.
- Deferred groups list their phrases and reason. Signals such as unknown categories, insufficient support, identifier collisions, competing placements, unsupported tokens and missing attribute anchors require further investigation. A repeated aesthetic or a strong pairing such as rainproof and waterproof can remain deferred.

Review against original listings before accepting any change. This stage does not assess accuracy, grant approval, add new attribute families, publish releases or backfill products.
