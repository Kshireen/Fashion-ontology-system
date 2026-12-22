# Reviewing related fashion phrases

Phase 1.9 groups the [discovery report](UNKNOWN_TERM_DISCOVERY.md) for one catalog and release. Use the result to prioritize human review or run the [proposal generator](ONTOLOGY_PROPOSALS.md) on the same store. Similar phrases can describe different properties or claims. A group does not create synonyms, alter the ontology or change extraction.

## Run locally

Use the backend directory and a virtual environment. Install the optional CPU dependencies and download the [MiniLM model](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2/tree/1110a243fdf4706b3f48f1d95db1a4f5529b4d41) once. The setup command fetches two files totaling about 91 MB. It checks SHA-256 digests. Choose a private model directory outside tracked files. The example uses the ignored virtual environment.

```sh
python -m pip install -r requirements-clustering.txt
python -m core.ontology.embeddings .venv/models/minilm
python -m core.ontology.cli clusters --store ../../catalog.sqlite3 --version 0.4.0 --model-dir .venv/models/minilm --min-products 2 --limit 50 --threshold 0.75
```

Run discovery first to populate the store. The clustering command reads only the selected release's ranked candidates. It verifies local files on startup, executes on CPU and prints JSON. It never downloads a model during inference. No customer text leaves the process for inference. Keep the report private because it contains candidate phrases and aggregate catalog counts.

## Read the report

Each group lists original candidate counts, a representative, comparisons with the representative and the weakest pair. The representative has the widest product support, then retailer support, then alphabetical priority. It is a convenient review label. Never sum member counts as distinct products because nested phrases can come from one listing.

Ungrouped candidates include a reason and their highest-scoring comparison where available. An incomplete group means a close neighbor joined a group containing at least one incompatible phrase. Unsupported text stays in the report for manual review.

### Scoring and safeguards

1. Replace underscores with spaces. Encode in batches of 32 using the pinned tokenizer and ONNX model. Mean-pool with the attention mask and L2-normalize the vectors. Exclude phrases containing unknown tokens or truncated beyond the 128-token budget.
2. Weight embedding cosine by 0.80, token-set Jaccard similarity by 0.10 and category cosine by 0.10. Wording excludes a shared fashion head such as sleeve. Each product category contributes counts to itself and its immediate parent, excluding the generic root. Unknown or conflicting category evidence supplies no category count. Missing context uses a neutral 0.5 and appears as null in comparisons.
3. Block incompatible fashion heads, disjoint observed category contexts, likely standalone fragments and cosine below 0.70. Lowering the combined threshold does not bypass these checks.
4. Process eligible pairs in descending score order. Merge only if every cross-pair qualifies. This prevents a chain of weakly related neighbors from becoming one cluster. Ties use lexical order. Repeating with identical inputs and the same runtime should preserve grouping.

The score is a heuristic, not a probability. The default threshold of 0.75 needs evaluation on expert-labeled pairs. A shared category can support a pairing but cannot distinguish synonyms from stronger or weaker performance claims. For example, rainproof and waterproof require review. Multilingual support is limited even when a word tokenizes successfully.

### Scope and verification

Pairwise comparisons grow quadratically. The default window is 50 phrases. The hard limit of 500 gives 124,750 distinct pairs. Increasing the window can change membership. This is a ranked shortlist, not a full-catalog clustering job. Grouping uses phrases and category counts only. Visual evidence, proposal generation and publication are separate steps.

Set the environment variable `MINILM_DIR` to the downloaded folder before running `python manage.py test api.test_resolution core.ontology` to include real inference. Other tests use controlled scores to verify policy independently of the model. The integration fixture covers three lantern-sleeve variants, unrelated phrases, unsupported scripts and unchanged SQLite evidence.
