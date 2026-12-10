"""Run the Python day trip planner in a local browser."""

import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Timer
from urllib.parse import parse_qs, urlsplit

from city_catalogues import CITIES, load_catalogue
from planner import plan_trip
from web_view import PAGE_SIZE, render_page

WEB_DIR = Path(__file__).resolve().parent / "web"
DEFAULT_CITY = "new-york"
INITIAL_STATUS = "Find itineraries to see your day laid out here."
SETTING_DEFAULTS = {
    "departure": "09:30",
    "return_by": "16:00",
    "lunch_from": "12:00",
    "lunch_until": "13:30",
    "budget": "100",
    "attraction_filter": "",
    "restaurant_filter": "",
}
CITY_PHOTOS = {
    "new-york": {
        "image": "/nyc-hero.jpg",
        "caption": "Manhattan from Brooklyn Bridge Park",
        "alt": (
            "Manhattan’s skyline across the East River at dusk, "
            "viewed from Brooklyn Bridge Park"
        ),
        "author": "Arribas91",
        "source": (
            "https://commons.wikimedia.org/wiki/"
            "File:Manhattan_Skyline_from_Brooklyn_Bridge_Park.jpg"
        ),
        "license": "https://creativecommons.org/licenses/by-sa/3.0/",
        "license_name": "CC BY-SA 3.0",
    },
    "washington-dc": {
        "image": "/washington-hero.jpg",
        "caption": "Tidal Basin, Washington, DC",
        "alt": (
            "Cherry blossoms framing the Jefferson Memorial across "
            "the Tidal Basin"
        ),
        "author": "Syed07",
        "source": (
            "https://commons.wikimedia.org/wiki/"
            "File:Cherry_Blossoms_Around_the_Tidal_Basin_at_the_"
            "Thomas_Jefferson_Memorial.jpg"
        ),
        "license": "https://creativecommons.org/licenses/by-sa/4.0/",
        "license_name": "CC BY-SA 4.0",
    },
    "baltimore": {
        "image": "/baltimore-hero.jpg",
        "caption": "Inner Harbor, Baltimore",
        "alt": "Baltimore’s Inner Harbor viewed from Federal Hill Park",
        "author": "Sdkb",
        "source": (
            "https://commons.wikimedia.org/wiki/"
            "File:Baltimore%27s_Inner_Harbor,_viewed_from_a_slope_of_"
            "Federal_Hill_Park.jpg"
        ),
        "license": "https://creativecommons.org/licenses/by-sa/4.0/",
        "license_name": "CC BY-SA 4.0",
    },
}

ASSETS = {
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    **{
        photo["image"]: (photo["image"].lstrip("/"), "image/jpeg")
        for photo in CITY_PHOTOS.values()
    },
}


def initial_choices(city):
    """Return the destination's default attraction and lunch selections."""
    return {
        **city["default_attractions"],
        **dict.fromkeys(city["default_restaurants"], "lunch"),
    }


def form_values(fields, city, places, retain_choices):
    """Normalize trip settings and preserve valid selections across filters."""
    settings = {
        name: fields.get(name, default)
        for name, default in SETTING_DEFAULTS.items()
    }
    selected_mode = fields.get("mode")
    settings["mode"] = (
        selected_mode if selected_mode in city["modes"] else city["modes"][0]
    )
    if not retain_choices:
        settings["attraction_filter"] = settings["restaurant_filter"] = ""
        return settings, initial_choices(city)

    choices = {}
    for place_id, place in places.items():
        choice = fields.get(f"choice_{place_id}", "")
        allowed = (
            {"required", "optional"} if place["kind"] == "attraction"
            else {"lunch"}
        )
        if choice in allowed:
            choices[place_id] = choice
    for kind in ("attraction", "restaurant"):
        key = f"{kind}_filter"
        categories = {place["category"] for place in places.values()
                      if place["kind"] == kind}
        if settings[key] not in categories:
            settings[key] = ""
    return settings, choices


