# Day Trip Planner

Sherry and Shannon

This part of our project checks one route at a time. It uses opening hours, travel times, and the return deadline to make a schedule. It checks the total cost against the budget, tries to fit lunch into the preferred time, and lists booking links.

## Run the demo

Use Python 3.9 or newer. The code uses the Python standard library.

```bash
python demo.py
python demo.py --mode bus
python demo.py --mode rideshare --budget 150
```

The first command uses walking. Run `python -m unittest -v` to run the tests.

## Project files

- `route_evaluator.py` loads the data and checks each route.
- `demo.py` runs a sample Saturday trip in Baltimore.
- `test_route_evaluator.py` tests the route checks.
- `data/` contains the attractions, restaurants, and travel data.

To use this module in the planner, call `load_data()` once for the chosen travel mode, then call `evaluate_route()` for each list of stops.

Travel times and meal costs are estimates. Venue sources are in the CSV files. The bus cost uses the [MTA regular fare](https://www.mta.maryland.gov/regular-fares).
