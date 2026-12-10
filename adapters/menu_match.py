"""Menu normalization, exact lookup, and conservative candidate generation.

The menu JSON is authoritative. Only exact canonical names/aliases produce a
resolved item_id; fuzzy and embedding results are suggestions for NLU/clarification.
"""
from __future__ import annotations

import json
import os
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from typing import Any

from core.types import MatchResult, MenuCandidate


MENU_PATH = Path(__file__).resolve().parents[1] / "menu.json"
MODEL_NAME = "intfloat/multilingual-e5-small"
DEFAULT_FUZZY_THRESHOLD = 0.55
DEFAULT_SEMANTIC_THRESHOLD = 0.45
DEFAULT_CANDIDATE_LIMIT = 5


def normalize_menu_name(text: str) -> str:
    """Fold width/case and remove whitespace/punctuation, preserving all words."""
    if not isinstance(text, str):
        return ""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return "".join(
        char for char in normalized
        if not char.isspace() and not unicodedata.category(char).startswith("P")
    )


def build_name_index(menu: dict[str, Any]) -> tuple[dict[str, tuple[str, ...]], dict[str, dict[str, Any]]]:
    """Build normalized name/alias keys while retaining collisions as ambiguity."""
    ids_by_name: dict[str, set[str]] = {}
    items_by_id: dict[str, dict[str, Any]] = {}
    for item in menu.get("items", []):
        item_id = item.get("id")
        if not isinstance(item_id, str):
            continue
        items_by_id[item_id] = item
        for name in [item.get("name", ""), *(item.get("aliases") or [])]:
            key = normalize_menu_name(name)
            if key:
                ids_by_name.setdefault(key, set()).add(item_id)
    return (
        {key: tuple(sorted(item_ids)) for key, item_ids in ids_by_name.items()},
        items_by_id,
    )


@lru_cache(maxsize=1)
def _load_e5_model():
    """Load the optional embedding model only when semantic fallback is requested."""
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(MODEL_NAME)