def search_itineraries(places, travel, settings, choices):
    """Run the planner for the submitted form and describe the result."""
    required = [key for key, value in choices.items() if value == "required"]
    optional = [key for key, value in choices.items() if value == "optional"]
    restaurants = [key for key, value in choices.items() if value == "lunch"]
    try:
        itineraries, rejected = plan_trip(
            places, travel, required, optional, restaurants,
            departure=settings["departure"], return_by=settings["return_by"],
            budget=settings["budget"], lunch_from=settings["lunch_from"],
            lunch_until=settings["lunch_until"],
        )
    except ValueError as error:
        return [], str(error)
    if not itineraries:
        message = "No itinerary fits these selections."
        if rejected:
            message += " " + rejected.most_common(1)[0][0]
        return [], message
    viable_lunches = len({option["lunch_id"] for option in itineraries})
    lunch_label = "1 restaurant" if viable_lunches == 1 else (
        f"{viable_lunches} restaurants"
    )
    count = len(itineraries)
    option_label = (
        "1 distinct option" if count == 1 else f"{count} distinct options"
    )
    status = f"Found {option_label} across {lunch_label}."
    if len(restaurants) == 1:
        status += " Select more lunch spots to compare restaurants."
    elif viable_lunches < len(restaurants):
        total_lunches = len(restaurants)
        status += f" {viable_lunches} of your {total_lunches} lunch spots fit."
    return itineraries, status


class PlannerHandler(BaseHTTPRequestHandler):
    """Serve static presentation assets and handle local trip forms."""

    def send_content(self, body, content_type):
        """Send a UTF-8 page or a bundled asset with its content type."""
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy", "default-src 'self'; script-src 'none'"
        )
        self.end_headers()
        self.wfile.write(body)

    def show_page(self, fields):
        """Select a catalogue, handle the action, and render the page."""
        city_key = fields.get("city", DEFAULT_CITY)
        if city_key not in CITIES:
            self.send_error(
                HTTPStatus.BAD_REQUEST, "Choose a city from the list."
            )
            return
        city = CITIES[city_key]
        datasets = self.server.datasets[city_key]
        places, _ = datasets["walk"]
        retain_choices = fields.get("loaded_city") == city_key
        settings, choices = form_values(fields, city, places, retain_choices)
        action = fields.get("action", "")
        itineraries, status, shown = [], INITIAL_STATUS, PAGE_SIZE
        if retain_choices and (action == "plan" or action.startswith("more_")):
            _, travel = datasets[settings["mode"]]
            itineraries, status = search_itineraries(
                places, travel, settings, choices
            )
            if action.startswith("more_"):
                try:
                    shown = max(PAGE_SIZE, int(action.removeprefix("more_")))
                except ValueError:
                    shown = PAGE_SIZE
        page = render_page(
            self.server.template, city_key, places, settings, choices,
            CITY_PHOTOS[city_key], itineraries=itineraries, status=status,
            shown=shown,
        )
        self.send_content(page.encode(), "text/html; charset=utf-8")

    def do_GET(self):
        """Render a destination page or return a named static asset."""
        target = urlsplit(self.path)
        if target.path == "/":
            fields = parse_qs(target.query)
            city_key = fields.get("city", [DEFAULT_CITY])[0]
            self.show_page({"city": city_key})
        elif target.path in ASSETS:
            name, content_type = ASSETS[target.path]
            self.send_content((WEB_DIR / name).read_bytes(), content_type)
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self):
        """Read a bounded URL-encoded form and re-render the relevant page."""
        if urlsplit(self.path).path != "/":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content_type = self.headers.get_content_type()
        if content_type != "application/x-www-form-urlencoded":
            self.send_error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 8192:
                raise ValueError("Expected a trip form of at most 8 KB.")
            form = self.rfile.read(size).decode("utf-8")
            fields = parse_qs(form, keep_blank_values=True, max_num_fields=100)
        except (UnicodeError, ValueError) as error:
            self.send_error(HTTPStatus.BAD_REQUEST, str(error))
            return
        self.show_page({name: values[0] for name, values in fields.items()})


def make_server():
    """Read the catalogues and bind the local server on an available port."""
    datasets = {key: load_catalogue(key) for key in CITIES}
    template = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), PlannerHandler)
    server.datasets = datasets
    server.template = template
    return server


def main():
    """Open the planner in the default browser and serve until stopped."""
    try:
        server = make_server()
    except (OSError, ValueError) as error:
        raise SystemExit(f"Couldn’t load the planner: {error}") from error
    with server:
        url = f"http://127.0.0.1:{server.server_port}"
        print(f"Day Trip Planner: {url}", flush=True)
        print("Stop the run in PyCharm when you're done.", flush=True)
        Timer(0.2, webbrowser.open, args=(url,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
