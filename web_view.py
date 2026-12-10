"""Render the browser interface using Python and a static HTML template."""

from html import escape
from string import Template
from urllib.parse import urlsplit

from city_catalogues import CITIES
from planner import recommend_places
from route_evaluator import format_time, format_usd

PAGE_SIZE = 3
SYMBOLS = {
    "art": "✿", "aquarium": "≈", "science": "✦", "history": "◇",
    "brunch": "☼", "seafood": "≈", "gallery": "✧", "outdoors": "✿",
}
ATTRACTION_CHOICES = (
    ("skip", "Skip"), ("optional", "Optional"), ("required", "Must visit"),
)


def link(url, caption):
    """Render a link to an external website when it has a supported scheme."""
    if not url or urlsplit(url).scheme not in {"http", "https"}:
        return ""
    return (
        f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">'
        f'{escape(caption)} ↗</a>'
    )


def options(items, selected):
    """Render named options for a select field."""
    return "".join(
        f'<option value="{escape(value)}"'
        f'{" selected" if value == selected else ""}>{escape(label)}</option>'
        for value, label in items
    )


def radio_group(name, items, selected):
    """Render the labeled options of a radio group."""
    return "".join(
        f'<label><input type="radio" name="{escape(name)}" '
        f'value="{escape(value)}"{" checked" if value == selected else ""}>'
        f'<span>{escape(label)}</span></label>'
        for value, label in items
    )


def category_label(category):
    """Convert a catalogue category to a readable label."""
    return category.replace("_", " ").title()


def place_controls(place_id, kind, choice):
    """Render selection controls for an attraction or lunch spot."""
    name = f"choice_{escape(place_id)}"
    if kind == "attraction":
        inputs = radio_group(name, ATTRACTION_CHOICES, choice or "skip")
        return (
            f'<fieldset class="segments place-options" '
            f'aria-labelledby="name-{escape(place_id)}">{inputs}</fieldset>'
        )
    checked = " checked" if choice == "lunch" else ""
    return (
        f'<label class="check"><input type="checkbox" name="{name}" '
        f'value="lunch" aria-describedby="name-{escape(place_id)}"{checked}>'
        '<span>Include as an option</span></label>'
    )


def place_card(place, choice):
    """Render one catalogue card with its cost, links, and selection."""
    category = place["category"]
    cost = format_usd(place["cost_cents"]) if place["cost_cents"] else "Free"
    rating = ""
    if place.get("rating"):
        rating_caption = f'★ {place["rating"]} Google snapshot'
        rating = (
            '<div class="place-rating">'
            + link(place["rating_source"], rating_caption)
            + "</div>"
        )
    address = escape(place["address"])
    detail = escape(place.get("highlight", ""))
    sources = "".join((
        link(place["source_url"], "Venue"),
        link(place["maps_url"], "Google Maps"),
        link(place.get("review_url"), "Reviews"),
    ))
    icon = SYMBOLS.get(category, "✦")
    identifier = escape(place["id"])
    title = escape(place["name"])
    return (
        f'<article class="place-card tone-{escape(category)}">'
        '<div class="place-heading">'
        f'<span class="place-icon" aria-hidden="true">{icon}</span>'
        f'<div><p class="category">{escape(category_label(category))}</p>'
        f'<h4 id="name-{identifier}">{title}</h4></div>'
        "</div>"
        f'<p class="place-meta">{place["duration_min"]} min · {cost}</p>'
        f'{rating}<p class="place-address">{address}</p>'
        + (f'<p class="place-highlight">{detail}</p>' if detail else "")
        + f'<div class="place-sources">{sources}</div>'
        + place_controls(place["id"], place["kind"], choice)
        + "</article>"
    )


def place_section(places, kind, category, choices):
    """Render filtered cards and preserve hidden selections."""
    ordered = recommend_places(places, kind)
    categories = sorted({place["category"] for place in ordered})
    items = [("", "All types" if kind == "attraction" else "All cuisines")]
    items.extend((value, category_label(value)) for value in categories)

    cards = []
    for place in ordered:
        place_id = place["id"]
        choice = choices.get(place_id)
        if not category or place["category"] == category:
            cards.append(place_card(place, choice))
        elif choice:
            cards.append(
                f'<input type="hidden" name="choice_{escape(place_id)}" '
                f'value="{escape(choice)}">'
            )
    return options(items, category), "".join(cards)


def timeline_entry(minutes, title, detail, css_class=""):
    """Render one arrival, departure, or return item in an itinerary."""
    arrival = format_time(minutes)
    return (
        f'<li class="{css_class}"><time class="timeline-time">{arrival}</time>'
        f'<div class="timeline-info"><strong>{escape(title)}</strong>'
        f'<p>{escape(detail)}</p></div></li>'
    )


