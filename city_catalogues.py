"""Load the bundled city catalogues and estimate local travel legs."""

from itertools import permutations
from math import atan2, ceil, cos, radians, sin, sqrt
from pathlib import Path
from urllib.parse import urlencode

from route_evaluator import PLACE_FIELDS, _csv_rows, _read_place, load_data

CATALOGUE_DIR = Path(__file__).resolve().parent / "data" / "catalogues"
PLACE_KINDS = ("attraction", "restaurant")
EARTH_DIAMETER_KM = 12742
WALKING_SPEED_KMH = 4.4
STREET_DISTANCE_MULTIPLIER = 1.32
CITIES = {
    "baltimore": {
        "city": "Baltimore, MD",
        "origin": "Baltimore Visitor Center",
        "modes": ("walk", "bus", "rideshare"),
        "default_attractions": {"A01": "required", "A05": "optional"},
        "default_restaurants": ["R02"],
    },
    "new-york": {
        "city": "New York, NY",
        "origin": "Spring St subway station (6 train)",
        "start_coordinates": (40.7224, -73.9971),
        "modes": ("walk",),
        "default_attractions": {},
        "default_restaurants": [],
    },
    "washington-dc": {
        "city": "Washington, DC",
        "origin": "Archives–Navy Memorial–Penn Quarter Metro",
        "start_coordinates": (38.8939, -77.0229),
        "modes": ("walk",),
        "default_attractions": {},
        "default_restaurants": [],
    },
}


def straight_line_km(first, second):
    """Calculate the great-circle distance between two coordinate pairs."""
    lat1, lon1 = map(radians, first)
    lat2, lon2 = map(radians, second)
    haversine = (
        sin((lat2 - lat1) / 2) ** 2
        + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    )
    angle = atan2(sqrt(haversine), sqrt(max(0, 1 - haversine)))
    return EARTH_DIAMETER_KM * angle


def estimate_walk(distance_km):
    """Estimate walking minutes and the zero fare for one leg."""
    street_km = distance_km * STREET_DISTANCE_MULTIPLIER
    minutes = ceil(street_km * 60 / WALKING_SPEED_KMH)
    return {"travel_min": max(2, minutes), "cost_cents": 0}


def load_catalogue(city_id):
    """Return places and ordered travel legs by supported travel mode."""
    city = CITIES[city_id]
    if city_id == "baltimore":
        datasets = {
            mode: load_data(travel_mode=mode) for mode in city["modes"]
        }
        for places, _ in datasets.values():
            for place in places.values():
                query = ", ".join(
                    [place["name"], place["address"], city["city"]]
                )
                place["maps_url"] = (
                    "https://www.google.com/maps/search/?"
                    + urlencode({"api": 1, "query": query})
                )
        return datasets

    places = {}
    coordinates = {"START": city["start_coordinates"]}
    required = PLACE_FIELDS | {"kind", "latitude", "longitude", "maps_url"}
    for line, row in _csv_rows(CATALOGUE_DIR / f"{city_id}.csv", required):
        place_id = row["id"]
        if place_id in coordinates or row["kind"] not in PLACE_KINDS:
            raise ValueError(
                f"{city_id}.csv line {line}: invalid or duplicate place."
            )
        if not row["category"]:
            raise ValueError(
                f"{city_id}.csv line {line}: every place needs a category."
            )
        place = {
            **_read_place(row, row["kind"]),
            "maps_url": row["maps_url"],
            "highlight": row.get("highlight", ""),
            "review_url": row.get("review_url", ""),
        }
        if row["kind"] == "restaurant":
            rating = row.get("rating", "")
            source = row.get("rating_source", "")
            if not rating or not 4.3 <= float(rating) <= 5 or not source:
                raise ValueError(
                    f"{city_id}.csv line {line}: lunch spots need a sourced "
                    "rating of 4.3 or higher."
                )
            place.update(rating=rating, rating_source=source)
        latitude = float(row["latitude"])
        longitude = float(row["longitude"])
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            location = f"{city_id}.csv line {line}"
            raise ValueError(f"{location}: invalid coordinates.")
        places[place_id] = place
        coordinates[place_id] = (latitude, longitude)

    travel = {
        (first, second): estimate_walk(
            straight_line_km(coordinates[first], coordinates[second])
        )
        for first, second in permutations(coordinates, 2)
    }
    return {"walk": (places, travel)}
