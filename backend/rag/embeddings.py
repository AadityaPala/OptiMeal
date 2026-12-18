from __future__ import annotations

import os
from functools import lru_cache
from typing import Any, Iterable

from google import genai
from google.genai import types

EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001")
EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "768"))
EMBEDDING_BATCH_SIZE = 64


@lru_cache(maxsize=1)
def _client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is required for embedding generation.")
    return genai.Client(api_key=api_key)


def _clean_values(values: Iterable[Any]) -> list[str]:
    return [
        str(value).strip()
        for value in values
        if value is not None and str(value).strip()
    ]


def build_menu_embedding_text(item: dict[str, Any]) -> str:
    """Create a semantic document from one uploaded menu item."""
    parts = [
        f"Food item: {item.get('item_name', '')}",
        f"Estimated calories: {item.get('est_calories', 'unknown')} kcal",
        f"Protein: {item.get('est_protein_g', 'unknown')} g",
        f"Carbohydrates: {item.get('est_carbs_g', 'unknown')} g",
        f"Fat: {item.get('est_fats_g', 'unknown')} g",
    ]
    return "\n".join(parts)


def build_food_embedding_text(item: dict[str, Any]) -> str:
    """Create a semantic document from a normalized global food record."""
    aliases = _clean_values(item.get("aliases") or [])
    servings = item.get("serving_options") or []
    serving_text = ", ".join(
        _clean_values(
            serving.get("label")
            for serving in servings
            if isinstance(serving, dict)
        )
    )
    parts = [
        f"Food: {item.get('item_name', '')}",
        f"Aliases: {', '.join(aliases)}" if aliases else "",
        f"Category: {item.get('category') or 'unknown'}",
        f"Diet: {item.get('diet') or 'unknown'}",
        f"Serving options: {serving_text}" if serving_text else "",
    ]
    return "\n".join(part for part in parts if part)


def embed_texts(
    texts: list[str],
    task_type: str = "RETRIEVAL_DOCUMENT",
) -> list[list[float]]:
    """Generate Gemini embeddings in bounded batches."""
    if not texts:
        return []
    if EMBEDDING_DIM < 1 or EMBEDDING_DIM > 3072:
        raise ValueError("EMBEDDING_DIM must be between 1 and 3072.")

    client = _client()
    vectors: list[list[float]] = []
    for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[start : start + EMBEDDING_BATCH_SIZE]
        response = client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=batch,
            config=types.EmbedContentConfig(
                task_type=task_type,
                output_dimensionality=EMBEDDING_DIM,
            ),
        )
        batch_embeddings = getattr(response, "embeddings", None) or []
        if len(batch_embeddings) != len(batch):
            raise RuntimeError(
                f"Gemini returned {len(batch_embeddings)} embeddings for {len(batch)} inputs."
            )
        for embedding in batch_embeddings:
            values = getattr(embedding, "values", None)
            if values is None or len(values) != EMBEDDING_DIM:
                raise RuntimeError(f"Expected an embedding with {EMBEDDING_DIM} dimensions.")
            vectors.append([float(value) for value in values])
    return vectors


def embed_query(query: str) -> list[float]:
    """Embed a user query using Gemini's retrieval-query task type."""
    cleaned = query.strip()
    if not cleaned:
        raise ValueError("Embedding query cannot be empty.")
    return embed_texts([cleaned], task_type="RETRIEVAL_QUERY")[0]
