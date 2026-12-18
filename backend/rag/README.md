# OptiMeal RAG

OptiMeal uses Gemini embeddings and Supabase PostgreSQL/pgvector. Retrieval
has two separate scopes:

- `menu_items`: purchasable candidates from the one menu requested by the user.
- `food_items`: shared food/nutrition reference data ingested from Hugging Face.

Menu prices and estimated nutrition are taken from the user's own menu rows.
Global food records are reference context, never purchasable items.

## Environment

Configure these variables in the backend:

- `GEMINI_API_KEY`
- `EMBEDDING_MODEL=gemini-embedding-001` (optional)
- `EMBEDDING_DIM=768` (optional; must match the Supabase vector columns)
- `SUPABASE_URL`
- `SUPABASE_KEY`
- `SUPABASE_SERVICE_ROLE_KEY` (required for one-time import/backfill scripts)

Keep the service-role key on the backend only. Do not expose it via a
`NEXT_PUBLIC_` variable.

## Ingest the food dataset

From `backend/`:

    uv pip install datasets
    uv run python scripts/ingest_food_items.py --limit 100

The limit is intended for a small smoke test. Remove `--limit 100` to ingest
the full dataset. Re-running the importer is idempotent because rows are
upserted on `source,source_food_id`.

## Backfill existing user menus

After adding the vector columns in Supabase:

    uv run python scripts/backfill_menu_embeddings.py

Newly uploaded menu items are embedded during upload. If the embedding
provider is unavailable, uploads continue without vectors and the backfill
script can populate the missing vectors later.

## RPC functions

The recommendation endpoint calls:

- `match_menu_items(query_embedding, requested_menu_id, match_count)`
- `match_food_items(query_embedding, match_count)`

The menu RPC must filter on `menu_items.menu_id`; the global food RPC
searches `food_items`. If either RPC is missing during rollout, the endpoint
logs the issue and continues with the selected menu's structured rows.
