# Unknown-term discovery

Use discovery to find recurring gaps in a specific ontology release. It produces lexical candidates for review. A high count alone establishes neither fashion meaning nor an emerging market trend.

## Preview one product

Send a normal extraction request to `POST /api/extract/?discover=true`. Combine it with `&explain=true` to inspect the accepted feature evidence as well.

```json
{"product_id":"P1","product_name":"Balletcore floral dress"}
```

The additional `data.discovery` object contains the pinned version, digest and this observations array.

```json
[{"phrase":"balletcore","field":"product_name","occurrences":1}]
```

The existing endpoint still indexes the product in memory. Discovery adds no persistent evidence in this path. The default response remains unchanged.

## Scan a catalog

From the backend directory, use one **private, dedicated SQLite file per catalog and tenant**. Supply a CSV with a header or JSON Lines with one product per line. For example, save these rows as `sample.jsonl` outside the repository.

```jsonl
{"product_id":"A","retailer_name":"Shop A","product_name":"Lantern sleeve cotton shirt"}
{"product_id":"B","retailer_name":"Shop B","product_name":"White lantern-sleeve blouse"}
{"product_id":"C","retailer_name":"Shop B","product_name":"Balletcore floral dress"}
```

Replace the example paths with private locations. Both commands default to the active ontology. Use the same version on both to reproduce a scan.

```sh
python -m core.ontology.cli discover ../../sample.jsonl --store ../../catalog.sqlite3 --version 0.4.0
python -m core.ontology.cli candidates --store ../../catalog.sqlite3 --version 0.4.0 --min-products 2 --limit 50
```

The sample surfaces `lantern_sleeve` in two distinct products, one blouse and one shirt. It also surfaces `lantern` as a single word. Lower the threshold to one to see `balletcore`. The JSON report separates field mentions, product count, distinct named retailers and category counts. Products with unknown or conflicting categories have separate buckets. Ranking uses product count, retailer count, multiword preference and alphabetical order. The limit ranges from 1 to 1000.

## Evidence and correction rules

- A product needs a nonempty `product_id` or `product_Id`. Keep identifiers as strings when leading zeros matter. Product identity uses channel_id or channel_Id plus product ID. Without a channel the retailer name is used, then an empty namespace. Supply stable channels when names vary.
- Each row replaces prior observations for its identity and ontology digest, even when the replacement contains zero unknown phrases. Within a file the final row wins. Repeating a term increases occurrences, never product support. rows_processed counts input rows. One invalid identity or malformed input rolls back the scan transaction.
- Input is streamed. Each scan holds one SQLite write transaction. Use one writer and partition very large imports if needed. An incremental import leaves omitted products intact. For a full replacement or a changed discovery algorithm, scan into a fresh file. There is no automatic migration of candidate evidence between releases. An empty result can also mean that the specified version has never been scanned.
- Only normalized phrases, source field names, category context, release digest, counts and hashed identity keys are stored. Hashes are linkable and phrases can still contain sensitive text. Use approved catalog data, restricted storage and an explicit retention policy. Keep raw input, database files and exported reports outside source control and container builds.

## Detection boundaries

The extractor processes product_name, category_name, description and meta_info independently. It masks known category and feature spans, supplied brand and identifier phrases and common catalog noise. It uses Unicode normalization, short token windows and selected fashion words to capture a modifier next to a familiar term. For example, sleeve alone is known while lantern sleeve may be new. Candidates can overlap. Non-string fields are skipped. English stop words and suffix rules are heuristics. Numeric styles, unfamiliar languages and long phrases need additional review.

Use [semantic clustering](SEMANTIC_CLUSTERING.md) to group related candidates for review. Discovery itself has no model score, time-series inference, cross-customer learning or automatic publication. Review candidates against source products before adding vocabulary through the [release process](ONTOLOGY_RELEASES.md).
