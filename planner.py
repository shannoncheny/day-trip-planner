"""Recommend places and find feasible day-trip itineraries."""

from collections import Counter
from itertools import combinations, permutations

from route_evaluator import _to_cents, _to_minutes, evaluate_route

MAX_SELECTIONS = 5


def recommend_places(places, kind, categories=()):
    """Return places of the requested kind and categories in name order."""
    selected = {category.casefold() for category in categories}
    return sorted(
        (
            place for place in places.values()
            if place["kind"] == kind
            and (not selected or place["category"].casefold() in selected)
        ),
        key=lambda place: (place["name"].casefold(), place["id"]),
    )


def candidate_routes(must_visit, optional, restaurants):
    """Yield orders with at least one attraction and exactly one lunch."""
    required = tuple(dict.fromkeys(must_visit))
    extras = tuple(
        place_id for place_id in dict.fromkeys(optional)
        if place_id not in required
    )
    lunches = tuple(dict.fromkeys(restaurants))

    for count in range(0 if required else 1, len(extras) + 1):
        for stops in combinations(extras, count):
            for lunch_id in lunches:
                for order in permutations((*required, *stops, lunch_id)):
                    yield order, lunch_id


def rank_itineraries(
    places, travel, must_visit, optional, restaurants, **trip
):
    """Return ranked feasible itineraries and counts of rejected routes."""
    required = tuple(must_visit)
    feasible = []
    rejected = Counter()
    for order, lunch_id in candidate_routes(required, optional, restaurants):
        result = evaluate_route(
            order, places, travel,
            must_visit=required, lunch_id=lunch_id, **trip,
        )
        if result["feasible"]:
            result["lunch_id"] = lunch_id
            feasible.append(result)
        else:
            rejected[result["message"]] += 1

    # Every route has the same required stops and exactly one lunch, so route
    # length also ranks the number of optional attractions included.
    feasible.sort(key=lambda result: (
        result["lunch_penalty_min"],
        -len(result["route"]),
        result["total_cost_cents"],
        result["return_min"],
        result["route"],
    ))
    return feasible, rejected


def diversify_itineraries(ranked):
    """Keep the best order per set of stops and vary the first lunches."""
    best_by_lunch = {}
    alternatives = []
    seen_stops = set()
    for itinerary in ranked:
        stops = frozenset(itinerary["route"])
        if stops in seen_stops:
            continue
        seen_stops.add(stops)
        lunch_id = itinerary["lunch_id"]
        if lunch_id in best_by_lunch:
            alternatives.append(itinerary)
        else:
            best_by_lunch[lunch_id] = itinerary
    return [*best_by_lunch.values(), *alternatives]


def plan_trip(
    places, travel, required, optional, restaurants, *,
    departure, return_by, budget, lunch_from, lunch_until,
):
    """Validate trip preferences and return distinct feasible choices."""
    if not (required or optional) or not restaurants:
        raise ValueError("Choose at least one attraction and one lunch spot.")
    if len(required) + len(optional) > MAX_SELECTIONS:
        raise ValueError("Choose up to five attractions.")
    if len(restaurants) > MAX_SELECTIONS:
        raise ValueError("Choose up to five lunch spots.")
    if set(required) & set(optional):
        raise ValueError("An attraction can have only one selection status.")

    for place_ids, kind in (
        (required, "attraction"), (optional, "attraction"),
        (restaurants, "restaurant"),
    ):
        if any(places.get(place_id, {}).get("kind") != kind
               for place_id in place_ids):
            raise ValueError("Choose places from the selected city.")
    if _to_minutes(departure) > _to_minutes(return_by):
        raise ValueError("The latest return must be at or after departure.")
    if _to_minutes(lunch_from) > _to_minutes(lunch_until):
        raise ValueError("The lunch window must end at or after it starts.")
    try:
        _to_cents(budget)
    except (ArithmeticError, ValueError) as error:
        message = "Enter a valid budget in USD, such as 100 or 82.50."
        raise ValueError(message) from error

    ranked, rejected = rank_itineraries(
        places, travel, required, optional, restaurants,
        start_time=departure, return_by=return_by, budget_usd=budget,
        lunch_window=(lunch_from, lunch_until),
    )
    return diversify_itineraries(ranked), rejected
