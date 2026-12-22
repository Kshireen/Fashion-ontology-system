"""Resolve product evidence against one compiled ontology release."""

from .compiler import normalize


class ContextResolver:
    def __init__(self, release):
        self.release = release
        self.categories = release.category_phrases

    def _title_categories(self, text):
        # A category token can be part of a longer attribute phrase (cap sleeve).
        # Keep compatible overlaps such as hoop earrings and block heels.
        observations = {}
        for term, start, end in self.release.phrases.matches(text):
            attribute = self.release.concepts[self.release.targets[term]]["parent"]
            for index in range(start, end):
                observations[index] = (start, end, attribute)
        found = {}
        for category, start, end in self.categories.matches(text):
            overlap = observations.get(start)
            if overlap:
                left, right, attribute = overlap
                rule = self.release.policies[category].rules.get(attribute)
                if right >= end and (left < start or right > end) and (
                    rule is None or rule.mode == "forbidden"
                ):
                    continue
            found[category] = None
        return list(found)

    def resolve_category(self, product):
        evidence = {}
        external = str(product.get("category_id") or "")
        if external in self.release.policies:
            evidence["category_id"] = [external]
        for field in ("category_name", "product_name"):
            text = str(product.get(field) or "")
            # A reference to a second item is weak evidence for the primary category.
            if field == "product_name":
                text = normalize(text).split("_with_", 1)[0]
                matches = self._title_categories(text)
            else:
                matches = self.categories.extract(text)
            if matches:
                evidence[field] = matches

        candidates = {key for matches in evidence.values() for key in matches}
        # A retailer may provide an ancestor while the title identifies a leaf.
        for key in tuple(candidates):
            parent = self.release.policies[key].parent
            while parent is not None:
                candidates.discard(parent)
                parent = self.release.policies[parent].parent
        status = "unknown"
        if candidates:
            status = "resolved" if len(candidates) == 1 else "conflict"
        return {
            "id": next(iter(candidates)) if status == "resolved" else None,
            "status": status,
            "evidence": evidence,
        }

    def resolve(self, product, lexical_layer):
        category = self.resolve_category(product)
        policy = self.release.policies.get(category["id"])
        terms, observations = {}, {}
        for field in ("product_name", "description", "meta_info"):
            for term in lexical_layer.extract_terms(str(product.get(field) or "")):
                terms[term] = None
                target = self.release.targets.get(term)
                if target is None:
                    continue
                concept = self.release.concepts[target]
                if concept["kind"] != "value":
                    continue
                attribute = concept["parent"]
                observations.setdefault(attribute, {}).setdefault(target, []).append(
                    {"field": field, "term": term}
                )

        if policy:
            for attribute, rule in policy.rules.items():
                if rule.mode == "required":
                    observations.setdefault(attribute, {})

        features, decisions = {}, {}
        for attribute, evidence in observations.items():
            rule = policy.rules.get(attribute) if policy else None
            values = set(evidence)
            if len(values) > 1:
                values.discard("sleeve_length_unspecified")
            selected = None
            if category["status"] == "conflict":
                status, reason = "review_required", "category_conflict"
            elif rule and rule.mode == "forbidden":
                status, reason = "rejected", "forbidden_attribute"
            elif policy and not rule:
                status, reason = "review_required", "unconfigured_attribute"
            elif not values or (rule and rule.mode == "required"
                                and values == {"sleeve_length_unspecified"}):
                status, reason = "missing", "required_value_missing"
            elif len(values) > 1:
                status, reason = "review_required", "conflicting_values"
            else:
                selected = next(iter(values))
                features[attribute] = selected
                status = "accepted"
                reason = "applicable" if rule else "legacy_unscoped"
            decisions[attribute] = {
                "status": status, "reason": reason, "value_id": selected,
                "mode": rule.mode if rule else None,
                "source_category": rule.source_category if rule else None,
                "evidence": evidence,
            }
        return features, list(terms), {
            "ontology_version": self.release.release,
            "ontology_digest": self.release.digest,
            "category": category,
            "decisions": decisions,
        }
