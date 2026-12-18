from __future__ import annotations

import argparse
import logging
import os
from typing import Any

from database import get_supabase_admin_client
from rag.embeddings import EMBEDDING_MODEL, build_menu_embedding_text, embed_texts

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger("menu-embedding-backfill")


def backfill(batch_size: int) -> None:
    if not os.getenv("SUPABASE_SERVICE_ROLE_KEY"):
        raise RuntimeError(
            "Set SUPABASE_SERVICE_ROLE_KEY before backfilling existing menu items."
        )

    supabase = get_supabase_admin_client()
    processed = 0

    while True:
        response = (
            supabase.table("menu_items")
            .select("id,item_name,est_calories,est_protein_g,est_carbs_g,est_fats_g")
            .is_("embedding", "null")
            .order("id")
            .limit(batch_size)
            .execute()
        )
        rows: list[dict[str, Any]] = getattr(response, "data", None) or []
        if not rows:
            break

        texts = [build_menu_embedding_text(row) for row in rows]
        vectors = embed_texts(texts)

        for row, text, vector in zip(rows, texts, vectors):
            (
                supabase.table("menu_items")
                .update({
                    "embedding": vector,
                    "embedding_text": text,
                    "embedding_model": EMBEDDING_MODEL,
                })
                .eq("id", row["id"])
                .execute()
            )

        processed += len(rows)
        logger.info("Backfilled %d menu items", processed)

    logger.info("Completed backfill of %d menu items.", processed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate embeddings for existing menu items.")
    parser.add_argument("--batch-size", type=int, default=50)
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 100:
        parser.error("--batch-size must be between 1 and 100.")
    backfill(args.batch_size)