class MenuMatcher:
    def __init__(
        self,
        menu: dict[str, Any] | None = None,
        *,
        fuzzy_threshold: float = DEFAULT_FUZZY_THRESHOLD,
        semantic_threshold: float = DEFAULT_SEMANTIC_THRESHOLD,
        candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
        enable_embeddings: bool | None = None,
        embedder: Any | None = None,
    ):
        if menu is None:
            menu = json.loads(MENU_PATH.read_text(encoding="utf-8-sig"))
        if candidate_limit < 1:
            raise ValueError("candidate_limit must be at least 1")
        if not 0 <= fuzzy_threshold <= 1 or not 0 <= semantic_threshold <= 1:
            raise ValueError("similarity thresholds must be between 0 and 1")

        self.menu = menu
        self.name_index, self.items_by_id = build_name_index(menu)
        self.fuzzy_threshold = fuzzy_threshold
        self.semantic_threshold = semantic_threshold
        self.candidate_limit = candidate_limit
        self.enable_embeddings = (
            os.getenv("ORDER_BOT_MENU_EMBEDDINGS", "0") == "1"
            if enable_embeddings is None else enable_embeddings
        )
        self.embedder = embedder
        self._semantic_entries = None
        self._semantic_vectors = None

    def _allowed_ids(self, candidates: list[MenuCandidate] | None) -> set[str]:
        if candidates is None:
            return set(self.items_by_id)
        if isinstance(candidates, str):
            candidates = [candidates]  # type: ignore[list-item]
        ids = {
            candidate if isinstance(candidate, str) else getattr(candidate, "item_id", None)
            for candidate in candidates
        }
        return {item_id for item_id in ids if item_id in self.items_by_id}

    def _menu_candidate(
        self,
        item_id: str,
        score: float,
        method: str,
    ) -> MenuCandidate:
        item = self.items_by_id[item_id]
        return MenuCandidate(
            item_id=item_id,
            name=item["name"],
            aliases=tuple(item.get("aliases") or ()),
            score=round(float(score), 6),
            method=method,
        )

    def _exact_candidates(self, query: str, allowed_ids: set[str]) -> tuple[MenuCandidate, ...]:
        ids = tuple(item_id for item_id in self.name_index.get(normalize_menu_name(query), ()) if item_id in allowed_ids)
        return tuple(self._menu_candidate(item_id, 1.0, "exact") for item_id in ids)

    def _fuzzy_candidates(self, query: str, allowed_ids: set[str]) -> list[MenuCandidate]:
        normalized_query = normalize_menu_name(query)
        if not normalized_query:
            return []
        best: dict[str, tuple[float, str]] = {}
        for item_id in allowed_ids:
            item = self.items_by_id[item_id]
            for name in [item["name"], *(item.get("aliases") or [])]:
                normalized_name = normalize_menu_name(name)
                if not normalized_name:
                    continue
                score = SequenceMatcher(None, normalized_query, normalized_name).ratio()
                if score < self.fuzzy_threshold:
                    continue
                if item_id not in best or score > best[item_id][0]:
                    best[item_id] = (score, name)
        ranked = sorted(best.items(), key=lambda row: (-row[1][0], row[0]))[: self.candidate_limit]
        return [self._menu_candidate(item_id, score, "fuzzy") for item_id, (score, _) in ranked]

    def _load_semantic_vectors(self):
        if self._semantic_vectors is not None:
            return
        model = self.embedder or _load_e5_model()
        entries = []
        for item_id, item in self.items_by_id.items():
            for name in [item["name"], *(item.get("aliases") or [])]:
                normalized = normalize_menu_name(name)
                if normalized:
                    entries.append((item_id, name, f"passage: {normalized}"))
        vectors = model.encode(
            [entry[2] for entry in entries],
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        self._semantic_entries = entries
        self._semantic_vectors = vectors
        self.embedder = model

    def _semantic_candidates(self, query: str, allowed_ids: set[str]) -> list[MenuCandidate]:
        if not self.enable_embeddings or not normalize_menu_name(query):
            return []
        try:
            self._load_semantic_vectors()
            query_vector = self.embedder.encode(
                [f"query: {normalize_menu_name(query)}"],
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            )[0]
            scores = self._semantic_vectors @ query_vector
        except Exception:
            # Optional model/download failures fall back to lexical candidates safely.
            return []

        best: dict[str, float] = {}
        for (item_id, _name, _passage), value in zip(self._semantic_entries, scores):
            score = float(value)
            if item_id in allowed_ids and score >= self.semantic_threshold:
                best[item_id] = max(score, best.get(item_id, -1.0))
        ranked = sorted(best.items(), key=lambda row: (-row[1], row[0]))[: self.candidate_limit]
        return [self._menu_candidate(item_id, score, "embedding") for item_id, score in ranked]

    def candidates(self, query: str) -> list[MenuCandidate]:
        """Provide exact results first, then ranked suggestions for NLU to inspect."""
        result = self.resolve(query)
        return list(result.candidates) if result is not None else []

    def resolve(
        self,
        query: str,
        candidates: list[MenuCandidate] | None = None,
    ) -> MatchResult | None:
        """Resolve unique exact names; uncertain text returns candidates with no id."""
        if not isinstance(query, str) or not query.strip():
            return None
        allowed_ids = self._allowed_ids(candidates)
        if not allowed_ids:
            return None

        exact = self._exact_candidates(query, allowed_ids)
        if len(exact) == 1:
            return MatchResult(query, exact[0].item_id, 1.0, "exact", exact, False)
        if len(exact) > 1:
            return MatchResult(query, None, 1.0, "ambiguous_exact", exact, True)

        fuzzy = self._fuzzy_candidates(query, allowed_ids)
        semantic: list[MenuCandidate] = []
        if self.enable_embeddings and (not fuzzy or fuzzy[0].score < 0.82):
            semantic = self._semantic_candidates(query, allowed_ids)

        # Scores from edit distance and embeddings are not directly comparable.
        # Preserve lexical order, then append new semantic-only candidates.
        combined = list(fuzzy)
        seen = {candidate.item_id for candidate in combined}
        combined.extend(candidate for candidate in semantic if candidate.item_id not in seen)
        combined = combined[: self.candidate_limit]
        if not combined:
            return None

        primary = combined[0]
        return MatchResult(
            query=query,
            item_id=None,
            confidence=primary.score,
            method=primary.method,  # type: ignore[arg-type]
            candidates=tuple(combined),
            needs_confirmation=True,
        )


_default_matcher = MenuMatcher()


def candidates(query: str) -> list[MenuCandidate]:
    """Default menu port implementation."""
    return _default_matcher.candidates(query)


def resolve(query: str, candidates: list[MenuCandidate] | None = None) -> MatchResult | None:
    """Default safe resolver; fuzzy/embedding hits remain unconfirmed candidates."""
    return _default_matcher.resolve(query, candidates)
