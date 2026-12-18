import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault("GEMINI_API_KEY", "unit-test-key")

from rag.retriever import retrieve_menu_and_food
from routes.recommendations import _filter_candidates, _validate_and_calculate


class RagRetrievalTests(unittest.TestCase):
    def test_menu_retrieval_only_returns_ids_from_selected_menu(self):
        menu_rows = [
            {"id": "item-1", "menu_id": "menu-1", "item_name": "Paneer"},
            {"id": "item-2", "menu_id": "menu-1", "item_name": "Dal"},
        ]

        menu_rpc_response = MagicMock()
        menu_rpc_response.execute.return_value.data = [
            {"id": "item-2", "similarity": 0.91},
            {"id": "foreign-item", "similarity": 0.99},
        ]
        food_rpc_response = MagicMock()
        food_rpc_response.execute.return_value.data = []

        supabase = MagicMock()
        supabase.rpc.side_effect = [menu_rpc_response, food_rpc_response]

        with patch("rag.retriever.embed_query", return_value=[0.0] * 768):
            candidates, references, succeeded = retrieve_menu_and_food(
                supabase,
                "menu-1",
                "high protein vegetarian meal",
                menu_rows,
            )

        self.assertTrue(succeeded)
        self.assertEqual([row["id"] for row in candidates], ["item-2"])
        self.assertEqual(references, [])
        self.assertEqual(supabase.rpc.call_args_list[0].args[0], "match_menu_items")
        self.assertEqual(supabase.rpc.call_args_list[1].args[0], "match_food_items")

    def test_filter_candidates_applies_single_item_limits(self):
        rows = [
            {"id": "1", "price": 100, "est_calories": 200},
            {"id": "2", "price": 350, "est_calories": 200},
            {"id": "3", "price": 100, "est_calories": 800},
        ]
        filtered = _filter_candidates(rows, budget_remaining=300, calories_remaining=500)
        self.assertEqual([row["id"] for row in filtered], ["1"])

    def test_backend_calculates_totals_and_rejects_over_limit_combinations(self):
        candidates = [
            {
                "id": "a", "item_name": "Paneer", "price": 120,
                "est_calories": 250, "est_protein_g": 18,
                "est_carbs_g": 8, "est_fats_g": 14,
            },
            {
                "id": "b", "item_name": "Dal", "price": 80,
                "est_calories": 150, "est_protein_g": 9,
                "est_carbs_g": 20, "est_fats_g": 3,
            },
            {
                "id": "c", "item_name": "Thali", "price": 200,
                "est_calories": 300, "est_protein_g": 12,
                "est_carbs_g": 35, "est_fats_g": 9,
            },
        ]
        generated = [
            {"meal_name": "Protein lunch", "item_ids": ["a", "b"], "reasoning": "Balanced"},
            {"meal_name": "Over budget", "item_ids": ["a", "b", "c"], "reasoning": "No"},
        ]

        result = _validate_and_calculate(
            generated,
            candidates,
            budget_remaining=250,
            calories_remaining=500,
        )

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].total_cost, 200)
        self.assertEqual(result[0].total_calories, 400)
        self.assertEqual(result[0].total_protein, 27)
        self.assertEqual(result[0].items_included, ["Paneer", "Dal"])


if __name__ == "__main__":
    unittest.main()
