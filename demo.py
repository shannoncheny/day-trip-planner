"""Run a candidate route with the Baltimore sample data."""

import argparse
from decimal import Decimal

from route_evaluator import (
    TRAVEL_MODES,
    evaluate_route,
    format_time,
    format_usd,
    load_data,
)


DEMO_ROUTE = ["A05", "R02", "A01"]
DEMO_REQUEST = {
    "start_id": "START",
    "start_time": "09:30",
    "return_by": "16:00",
    "budget_usd": 100,
    "must_visit": {"A01"},
    "lunch_id": "R02",
    "lunch_window": ("12:00", "13:30"),
}


def main(travel_mode="walk", *, budget_usd=None):
    """Print a fixed candidate's timeline and return the program exit code."""
    request = DEMO_REQUEST.copy()
    if budget_usd is not None:
        request["budget_usd"] = budget_usd
    places, travel = load_data(travel_mode=travel_mode)
    result = evaluate_route(DEMO_ROUTE, places, travel, **request)
    if not result["feasible"]:
        print(f"Route infeasible: {result['message']}")
        return 1

    print("Baltimore day trip")
    print("Origin and return point: Baltimore Visitor Center (401 Light St)")
    print(f"Transportation: {travel_mode}")
    print(
        f"Departure: {request['start_time']}  |  "
        f"Return by: {request['return_by']}"
    )
    budget = Decimal(str(request["budget_usd"]))
    print(f"Budget: ${budget:,.2f}")
    print()
    timeline = result["timeline"]
    name_width = max(26, max(len(stop["name"]) for stop in timeline))
    print(
        f"{'Stop':{name_width}} {'Arrive':>6} {'Start':>6} {'Leave':>6} "
        f"{'Wait':>8} {'Venue cost':>10}"
    )
    for stop in timeline:
        arrival = format_time(stop["arrival_min"])
        start = format_time(stop["visit_start_min"])
        departure = format_time(stop["departure_min"])
        wait = f"{stop['wait_min']} min"
        cost = format_usd(stop["cost_cents"])
        print(
            f"{stop['name']:{name_width}} {arrival:>6} {start:>6} "
            f"{departure:>6} {wait:>8} {cost:>10}"
        )

    print()
    print(f"Return: {format_time(result['return_min'])}")
    print(f"Estimated total: {format_usd(result['total_cost_cents'])}")
    travel_cost = format_usd(result["total_travel_cost_cents"])
    print(
        f"Travel: {result['total_travel_min']} min ({travel_cost})  |  "
        f"Lunch deviation: {result['lunch_penalty_min']} min"
    )
    print()
    print("Reservation checklist")
    for reservation in result["reservations"]:
        status = (
            "Booking required" if reservation["required"] else "Optional"
        )
        time = format_time(reservation["visit_start_min"])
        booking_details = reservation["url"] or "Check the venue for details."
        print(f"- {time} {reservation['name']} ({status})")
        print(f"  {booking_details}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode", choices=TRAVEL_MODES, default="walk",
        help="Transportation for the whole trip (default: walk).",
    )
    parser.add_argument("--budget", metavar="USD", help="Override the budget.")
    args = parser.parse_args()
    try:
        raise SystemExit(main(args.mode, budget_usd=args.budget))
    except ValueError as error:
        parser.error(str(error))
