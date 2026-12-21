"""Build read-only indexes without retaining references to editable input."""

import unicodedata
from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .schema import validate_schema


def normalize(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    # Keep vowel signs and combining marks attached to their base letters.
    chars = []
    for char in text:
        if char.isalnum() or (chars and chars[-1] != "_" and unicodedata.category(char).startswith("M")):
            chars.append(char)
        elif chars and chars[-1] != "_":
            chars.append("_")
    return "".join(chars).rstrip("_")


@dataclass(frozen=True)
class PhraseIndex:
    owners: Mapping[str, str]
    edges: tuple[Mapping[str, int], ...]
    terminals: Mapping[int, str]

    def extract(self, text):
        words = normalize(text).split("_")
        found = {}
        start = 0
        while start < len(words):
            state = 0
            match = None
            end = start + 1
            for pos in range(start, len(words)):
                state = self.edges[state].get(words[pos])
                if state is None:
                    break
                if state in self.terminals:
                    match = self.terminals[state]
                    end = pos + 1
            if match is not None:
                found[match] = None
            start = end
        return list(found)


def compile_phrases(entries):
    owners = {}
    edges = [{}]
    terminals = {}
    for key, aliases in entries:
        for phrase in (key, *aliases):
            normalized = normalize(phrase)
            if not normalized:
                raise ValueError(f"terms.{key}: empty normalized phrase {phrase!r}")
            owner = owners.setdefault(normalized, key)
            if owner != key:
                raise ValueError(f"terms.{key}: {normalized!r} already belongs to {owner}")
            state = 0
            for word in normalized.split("_"):
                if word not in edges[state]:
                    edges[state][word] = len(edges)
                    edges.append({})
                state = edges[state][word]
            terminals[state] = key
    return PhraseIndex(MappingProxyType(owners), tuple(map(MappingProxyType, edges)),
                       MappingProxyType(terminals))


@dataclass(frozen=True)
class CompiledOntology:
    release: str
    concepts: Mapping[str, Mapping]
    terms: Mapping[str, Mapping]
    phrases: PhraseIndex
    targets: Mapping[str, str]


def _freeze_records(records):
    return MappingProxyType({
        key: MappingProxyType({
            field: tuple(value) if isinstance(value, list) else value
            for field, value in record.items()
        })
        for key, record in records.items()
    })


def compile_release(data):
    validate_schema(data)
    concepts = _freeze_records(data["concepts"])
    terms = _freeze_records(data["terms"])
    phrases = compile_phrases((k, t["aliases"]) for k, t in terms.items())
    # Direct concept IDs and canonical mappings are distinct from retail aliases.
    targets = {key: key for key in concepts}

    def bind(name, target):
        owner = targets.setdefault(name, target)
        if owner != target:
            raise ValueError(f"conflicting mapping {name!r}: {owner} and {target}")

    for key, node in concepts.items():
        for mapping in node["lexical_mappings"]:
            bind(mapping, key)
    for key, term in terms.items():
        bind(key, term["target"])
    return CompiledOntology(data["release"], concepts, terms, phrases, MappingProxyType(targets))
