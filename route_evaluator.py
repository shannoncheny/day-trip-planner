"""Load day-trip data and evaluate a candidate route in the order supplied."""

import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path


DEFAULT_DATA_DIR = Path(__file__).resolve().parent / "data"
PLACE_FIELDS = {
    "id",
    "name",
    "category",
    "open_time",
    "close_time",
    "duration_min",
    "cost_usd",
    "reservation_required",
    "reservation_url",
}
TRAVEL_FIELDS = {"from_id", "to_id", "travel_min", "travel_cost_usd"}
TRAVEL_MODES = ("walk", "bus", "rideshare")


def _to_minutes(value):
    """Parse a local same-day clock time. 24:00 is the end of the day."""
    if not isinstance(value, str):
        raise ValueError("Enter time as HH:MM.")

    parts = value.strip().split(":")
    if len(parts) != 2 or not all(part.isdecimal() for part in parts):
        raise ValueError(f"Invalid time {value!r}. Use HH:MM.")

    hour, minute = map(int, parts)
    if minute >= 60 or hour > 24 or (hour == 24 and minute != 0):
        raise ValueError(f"Invalid time {value!r}. Use HH:MM.")
    return hour * 60 + minute


def format_time(minutes):
    """Format minutes since midnight for an itinerary display."""
    hour, minute = divmod(minutes, 60)
    return f"{hour:02d}:{minute:02d}"


def _to_cents(value):
    """Convert a nonnegative dollar amount to whole cents."""
    try:
        dollars = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f"Invalid USD amount {value!r}.") from error

    if not dollars.is_finite() or dollars < 0:
        raise ValueError(f"Invalid USD amount {value!r}.")
    cents = dollars * 100
    if cents != cents.to_integral_value():
        raise ValueError(f"Expected USD with cent precision, got {value!r}.")
    return int(cents)


def format_usd(cents):
    """Format an estimated cost supplied as whole cents."""
    dollars, change = divmod(cents, 100)
    return f"${dollars:,}.{change:02d}"


