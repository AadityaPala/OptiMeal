from __future__ import annotations

import logging
from typing import Any

from rag.embeddings import embed_query

logger = logging.getLogger(__name__)


def retrieve_menu_and_food(
    supabase: Any,
    menu_id: str,
    query: str,
    fallback_menu_items: list[dict[str, Any]],
    menu_match_count: int = 20,
    food_match_count: int = 6,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
    """
    Retrieve items from one selected menu and supporting records from the
    shared food catalog. Only IDs in the caller's ownership-checked menu
    rows are accepted from the vector RPC response.
    """
    fallback_by_id = {
        str(item.get("id")): item
        for item in fallback_menu_items
        if item.get("id") is not None
    }
    try:
        query_embedding = embed_query(query)
    except Exception:
        logger.exception("Could not generate RAG query embedding; using menu fallback.")
        return fallback_menu_items, [], False

    menu_candidates: list[dict[str, Any]] = []
    menu_search_succeeded = False
    try:
        response = supabase.rpc(
            "match_menu_items",
            {
                "query_embedding": query_embedding,
                "requested_menu_id": menu_id,
                "match_count": menu_match_count,
            },
        ).execute()
        matches = getattr(response, "data", None) or []
        menu_search_succeeded = True
        for match in matches:
            item = fallback_by_id.get(str(match.get("id")))
            if item is not None:
                menu_candidates.append(item)
    except Exception:
        logger.exception("Menu vector search failed; check match_menu_items.")

    if not menu_candidates:
        menu_candidates = fallback_menu_items

    food_references: list[dict[str, Any]] = []
    try:
        response = supabase.rpc(
            "match_food_items",
            {
                "query_embedding": query_embedding,
                "match_count": food_match_count,
            },
        ).execute()
        food_references = getattr(response, "data", None) or []
    except Exception:
        logger.warning("Global food retrieval unavailable; check match_food_items.", exc_info=True)

    return menu_candidates, food_references, menu_search_succeeded
