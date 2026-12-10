# Personalized Day Trip Planner

EN.540.635 Software Carpentry final project by Shannon Chen and Sherry He.

Plan a Saturday trip by choosing a city, budget, travel mode, latest return time, and preferred lunch window. Mark attractions as required or optional and choose restaurants you would be happy to try. The planner produces timed itineraries with estimated costs and a reservation checklist where booking information is available.

## Requirements

- Python 3.12, as used in the course Anaconda environment
- A web browser
- No third-party Python packages, API keys, or network connection for itinerary calculation. Venue, map, and reservation links open external websites.

## Run the planner

From the repository root, run:

```bash
python app.py
```

In PyCharm, open the repository folder and run `app.py` using the Python 3.12 interpreter. The app opens in your default browser. If that does not happen, open the local address printed in the console. Stop the Python run when you're finished.

1. Select a city and click **Load city**.
2. Enter the trip settings. Use **Category** and **Cuisine**, then click the nearby **Filter** button to narrow the lists.
3. Choose up to five attractions and five acceptable lunch spots. Each itinerary has at least one attraction and exactly one lunch spot.
4. Click **Find itineraries**. Use **Show more itineraries** to see additional feasible combinations.

### Example demo

Choose New York and keep the default settings. Pick **David Zwirner** as must-visit and **Gagosian** as optional. Select **Pastis** and **RH Rooftop Restaurant**, then click **Find itineraries**. The estimates for those lunch options are **$52** and **$72** per person. Both galleries are free and walking costs $0. The results show arrival and departure times, total cost, and booking links where available.

To run Shannon's standalone Baltimore route evaluator demo, use one of these commands:

```bash
python demo.py
python demo.py --mode bus
python demo.py --mode rideshare --budget 150
```

## How the planner works

1. `city_catalogues.py` loads the CSVs and builds a lookup table for travel between stops.
2. `planner.py` filters places by category, generates subsets of optional attractions and visit orders, and calls `route_evaluator.py` for each candidate.
3. `route_evaluator.py` checks the schedule, opening and closing times, budget, and return deadline. It also builds the booking checklist.
4. `planner.py` ranks feasible orders by lunch-window fit, number of optional stops, estimated cost, and return time. It keeps the best visit order for each set of stops and shows the best option for each feasible lunch venue before showing further combinations.
5. `app.py` handles requests, and `web_view.py` renders the form and results in Python. The files under `web/` provide the HTML layout, CSS styling, and locally bundled city photographs.

With `m` required attractions, `o` optional attractions, and `r` possible restaurants, the generator considers at most `r × sum(comb(o, k) × factorial(m + k + 1))` visit orders for `k` from 0 to `o`. This is why the interactive planner caps the number of selected stops.

## Data and estimates

| City | Start and return point | Travel modes |
| --- | --- | --- |
| New York | Spring St subway station (6 train) | Walk |
| Washington, DC | Archives–Navy Memorial–Penn Quarter Metro | Walk |
| Baltimore | Baltimore Visitor Center | Walk, bus, rideshare |

New York and DC use curated CSVs in `data/catalogues/`. Each row records a category, a sample Saturday visit window, a visit-duration estimate, an estimated cost, coordinates, and venue and map links. Restaurant ratings are sourced December 2026 snapshots.

For New York and DC, walking times are estimated from straight-line distances with a multiplier for street detours. Baltimore uses the original sample CSVs, travel times, and fares. Confirm opening hours, current prices, and timed tickets on venue pages before visiting.

## Run the tests

```bash
python -m unittest -v
```

The tests cover data loading, route feasibility and reservations, time and budget validation, category filtering, ranking, and how the planner groups similar itineraries.

## Contributions and sources

- **Shannon** developed the Baltimore sample datasets and travel tables, CSV loader, route evaluator, reservation checklist, evaluator demo, and evaluator tests.
- **Sherry** worked on place selection, route generation and ranking, the browser interface, the New York and DC catalogues, and planner tests.
- Venue, data, and rating sources appear in the catalogue rows. The browser also credits the bundled photos and links to their licenses.

### Photo credits

| City | Photographer and license |
| --- | --- |
| New York | [Arribas91, CC BY-SA 3.0](https://commons.wikimedia.org/wiki/File:Manhattan_Skyline_from_Brooklyn_Bridge_Park.jpg) |
| Washington, DC | [Syed07, CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:Cherry_Blossoms_Around_the_Tidal_Basin_at_the_Thomas_Jefferson_Memorial.jpg) |
| Baltimore | [Sdkb, CC BY-SA 4.0](https://commons.wikimedia.org/wiki/File:Baltimore%27s_Inner_Harbor,_viewed_from_a_slope_of_Federal_Hill_Park.jpg) |

All three photos are resized and cropped in the browser.
