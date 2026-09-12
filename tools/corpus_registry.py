"""Versioned issuer identities for a multi-company controlled corpus.

``CorpusRegistry`` is the public seam for resolving a company name, ticker,
exchange identifier, or approved alias to one canonical issuer.  Retrieval,
planning, and presentation code must not maintain their own issuer maps.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

REGISTRY_SCHEMA_VERSION = 1
DEFAULT_REGISTRY_FILENAME = "corpus_registry.v1.json"


def _normalized(reference: str) -> str:
    return re.sub(r"\s+", "", reference).upper()


class IssuerProfile(BaseModel):
    """Canonical identity and approved lookup terms for one listed company."""

    model_config = ConfigDict(frozen=True)

    entity_id: str = Field(min_length=3, max_length=64)
    name: str = Field(min_length=2, max_length=100)
    ticker: str = Field(min_length=6, max_length=20)
    aliases: tuple[str, ...] = ()
    role: Literal["research_target", "comparable", "both"] = "research_target"

    @property
    def lookup_terms(self) -> tuple[str, ...]:
        code = self.ticker.split(".", 1)[0]
        return tuple(dict.fromkeys((self.name, self.ticker, code, self.entity_id, *self.aliases)))


class CorpusRegistry(BaseModel):
    """Resolve issuer identity without leaking company-specific constants.

    The registry rejects ambiguous aliases when it is loaded.  Callers can
    therefore treat ``resolve`` and ``match_text`` as deterministic operations.
    """

    model_config = ConfigDict(frozen=True)

    schema_version: Literal[1] = REGISTRY_SCHEMA_VERSION
    issuers: tuple[IssuerProfile, ...] = ()

    @model_validator(mode="after")
    def aliases_are_unambiguous(self) -> CorpusRegistry:
        owners: dict[str, str] = {}
        entity_ids: set[str] = set()
        for issuer in self.issuers:
            if issuer.entity_id in entity_ids:
                raise ValueError(f"重复的 entity_id：{issuer.entity_id}")
            entity_ids.add(issuer.entity_id)
            for term in issuer.lookup_terms:
                key = _normalized(term)
                owner = owners.get(key)
                if owner is not None and owner != issuer.entity_id:
                    raise ValueError(
                        f"公司别名存在歧义：{term} 同时属于 {owner} 与 {issuer.entity_id}"
                    )
                owners[key] = issuer.entity_id
        return self

    @classmethod
    def load(cls, path: Path) -> CorpusRegistry:
        """Load and validate one human-inspectable versioned registry."""

        source = Path(path)
        try:
            payload = json.loads(source.read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise FileNotFoundError(f"缺少公司注册表：{source}") from exc
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"公司注册表无法读取：{source}") from exc
        return cls.model_validate(payload)

    @classmethod
    def load_optional(cls, corpus_root: Path) -> CorpusRegistry:
        """Load the conventional registry or return an explicit empty registry."""

        path = Path(corpus_root) / DEFAULT_REGISTRY_FILENAME
        return cls.load(path) if path.is_file() else cls()

    def resolve(self, reference: str | None) -> IssuerProfile | None:
        """Resolve one exact name, code, ticker, identifier, or approved alias."""

        if not reference or not reference.strip():
            return None
        key = _normalized(reference)
        for issuer in self.issuers:
            if any(_normalized(term) == key for term in issuer.lookup_terms):
                return issuer
        return None

    def require(self, reference: str) -> IssuerProfile:
        """Resolve a company or raise an actionable configuration error."""

        issuer = self.resolve(reference)
        if issuer is None:
            raise KeyError(f"公司未登记：{reference}；请更新 {DEFAULT_REGISTRY_FILENAME}")
        return issuer

    def match_text(self, text: str) -> IssuerProfile | None:
        """Return one issuer only when the text identifies exactly one."""

        matches = self.match_all(text)
        return matches[0] if len(matches) == 1 else None

    def match_all(self, text: str) -> tuple[IssuerProfile, ...]:
        """Return every distinctly identified issuer in textual order."""

        matches: list[tuple[int, int, IssuerProfile]] = []
        compact = _normalized(text)
        for issuer in self.issuers:
            issuer_matches: list[tuple[int, int]] = []
            for term in issuer.lookup_terms:
                normalized_term = _normalized(term)
                if re.fullmatch(r"[A-Z0-9.\-]+", normalized_term):
                    found = re.search(
                        rf"(?<![A-Z0-9]){re.escape(normalized_term)}(?![A-Z0-9])",
                        compact,
                    )
                    position = found.start() if found else -1
                else:
                    position = compact.find(normalized_term)
                if position >= 0:
                    issuer_matches.append((position, len(normalized_term)))
            if issuer_matches:
                position, term_length = min(
                    issuer_matches,
                    key=lambda item: (item[0], -item[1]),
                )
                matches.append((position, -term_length, issuer))
        matches.sort(key=lambda item: (item[0], item[1], item[2].entity_id))
        return tuple(item[2] for item in matches)
