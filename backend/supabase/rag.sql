-- OptiMeal RAG migration
-- Run this manually in the Supabase SQL Editor.
-- The application code expects 768-dimensional Gemini embeddings.

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

-- Global food dataset metadata and embedding fields.
ALTER TABLE public.food_items
    ADD COLUMN IF NOT EXISTS source TEXT,
    ADD COLUMN IF NOT EXISTS source_food_id TEXT,
    ADD COLUMN IF NOT EXISTS aliases TEXT[] DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS cuisine TEXT,
    ADD COLUMN IF NOT EXISTS fiber_g_per_100g NUMERIC,
    ADD COLUMN IF NOT EXISTS serving_options JSONB,
    ADD COLUMN IF NOT EXISTS source_url TEXT,
    ADD COLUMN IF NOT EXISTS data_license TEXT,
    ADD COLUMN IF NOT EXISTS embedding_text TEXT,
    ADD COLUMN IF NOT EXISTS embedding_model TEXT,
    ADD COLUMN IF NOT EXISTS embedding extensions.vector(768);

-- Required by the ingestion script's idempotent upsert.
CREATE UNIQUE INDEX IF NOT EXISTS food_items_source_source_food_id_uidx
    ON public.food_items (source, source_food_id);

-- Embeddings for each user's uploaded menu items.
ALTER TABLE public.menu_items
    ADD COLUMN IF NOT EXISTS embedding extensions.vector(768),
    ADD COLUMN IF NOT EXISTS embedding_text TEXT,
    ADD COLUMN IF NOT EXISTS embedding_model TEXT;

-- Vector indexes. HNSW is useful once the food catalog grows.
CREATE INDEX IF NOT EXISTS food_items_embedding_hnsw
    ON public.food_items
    USING hnsw (embedding extensions.vector_cosine_ops)
    WHERE embedding IS NOT NULL;

CREATE INDEX IF NOT EXISTS menu_items_embedding_hnsw
    ON public.menu_items
    USING hnsw (embedding extensions.vector_cosine_ops)
    WHERE embedding IS NOT NULL;

-- IMPORTANT: menu_id belongs to menu_items, not food_items.
-- Remove the earlier incorrect overload if it was created.
DROP FUNCTION IF EXISTS public.match_menu_items(
    extensions.vector,
    INTEGER,
    TEXT
);

CREATE OR REPLACE FUNCTION public.match_menu_items(
    query_embedding extensions.vector(768),
    requested_menu_id UUID,
    match_count INTEGER DEFAULT 10
)
RETURNS TABLE (
    id UUID,
    item_name TEXT,
    price NUMERIC,
    est_calories INTEGER,
    est_protein_g NUMERIC,
    est_carbs_g NUMERIC,
    est_fats_g NUMERIC,
    similarity DOUBLE PRECISION
)
LANGUAGE SQL
STABLE
AS $$
    SELECT
        mi.id,
        mi.item_name,
        mi.price,
        mi.est_calories,
        mi.est_protein_g,
        mi.est_carbs_g,
        mi.est_fats_g,
        1 - (mi.embedding <=> query_embedding) AS similarity
    FROM public.menu_items AS mi
    WHERE mi.menu_id = requested_menu_id
      AND mi.embedding IS NOT NULL
    ORDER BY mi.embedding <=> query_embedding
    LIMIT LEAST(GREATEST(match_count, 1), 30);
$$;

CREATE OR REPLACE FUNCTION public.match_food_items(
    query_embedding extensions.vector(768),
    match_count INTEGER DEFAULT 6
)
RETURNS TABLE (
    id UUID,
    item_name TEXT,
    category TEXT,
    diet TEXT,
    calories_per_100g NUMERIC,
    protein_g_per_100g NUMERIC,
    carbs_g_per_100g NUMERIC,
    fat_g_per_100g NUMERIC,
    similarity DOUBLE PRECISION
)
LANGUAGE SQL
STABLE
AS $$
    SELECT
        f.id,
        f.item_name,
        f.category,
        f.diet,
        f.calories_per_100g,
        f.protein_g_per_100g,
        f.carbs_g_per_100g,
        f.fat_g_per_100g,
        1 - (f.embedding <=> query_embedding) AS similarity
    FROM public.food_items AS f
    WHERE f.embedding IS NOT NULL
    ORDER BY f.embedding <=> query_embedding
    LIMIT LEAST(GREATEST(match_count, 1), 30);
$$;