def reservation_list(reservations):
    """Render the evaluator's booking checklist with the links it provides."""
    if not reservations:
        return ""
    items = []
    for reservation in reservations:
        requirement = "required" if reservation["required"] else "optional"
        name = f'{reservation["name"]} · {requirement}'
        booking = link(reservation["url"], name) or escape(
            f"{name} (check with the venue)"
        )
        items.append(f"<li>{booking}</li>")
    return (
        '<div class="reservations"><h4>Reservations</h4><ul>'
        + "".join(items) + "</ul></div>"
    )


def itinerary_card(itinerary, number, origin):
    """Render an itinerary's costs, visit order, times, and booking links."""
    names = escape(" → ".join(stop["name"] for stop in itinerary["timeline"]))
    lunch = next(stop["name"] for stop in itinerary["timeline"]
                 if stop["place_id"] == itinerary["lunch_id"])
    lunch_time = format_time(itinerary["lunch_start_min"])
    total = format_usd(itinerary["total_cost_cents"])
    transport = format_usd(itinerary["total_travel_cost_cents"])
    deviation = itinerary["lunch_penalty_min"]
    lunch_note = (
        f"{deviation} min outside preferred window" if deviation
        else "within preferred window"
    )
    timeline = [timeline_entry(itinerary["start_min"], origin, "Depart")]
    for stop in itinerary["timeline"]:
        arrive = stop["arrival_min"]
        start = stop["visit_start_min"]
        leave = stop["departure_min"]
        detail = [f"Arrive {format_time(arrive)}"]
        if start != arrive:
            detail.append(f"Start {format_time(start)}")
        detail.append(f"Leave {format_time(leave)}")
        if stop["cost_cents"]:
            detail.append(format_usd(stop["cost_cents"]))
        css_class = "lunch-stop" if stop["kind"] == "restaurant" else ""
        timeline.append(
            timeline_entry(arrive, stop["name"], " · ".join(detail), css_class)
        )
    timeline.append(timeline_entry(itinerary["return_min"], origin, "Return"))
    return (
        '<article class="itinerary"><div class="itinerary-header"><div>'
        f'<p class="eyebrow">Itinerary {number}</p><h3>{names}</h3></div>'
        f'<div class="cost"><strong>{total}</strong>'
        '<span>Estimated per person</span></div></div>'
        f'<p class="itinerary-summary">Lunch at {escape(lunch)}, {lunch_time} '
        f'({lunch_note}) · Transport {transport}</p>'
        f'<ol class="timeline">{"".join(timeline)}</ol>'
        + reservation_list(itinerary["reservations"]) + "</article>"
    )


def result_section(itineraries, status, origin, requested_count):
    """Render results and a button for the next portion of options."""
    shown = min(requested_count, len(itineraries))
    cards = "".join(
        itinerary_card(itinerary, number, origin)
        for number, itinerary in enumerate(itineraries[:shown], 1)
    )
    if not shown:
        return escape(status), "", ""
    status = f"{status} Showing {shown}."
    more = ""
    if shown < len(itineraries):
        more = (
            '<button class="more-options" type="submit" name="action" '
            f'value="more_{shown + PAGE_SIZE}">Show more itineraries</button>'
        )
    return escape(status), cards, more


def render_page(template, city_key, places, settings, choices, photo, *,
                itineraries=(), status="", shown=PAGE_SIZE):
    """Build the complete form and results page from validated local data."""
    city = CITIES[city_key]
    city_items = [(key, CITIES[key]["city"])
                  for key in ("new-york", "washington-dc", "baltimore")]
    attraction_options, attractions = place_section(
        places, "attraction", settings["attraction_filter"], choices
    )
    restaurant_options, restaurants = place_section(
        places, "restaurant", settings["restaurant_filter"], choices
    )
    selected = sum(
        value in {"required", "optional"} for value in choices.values()
    )
    lunch_count = sum(value == "lunch" for value in choices.values())
    selection_count = (
        f"Attractions selected: {selected} · Lunch options: {lunch_count}"
    )
    photo_credit = (
        "Photo: " + link(photo["source"], photo["author"]) + " · "
        + link(photo["license"], photo["license_name"])
        + " · Resized and cropped"
    )
    result_status, results, more = result_section(
        itineraries, status, city["origin"], shown
    )
    transport_items = [(mode, mode.title()) for mode in city["modes"]]
    return Template(template).substitute(
        city_label=escape(city["city"]),
        city_key=escape(city_key),
        city_options=options(city_items, city_key),
        origin_name=escape(city["origin"]),
        transport_options=radio_group(
            "mode", transport_items, settings["mode"]
        ),
        photo_image=escape(photo["image"]),
        photo_alt=escape(photo["alt"]),
        photo_caption=escape(photo["caption"]),
        photo_credit=photo_credit,
        departure=escape(settings["departure"]),
        return_by=escape(settings["return_by"]),
        budget=escape(settings["budget"]),
        lunch_from=escape(settings["lunch_from"]),
        lunch_until=escape(settings["lunch_until"]),
        selection_count=escape(selection_count),
        attraction_options=attraction_options,
        restaurant_options=restaurant_options,
        attractions=attractions,
        restaurants=restaurants,
        result_status=result_status,
        results=results,
        more_itineraries=more,
    )
