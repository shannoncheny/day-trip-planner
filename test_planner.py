"""Tests for catalogue choices, validation, and itinerary ranking."""

import unittest

from app import form_values
from city_catalogues import CITIES, load_catalogue
from planner import (
    candidate_routes,
    diversify_itineraries,
    plan_trip,
    rank_itineraries,
    recommend_places,
)
from web_view import place_section


class PlannerTests(unittest.TestCase):
    """Exercise the planner with the bundled Baltimore sample."""

    @classmethod
    def setUpClass(cls):
        """Load the shared sample once for the planner tests."""
        cls.places, cls.travel = load_catalogue("baltimore")["walk"]

    def test_recommendations_match_kind_and_category(self):
        """Filter by category and keep restaurants a separate kind."""
        art = recommend_places(self.places, "attraction", ["ART"])
        self.assertEqual([place["id"] for place in art], ["A03", "A05"])
        self.assertEqual(len(recommend_places(self.places, "restaurant")), 4)

    def test_candidate_orders_include_required_and_one_lunch(self):
        """Generate distinct permutations with every required stop."""
        candidates = list(candidate_routes(["A01"], ["A05"], ["R02", "R03"]))
        self.assertEqual(len(candidates), 16)
        for order, lunch_id in candidates:
            self.assertIn("A01", order)
            self.assertEqual(set(order) & {"R02", "R03"}, {lunch_id})
        self.assertIn((("A01", "R02"), "R02"), candidates)
        self.assertIn((("R02", "A05", "A01"), "R02"), candidates)

    def test_optional_attraction_can_be_the_only_attraction(self):
        """Allow an optional attraction to fill the only attraction slot."""
        candidates = list(candidate_routes([], ["A05"], ["R02"]))
        self.assertEqual(
            candidates, [(("A05", "R02"), "R02"), (("R02", "A05"), "R02")]
        )

    def test_ranking_prioritizes_lunch_fit(self):
        """Keep feasible orders and rank exact lunch fits first."""
        results, rejected = rank_itineraries(
            self.places, self.travel, ["A01"], ["A05"], ["R02"],
            start_time="09:30", return_by="16:00", budget_usd=100,
            lunch_window=("12:00", "12:00"),
        )
        self.assertTrue(rejected)
        self.assertEqual(results[0]["route"], ["A05", "R02", "A01"])
        self.assertEqual(results[0]["total_cost_cents"], 9195)
        self.assertEqual(results[0]["lunch_penalty_min"], 0)
        self.assertEqual(results[1]["route"], ["R02", "A01"])
        self.assertGreater(results[2]["lunch_penalty_min"], 0)
        self.assertTrue(all(result["feasible"] for result in results))

    def test_diversity_preserves_best_route_and_varies_lunch(self):
        """Deduplicate stop combinations and surface different lunches."""
        ranked, _ = rank_itineraries(
            self.places, self.travel, ["A01"], ["A05"], ["R01", "R02", "R03"],
            start_time="09:30", return_by="16:00", budget_usd=125,
            lunch_window=("12:00", "13:30"),
        )
        options = diversify_itineraries(ranked)
        self.assertEqual(len(options), 6)
        self.assertEqual(options[0], ranked[0])
        first_lunches = {option["lunch_id"] for option in options[:3]}
        self.assertEqual(first_lunches, {"R01", "R02", "R03"})
        unique_stops = {frozenset(itinerary["route"]) for itinerary in options}
        self.assertEqual(len(unique_stops), len(options))

    def test_one_set_of_stops_produces_one_option(self):
        """Collapse different orders of the same stops into one option."""
        ranked, _ = rank_itineraries(
            self.places, self.travel, ["A01"], [], ["R02"],
            start_time="09:30", return_by="16:00", budget_usd=100,
            lunch_window=("12:00", "13:30"),
        )
        self.assertGreater(len(ranked), 1)
        self.assertEqual(diversify_itineraries(ranked), ranked[:1])

    def test_invalid_budget_is_reported(self):
        """Reject an invalid budget before calculating any route."""
        with self.assertRaisesRegex(ValueError, "valid budget"):
            plan_trip(
                self.places, self.travel, ["A01"], [], ["R02"],
                departure="09:30", return_by="16:00", budget="-1",
                lunch_from="12:00", lunch_until="13:30",
            )

    def test_new_york_catalogue_supports_all_walking_legs(self):
        """Check the new catalogue loads and includes directed walk edges."""
        places, travel = load_catalogue("new-york")["walk"]
        self.assertEqual(len(places), 22)
        self.assertEqual(len(travel), len(places) * (len(places) + 1))
        self.assertTrue(all(leg["cost_cents"] == 0 for leg in travel.values()))

    def test_filter_retains_choices_outside_visible_category(self):
        """Preserve a selected attraction when its card is filtered out."""
        settings, choices = form_values(
            {"attraction_filter": "art", "choice_A01": "required"},
            CITIES["baltimore"], self.places, retain_choices=True,
        )
        _, html = place_section(
            self.places, "attraction", settings["attraction_filter"], choices
        )
        self.assertIn('type="hidden" name="choice_A01" value="required"', html)
        self.assertNotIn('id="name-A01"', html)


if __name__ == "__main__":
    unittest.main()
