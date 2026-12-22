# Ontology release guide

The [manifest](../core/ontology/releases/manifest.json) pins a version and records a SHA-256 digest for each published definition. Versions 0.1.0 through 0.4.0 came from the Git commits listed there. The historical imports predate the compatibility gates. The initial active version is 0.4.0.

## Review a change

Run from the backend directory. Use a trusted checkout and the project Python environment. Edit [the draft](../core/ontology/definitions/ontology.json) and increment its release number. Workers ignore unpublished edits.

```sh
python -m core.ontology.cli history
python -m core.ontology.cli verify
python -m core.ontology.cli diff 0.3.0 0.4.0
python -m core.ontology.cli diff 0.4.0 core/ontology/definitions/ontology.json
python -m core.ontology.cli impact 0.4.0 core/ontology/definitions/ontology.json products.jsonl
python manage.py test api.test_resolution core.ontology
```

The first argument to diff or impact is a registered release. The second can be a registered release or a JSON draft. For an isolated rehearsal, copy the entire releases directory and place `--directory PATH` before the command name. The tests exercise the bundled registry by default.

Impact reads one JSON object per line with product_id and the same title, description, metadata and category fields used by extraction. For example, comparing 0.3.0 to 0.4.0 with these rows reports A and skips B.

```jsonl
{"product_id":"A","product_name":"Cotton shirt"}
{"product_id":"B","product_name":"Floral shirt"}
```

Output contains the supplied ID and changed fields only. Include previously untagged products since new phrases can match them. The comparison streams rows through both snapshots using today's resolver. It compares accepted values, terms, category evidence, decisions and display paths. It ignores release metadata and never writes to the catalog. Use separate inputs per tenant and channel. A nonzero exit means the report may be incomplete. This cannot reproduce past model or code behavior without those artifacts.

## Version policy

| Minimum bump | Examples |
|---|---|
| Patch | Correct a value label without changing phrase ownership |
| Minor | Add vocabulary or a new category without invalidating an existing mapping |
| Major | Remove an alias, retire a concept, reparent a node, change a target, change effective rules or introduce a required or forbidden attribute on an existing category |

The check compares against the highest published version, even after rollback. A newer compatible release may still affect matches through longer phrases. Inspect the replay before activation. Reports list added and removed keys and before/after values for modifications. Effective rule keys use category.attribute and include inherited changes. A removed concept is retired in the manifest. Its old release stays readable. The publisher rejects reuse of retired IDs and changes to the kind of an existing concept. For a split, allocate new IDs and document how to re-evaluate existing rows in the migration note. Successor mappings are manual.

## Publish and roll back

Illustrative commands for a new 0.5.0 draft follow. Only run activation after reviewing results. Replace the notes with the actual change and review reference.

```sh
python -m core.ontology.cli publish core/ontology/definitions/ontology.json --note "Add reviewed synonyms"
python -m core.ontology.cli verify
python -m core.ontology.cli activate 0.5.0 --note "Pilot replay accepted"
python -m core.ontology.cli rollback 0.4.0 --note "Restore previous rules after review"
```

Publish creates a snapshot without switching traffic. Activation and rollback replace the manifest atomically on one filesystem. Commit the manifest and new snapshot together. Deploy the registry and restart workers. An extractor already in memory stays pinned. Confirm `data.resolution.ontology_version` and `ontology_digest` through `POST /api/extract/?explain=true`. Restarting clears the current in-memory search store. Reingest the intended products. Rollback does not restore product records, model versions or application code.

## Operational limits

- The registry is an offline, single-writer tool. It requires write access only for publication and activation. Serve read-only copies. A stale .writer.lock after a crash requires confirming the writer stopped before removal. An interrupted publication can be retried with identical content.
- The digest covers the full UTF-8 JSON document with sorted object keys, compact separators and preserved list order. Reformatting whitespace is safe. The checksum detects a mismatch against a trusted manifest. A party able to edit both files can replace both. Protect the repository and release permissions.
- These gates enforce structural compatibility. They cannot judge fashion semantics, verify accuracy, prevent a reviewer from approving a poor change or coordinate a multi-worker rollout. No API endpoint writes releases.
