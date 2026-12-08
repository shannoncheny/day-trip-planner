"""Checks for the route evaluator and the supplied Baltimore example."""

import unittest
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from demo import DEMO_REQUEST, DEMO_ROUTE
from route_evaluator import (
    DEFAULT_DATA_DIR,
    TRAVEL_MODES,
    evaluate_route,
    format_time,
    load_data,
)


class RouteEvaluatorTests(unittest.TestCase):
    """Check time, cost, data errors, and booking behavior separately."""

    @classmethod
    def setUpClass(cls):
        """Load the sample data once for the tests."""
        cls.places, cls.travel = load_data()

    def evaluate_demo(self, **changes):
        """Evaluate the sample route with optional request overrides."""
        return evaluate_route(
            DEMO_ROUTE, self.places, self.travel, **(DEMO_REQUEST | changes),
        )

    def test_csv_has_each_directed_leg(self):
        """Check coverage of all ordered pairs for each travel mode."""
        ids = ["START", *self.places]
        expected = {
            (left, right) for left in ids for right in ids if left != right
        }
        for mode in TRAVEL_MODES:
            with self.subTest(mode=mode):
                _, travel = load_data(travel_mode=mode)
                self.assertEqual(set(travel), expected)

    def test_bus_schedule_and_fares(self):
        """Use bus times and charge for all paid legs, including the return."""
        places, travel = load_data(travel_mode="bus")
        result = evaluate_route(
            DEMO_ROUTE, places, travel, **DEMO_REQUEST
        )
        self.assertTrue(result["feasible"])
        self.assertEqual(format_time(result["return_min"]), "15:20")
        self.assertEqual(result["total_travel_min"], 65)
        self.assertEqual(result["total_travel_cost_cents"], 600)
        self.assertEqual(result["total_cost_cents"], 9795)
        self.assertEqual(result["return_leg"]["travel_cost_cents"], 200)

    def test_rideshare_fares_affect_budget(self):
        """Apply rideshare prices to the route's budget check."""
        places, travel = load_data(travel_mode="rideshare")
        rejected = evaluate_route(
            DEMO_ROUTE, places, travel, **DEMO_REQUEST
        )
        self.assertEqual(rejected["reason"], "over_budget")

        request = DEMO_REQUEST | {"budget_usd": "132.00"}
        result = evaluate_route(DEMO_ROUTE, places, travel, **request)
        self.assertTrue(result["feasible"])
        self.assertEqual(result["total_travel_min"], 48)
        self.assertEqual(result["total_travel_cost_cents"], 4005)
        self.assertEqual(result["total_cost_cents"], 13200)

    def test_legacy_travel_data_uses_walk_mode(self):
        """Read a travel CSV that predates the mode column."""
        with TemporaryDirectory() as temporary_directory:
            data_dir = Path(temporary_directory) / "data"
            copytree(DEFAULT_DATA_DIR, data_dir)
            travel_path = data_dir / "travel_times.csv"
            travel_path.write_text(
                "from_id,to_id,travel_min,travel_cost_usd\n"
                "START,A05,22,0.00\n",
                encoding="ascii",
            )
            _, travel = load_data(data_dir)
            self.assertEqual(travel, {
                ("START", "A05"): {"travel_min": 22, "cost_cents": 0},
            })
            _, bus_travel = load_data(data_dir, travel_mode="bus")
            self.assertEqual(bus_travel, {})

    def test_unknown_travel_mode_raises_value_error(self):
        """Report a mode outside the available travel options."""
        with self.assertRaisesRegex(ValueError, "Unknown travel mode"):
            load_data(travel_mode="train")

    def test_demo_timeline_cost_and_reservations(self):
        """Check the sample schedule, costs, and ordered booking list."""
        result = self.evaluate_demo()
        self.assertTrue(result["feasible"])
        self.assertEqual(result["total_cost_cents"], 9195)
        self.assertEqual(format_time(result["return_min"]), "15:17")
        self.assertEqual(result["total_travel_min"], 67)
        self.assertEqual(result["total_wait_min"], 40)
        self.assertEqual(result["lunch_penalty_min"], 0)

        first_stop = result["timeline"][0]
        self.assertEqual(format_time(first_stop["arrival_min"]), "09:52")
        self.assertEqual(format_time(first_stop["visit_start_min"]), "10:00")
        self.assertEqual(first_stop["wait_min"], 8)

        reservations = result["reservations"]
        self.assertEqual(
            [item["place_id"] for item in reservations], ["R02", "A01"]
        )
        flags = [item["required"] for item in reservations]
        self.assertEqual(flags, [False, True])
        self.assertEqual(
            [format_time(item["visit_start_min"]) for item in reservations],
            ["12:00", "13:03"],
        )
        self.assertTrue(
            all(item["url"].startswith("https://") for item in reservations)
        )

    def test_exact_budget_and_return_deadline_are_feasible(self):
        """Allow equality with both the spending cap and the return cutoff."""
        exact = self.evaluate_demo(budget_usd="91.95", return_by="15:17")
        self.assertTrue(exact["feasible"])
        self.assertEqual(
            self.evaluate_demo(budget_usd="91.94")["reason"], "over_budget"
        )
        self.assertEqual(
            self.evaluate_demo(return_by="14:44")["reason"], "after_deadline"
        )

    def test_tighter_deadline_allows_partial_wait_before_lunch(self):
        """Delay lunch just enough to return on time."""
        result = self.evaluate_demo(return_by="15:00")
        self.assertTrue(result["feasible"])
        self.assertEqual(format_time(result["lunch_start_min"]), "11:43")
        self.assertEqual(format_time(result["return_min"]), "15:00")
        self.assertEqual(result["lunch_penalty_min"], 17)

    def test_late_lunch_keeps_route_feasible(self):
        """Record the deviation for a lunch after the preferred window."""
        result = evaluate_route(
            ["R02"],
            self.places,
            self.travel,
            start_time="14:00",
            return_by="16:00",
            budget_usd=50,
            lunch_id="R02",
            lunch_window=("12:00", "13:30"),
        )
        self.assertTrue(result["feasible"])
        self.assertEqual(format_time(result["lunch_start_min"]), "14:17")
        self.assertEqual(result["lunch_penalty_min"], 47)

    def test_optional_stop_can_be_omitted_but_required_stop_cannot(self):
        """Keep a candidate only when it includes all required stops."""
        shorter = evaluate_route(
            ["R02", "A01"], self.places, self.travel, **DEMO_REQUEST
        )
        missing = evaluate_route(
            ["A05", "R02"], self.places, self.travel, **DEMO_REQUEST
        )
        self.assertTrue(shorter["feasible"])
        self.assertEqual(missing["reason"], "missing_must_visit")

    def test_visit_must_end_by_closing_time(self):
        """Require all scheduled visit minutes to fall within opening hours."""
        request = dict(start_time="16:00", return_by="20:00", budget_usd=100)
        result = evaluate_route(["A01"], self.places, self.travel, **request)
        self.assertEqual(result["reason"], "closed_before_visit_ends")

        request = dict(start_time="15:38", return_by="17:22", budget_usd=0)
        result = evaluate_route(["A05"], self.places, self.travel, **request)
        self.assertTrue(result["feasible"])
        self.assertEqual(
            format_time(result["timeline"][0]["departure_min"]), "17:00"
        )

    def test_last_admission_can_precede_closing(self):
        """Check last admission independently of the closing time."""
        aquarium = self.places["A01"] | {"duration_min": 30}
        places = self.places | {"A01": aquarium}
        result = evaluate_route(
            ["A01"],
            places,
            self.travel,
            start_time="16:50",
            return_by="20:00",
            budget_usd=100,
        )
        self.assertEqual(result["reason"], "after_last_entry")

    def test_downstream_last_admission_limits_lunch_wait(self):
        """Use a downstream last-admission time to cap the lunch delay."""
        aquarium = self.places["A01"] | {
            "duration_min": 30, "last_entry_min": 12 * 60 + 45
        }
        places = self.places | {"A01": aquarium}
        result = evaluate_route(
            DEMO_ROUTE, places, self.travel, **DEMO_REQUEST
        )
        self.assertTrue(result["feasible"])
        self.assertEqual(format_time(result["lunch_start_min"]), "11:42")
        self.assertEqual(
            format_time(result["timeline"][-1]["visit_start_min"]), "12:45"
        )

    def test_waiting_for_a_later_venue_can_absorb_a_lunch_delay(self):
        """Use spare time before a later venue opens to move lunch later."""
        aquarium = self.places["A01"] | {"open_min": 13 * 60 + 30}
        places = self.places | {"A01": aquarium}
        tight_request = DEMO_REQUEST | {"return_by": "15:44"}
        result = evaluate_route(
            DEMO_ROUTE, places, self.travel, **tight_request
        )
        self.assertTrue(result["feasible"])
        self.assertEqual(format_time(result["lunch_start_min"]), "12:00")
        self.assertEqual(format_time(result["return_min"]), "15:44")

    def test_missing_return_leg_is_reported(self):
        """Require a travel row from the last stop back to the origin."""
        travel = self.travel.copy()
        del travel[("A01", "START")]
        result = evaluate_route(
            DEMO_ROUTE, self.places, travel, **DEMO_REQUEST
        )
        self.assertEqual(result["reason"], "missing_travel_leg")
        self.assertIn("A01 to START", result["message"])

    def test_return_leg_cost_counts_toward_budget(self):
        """Add the return fare to the budget calculation."""
        return_leg = self.travel[("A01", "START")] | {"cost_cents": 350}
        travel = self.travel | {("A01", "START"): return_leg}
        request = DEMO_REQUEST | {"budget_usd": "95.45"}
        result = evaluate_route(DEMO_ROUTE, self.places, travel, **request)
        self.assertTrue(result["feasible"])
        self.assertEqual(result["total_travel_cost_cents"], 350)
        self.assertEqual(result["total_cost_cents"], 9545)

        request["budget_usd"] = "95.44"
        result = evaluate_route(DEMO_ROUTE, self.places, travel, **request)
        self.assertEqual(result["reason"], "over_budget")

    def test_required_booking_with_blank_link_stays_on_checklist(self):
        """Keep a required booking visible while its URL is blank."""
        aquarium = self.places["A01"] | {"reservation_url": ""}
        places = self.places | {"A01": aquarium}
        result = evaluate_route(
            DEMO_ROUTE, places, self.travel, **DEMO_REQUEST
        )
        booking = result["reservations"][-1]
        self.assertEqual(booking["place_id"], "A01")
        self.assertTrue(booking["required"])
        self.assertEqual(booking["url"], "")

    def test_bad_clock_time_raises_value_error(self):
        """Identify an invalid clock entry as a request error."""
        with self.assertRaisesRegex(ValueError, "Invalid time"):
            self.evaluate_demo(start_time="09:99")

    def test_bad_csv_amount_includes_file_and_line(self):
        """Report the file and row for a fare with fractional cents."""
        with TemporaryDirectory() as temporary_directory:
            data_dir = Path(temporary_directory) / "data"
            copytree(DEFAULT_DATA_DIR, data_dir)
            travel_path = data_dir / "travel_times.csv"
            with travel_path.open("a", encoding="utf-8") as csv_file:
                csv_file.write("ALT,A01,10,2.001,walk\n")

            with self.assertRaisesRegex(
                ValueError, r"travel_times\.csv line \d+: .*cent precision"
            ):
                load_data(data_dir)


if __name__ == "__main__":
    unittest.main()