def _csv_rows(path, required_fields):
    """Yield cleaned CSV rows with their line numbers."""
    with path.open(encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        headers = reader.fieldnames or []
        missing = required_fields.difference(headers)
        if missing:
            names = ", ".join(sorted(missing))
            raise ValueError(f"{path.name} is missing columns: {names}.")
        if len(headers) != len(set(headers)):
            raise ValueError(f"{path.name} has duplicate column names.")

        for row in reader:
            if None in row or any(value is None for value in row.values()):
                raise ValueError(
                    f"{path.name} line {reader.line_num} has the wrong "
                    "number of columns."
                )
            cleaned_row = {key: value.strip() for key, value in row.items()}
            yield reader.line_num, cleaned_row


def _read_place(row, kind):
    """Validate and convert one attraction or restaurant record."""
    if not all(row[field] for field in ("id", "name", "category")):
        raise ValueError("Each place needs an ID, name and category.")

    open_min = _to_minutes(row["open_time"])
    close_min = _to_minutes(row["close_time"])
    if open_min >= close_min:
        raise ValueError("Opening time must precede same-day closing time.")

    last_entry_time = row.get("last_entry_time", "")
    last_entry_min = None
    if last_entry_time:
        last_entry_min = _to_minutes(last_entry_time)
        if not open_min <= last_entry_min <= close_min:
            raise ValueError("Last entry must fall within the opening hours.")

    duration_min = int(row["duration_min"])
    if duration_min <= 0:
        raise ValueError("Visit duration must be positive in minutes.")

    required = row["reservation_required"].lower()
    if required not in {"yes", "no"}:
        raise ValueError("Use yes or no for reservation_required.")

    return {
        "id": row["id"],
        "name": row["name"],
        "kind": kind,
        "category": row["category"],
        "open_min": open_min,
        "close_min": close_min,
        "last_entry_min": last_entry_min,
        "duration_min": duration_min,
        "cost_cents": _to_cents(row["cost_usd"]),
        "reservation_required": required == "yes",
        "reservation_url": row["reservation_url"],
        "address": row.get("address", ""),
        "source_url": row.get("source_url", ""),
    }


def load_data(data_dir=DEFAULT_DATA_DIR, *, travel_mode="walk"):
    """Return places by ID and directed legs for the selected travel mode.

    A CSV without a mode column supplies walking legs.
    """
    if travel_mode not in TRAVEL_MODES:
        choices = ", ".join(TRAVEL_MODES)
        message = f"Unknown travel mode {travel_mode!r}. Use {choices}."
        raise ValueError(message)

    data_dir = Path(data_dir)
    places = {}
    place_files = (
        ("attractions.csv", "attraction"),
        ("restaurants.csv", "restaurant"),
    )
    for file_name, kind in place_files:
        for line, row in _csv_rows(data_dir / file_name, PLACE_FIELDS):
            try:
                place = _read_place(row, kind)
                if place["id"] in places:
                    raise ValueError(f"Duplicate place ID {place['id']}.")
                places[place["id"]] = place
            except ValueError as error:
                message = f"{file_name} line {line}: {error}"
                raise ValueError(message) from error

    travel_by_mode = {mode: {} for mode in TRAVEL_MODES}
    file_name = "travel_times.csv"
    for line, row in _csv_rows(data_dir / file_name, TRAVEL_FIELDS):
        try:
            mode = row.get("mode", "walk")
            if mode not in travel_by_mode:
                raise ValueError(f"Unknown travel mode {mode!r}.")
            mode_legs = travel_by_mode[mode]
            leg = (row["from_id"], row["to_id"])
            if not all(leg) or leg[0] == leg[1] or leg in mode_legs:
                message = f"Invalid or duplicate {mode} travel leg {leg}."
                raise ValueError(message)
            travel_min = int(row["travel_min"])
            if travel_min < 0:
                raise ValueError("Travel time must be zero or more minutes.")
            mode_legs[leg] = {
                "travel_min": travel_min,
                "cost_cents": _to_cents(row["travel_cost_usd"]),
            }
        except ValueError as error:
            raise ValueError(f"{file_name} line {line}: {error}") from error

    return places, travel_by_mode[travel_mode]


def _reject(reason, message):
    """Return a stable rejection code and a human-readable message."""
    return {"feasible": False, "reason": reason, "message": message}


def _schedule(stops, start_min, lunch_id, lunch_not_before=None):
    """Compute the earliest timeline for the given stops and lunch start."""
    timeline = []
    current_min = start_min
    for place, leg in stops:
        arrival_min = current_min + leg["travel_min"]
        visit_start_min = max(arrival_min, place["open_min"])
        if place["id"] == lunch_id and lunch_not_before is not None:
            visit_start_min = max(visit_start_min, lunch_not_before)

        last_entry = place["last_entry_min"]
        if last_entry is not None and visit_start_min > last_entry:
            return _reject(
                "after_last_entry",
                f"{place['name']}: planned entry at "
                f"{format_time(visit_start_min)} is after last admission at "
                f"{format_time(last_entry)}.",
            )

        departure_min = visit_start_min + place["duration_min"]
        if departure_min > place["close_min"]:
            return _reject(
                "closed_before_visit_ends",
                f"{place['name']}: the visit would end at "
                f"{format_time(departure_min)}, "
                f"after closing at {format_time(place['close_min'])}.",
            )

        timeline.append({
            "place_id": place["id"],
            "name": place["name"],
            "kind": place["kind"],
            "arrival_min": arrival_min,
            "visit_start_min": visit_start_min,
            "departure_min": departure_min,
            "wait_min": visit_start_min - arrival_min,
            "travel_min": leg["travel_min"],
            "cost_cents": place["cost_cents"],
            "travel_cost_cents": leg["cost_cents"],
        })
        current_min = departure_min

    return {"feasible": True, "timeline": timeline}


def _latest_lunch_start(stops, lunch_id, deadline_min, return_travel_min):
    """Work backward from the return deadline and downstream closing times."""
    latest_departure = deadline_min - return_travel_min
    for place, inbound_leg in reversed(stops):
        latest_departure = min(latest_departure, place["close_min"])
        latest_start = latest_departure - place["duration_min"]
        if place["last_entry_min"] is not None:
            latest_start = min(latest_start, place["last_entry_min"])
        if place["id"] == lunch_id:
            return latest_start
        latest_departure = latest_start - inbound_leg["travel_min"]


def _build_reservations(timeline, places):
    """Collect requirements and booking links in itinerary order."""
    reservations = []
    for stop in timeline:
        place = places[stop["place_id"]]
        if place["reservation_required"] or place["reservation_url"]:
            reservations.append({
                "place_id": place["id"],
                "name": place["name"],
                "visit_start_min": stop["visit_start_min"],
                "required": place["reservation_required"],
                "url": place["reservation_url"],
            })
    return reservations


def evaluate_route(
    route,
    places,
    travel,
    *,
    start_id="START",
    start_time,
    return_by,
    budget_usd,
    must_visit=(),
    lunch_id=None,
    lunch_window=None,
):
    """Evaluate one order of stop IDs and return a result dictionary.

    A lunch window constrains the preferred start of the meal. The function
    adjusts the schedule where possible and reports any remaining deviation.
    Invalid request formats raise ValueError. Route rejection returns a reason.
    """
    start_min = _to_minutes(start_time)
    deadline_min = _to_minutes(return_by)
    budget_cents = _to_cents(budget_usd)
    if start_min > deadline_min:
        raise ValueError("The return deadline must be at or after departure.")

    if lunch_window is not None:
        if lunch_id is None or len(lunch_window) != 2:
            raise ValueError("Supply a lunch_id and two lunch-window times.")
        lunch_earliest, lunch_latest = map(_to_minutes, lunch_window)
        if lunch_earliest > lunch_latest:
            raise ValueError("Give the lunch window in chronological order.")

    route = list(route)
    if not route:
        return _reject("empty_route", "Choose at least one stop.")
    route_ids = set(route)
    if start_id in route_ids or len(route_ids) != len(route):
        return _reject(
            "invalid_stop_order",
            "Use unique stop IDs and give the origin as start_id.",
        )

    unknown = route_ids.difference(places)
    if unknown:
        names = ", ".join(sorted(unknown))
        return _reject("unknown_stop", f"Unknown place IDs: {names}.")
    missing = set(must_visit).difference(route_ids)
    if missing:
        return _reject(
            "missing_must_visit",
            f"Missing required stops: {', '.join(sorted(missing))}.",
        )
    if lunch_id is not None:
        if (
            lunch_id not in route_ids
            or places[lunch_id]["kind"] != "restaurant"
        ):
            return _reject(
                "invalid_lunch_stop",
                "lunch_id must name a restaurant on this route.",
            )

    points = [start_id, *route, start_id]
    legs = []
    for leg_ids in zip(points, points[1:]):
        leg = travel.get(leg_ids)
        if leg is None:
            return _reject(
                "missing_travel_leg",
                f"No travel data for {leg_ids[0]} to {leg_ids[1]}.",
            )
        legs.append(leg)

    stops = [
        (places[place_id], leg) for place_id, leg in zip(route, legs[:-1])
    ]
    return_leg = legs[-1]
    place_cost_cents = sum(place["cost_cents"] for place, _ in stops)
    travel_cost_cents = sum(leg["cost_cents"] for leg in legs)
    total_cost_cents = place_cost_cents + travel_cost_cents
    if total_cost_cents > budget_cents:
        return _reject(
            "over_budget",
            f"Estimated cost {format_usd(total_cost_cents)} exceeds "
            f"the budget of {format_usd(budget_cents)}.",
        )

    schedule = _schedule(stops, start_min, lunch_id)
    if not schedule["feasible"]:
        return schedule
    timeline = schedule["timeline"]
    earliest_return = timeline[-1]["departure_min"] + return_leg["travel_min"]
    if earliest_return > deadline_min:
        return _reject(
            "after_deadline",
            f"Earliest return {format_time(earliest_return)} is after "
            f"the deadline of {format_time(deadline_min)}.",
        )

    lunch_index = route.index(lunch_id) if lunch_id is not None else None
    lunch_penalty_min = 0
    lunch_start_min = None
    if lunch_index is not None:
        lunch_start_min = timeline[lunch_index]["visit_start_min"]
        if lunch_window is not None:
            if lunch_start_min < lunch_earliest:
                latest_start = _latest_lunch_start(
                    stops, lunch_id, deadline_min, return_leg["travel_min"]
                )
                preferred_start = min(lunch_earliest, latest_start)
                if preferred_start > lunch_start_min:
                    schedule = _schedule(
                        stops, start_min, lunch_id, preferred_start
                    )
                    timeline = schedule["timeline"]
                    lunch_start_min = timeline[lunch_index]["visit_start_min"]
            lunch_penalty_min = max(
                lunch_earliest - lunch_start_min,
                lunch_start_min - lunch_latest,
                0,
            )

    return_departure_min = timeline[-1]["departure_min"]
    return_min = return_departure_min + return_leg["travel_min"]

    return {
        "feasible": True,
        "route": route,
        "start_id": start_id,
        "start_min": start_min,
        "timeline": timeline,
        "return_min": return_min,
        "return_leg": {
            "from_id": route[-1],
            "to_id": start_id,
            "departure_min": return_departure_min,
            "arrival_min": return_min,
            "travel_min": return_leg["travel_min"],
            "travel_cost_cents": return_leg["cost_cents"],
        },
        "total_place_cost_cents": place_cost_cents,
        "total_travel_cost_cents": travel_cost_cents,
        "total_cost_cents": total_cost_cents,
        "total_travel_min": sum(leg["travel_min"] for leg in legs),
        "total_wait_min": sum(stop["wait_min"] for stop in timeline),
        "lunch_start_min": lunch_start_min,
        "lunch_penalty_min": lunch_penalty_min,
        "reservations": _build_reservations(timeline, places),
    }
