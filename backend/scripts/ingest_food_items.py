from __future__ import annotations

import argparse
import logging
import os
from typing import Any

from datasets import load_dataset

from database import get_supabase_admin_client
from rag.embeddings import EMBEDDING_MODEL, build_food_embedding_text, embed_texts

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger("food-ingestion")

DATASET_ID = "thebarbellcrew/indian-food-nutrition-5k"
DATASET_URL = f"https://huggingface.co/datasets/{DATASET_ID}"
DATASET_LICENSE = "MIT"


def _number(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _first(record: dict[str, Any], *keys: str) -> Any:
    normalized = {str(key).lower(): value for key, value in record.items()}
    for key in keys:
        if key.lower() in normalized:
            return normalized[key.lower()]
    return None


def _strings(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [str(entry).strip() for entry in value if entry is not None and str(entry).strip()]
    return [str(value).strip()]


def normalize_record(record: dict[str, Any]) -> dict[str, Any] | None:
    source_id = _first(record, "id")
    name = _first(record, "name", "item_name", "food_name")
    if not name or not str(name).strip():
        return None

    name = str(name).strip()
    aliases = _strings(_first(record, "aliases"))
    hindi_name = _first(record, "hindiName", "hindi_name")
    if hindi_name and str(hindi_name).strip().lower() != name.lower():
        aliases.append(str(hindi_name).strip())
    aliases = list(dict.fromkeys(alias for alias in aliases if alias.lower() != name.lower()))

    servings = _first(record, "servings", "serving_options")
    if not isinstance(servings, list):
        servings = []

    diet = _first(record, "diet")
    if isinstance(diet, str):
        diet = diet.strip().lower()
        diet = {"veg": "vegetarian", "non-veg": "non_vegetarian"}.get(diet, diet)

    return {
        "source": DATASET_ID,
        "source_food_id": str(source_id or name).strip(),
        "item_name": name,
        "aliases": aliases,
        "category": _first(record, "category"),
        "cuisine": "Indian",
        "diet": diet,
        "calories_per_100g": _number(_first(record, "calories", "calories_per_100g")),
        "protein_g_per_100g": _number(_first(record, "protein", "protein_g", "protein_g_per_100g")),
        "carbs_g_per_100g": _number(_first(record, "carbs", "carbs_g", "carbs_g_per_100g")),
        "fat_g_per_100g": _number(_first(record, "fat", "fat_g", "fat_g_per_100g")),
        "fiber_g_per_100g": _number(_first(record, "fiber", "fiber_g", "fiber_g_per_100g")),
        "serving_options": servings,
        "source_url": DATASET_URL,
        "data_license": DATASET_LICENSE,
    }


def _batches(rows: list[dict[str, Any]], size: int):
    for offset in range(0, len(rows), size):
        yield rows[offset : offset + size]


def ingest(limit: int | None, batch_size: int, skip_embeddings: bool) -> None:
    if not os.getenv("SUPABASE_SERVICE_ROLE_KEY"):
        raise RuntimeError(
            "Set SUPABASE_SERVICE_ROLE_KEY before ingesting shared food data."
        )

    logger.info("Loading Hugging Face dataset %s", DATASET_ID)
    dataset = load_dataset(DATASET_ID, split="train")
    rows = [normalize_record(row) for row in dataset]
    rows = [row for row in rows if row is not None]
    if limit is not None:
        rows = rows[:limit]
    if not rows:
        raise RuntimeError("No usable food records were found in the dataset.")

    supabase = get_supabase_admin_client()
    processed = 0

    for batch in _batches(rows, batch_size):
        if not skip_embeddings:
            texts = [build_food_embedding_text(row) for row in batch]
            vectors = embed_texts(texts)
            for row, text, vector in zip(batch, texts, vectors):
                row["embedding_text"] = text
                row["embedding"] = vector
                row["embedding_model"] = EMBEDDING_MODEL

        supabase.table("food_items").upsert(
            batch,
            on_conflict="source,source_food_id",
        ).execute()

        processed += len(batch)
        logger.info("Upserted %d / %d records", processed, len(rows))

    logger.info("Completed ingestion of %d food records.", processed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest the Indian Food Nutrition 5K dataset.")
    parser.add_argument("--limit", type=int, default=None, help="Optional row limit for a smoke test.")
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--skip-embeddings", action="store_true")
    args = parser.parse_args()

    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive.")
    if not 1 <= args.batch_size <= 100:
        parser.error("--batch-size must be between 1 and 100.")

    ingest(args.limit, args.batch_size, args.skip_embeddings)
