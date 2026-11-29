# AI Live Race Scenario Simulator

Interactive, read-only historical race outlook in the Data Analysis page.

## Dashboard workflow

1. Choose a loaded race on Home.
2. Open Data Analysis, select **AI Live Race Scenario Simulator**.
3. Select a completed lap. **Now** is the recorded running order at this lap.
4. Choose **Recorded**, **Dry**, **Light rain**, or **Heavy rain** for the *remaining* laps.
5. Optionally select an active driver, choose a tyre for a future pit stop, set pit lap and pit loss.
6. Press **Simulate** to compare baseline and scenario finishing-order estimates.

## Method and boundaries

- The forecast uses only recorded laps up to the selected lap. A driver's future lap times, later tyre changes, actual finish, and future weather do not enter the forecast.
- Base pace is a rolling median of recent completed non-pit laps, preferring green-flag laps.
- When an approved local `ML/race_outcome_pretrained.json` is available, its learned pre-race ranking acts as a **weak early-race prior** over the first 10 laps. This prior fades as observed laps become available. If no bundle is installed, the simulator works in pace-only mode.
- At a selected lap, recorded rain is inferred from the most recent weather sample **at or before** that lap. Rainfall is a binary field and is treated as *light rain*. A hypothetical **heavy rain** scenario is not inferred from recorded rainfall.
- Remaining-lap pace, tyre wear, fixed pit loss, and per-tyre weather penalties produce a projected running-order estimate.
- Weather and tyre penalty numbers are **illustrative assumptions**, not measured F1 performance or a validated weather machine-learning model. A scenario only changes the selected driver's pit strategy. Rivals are held on their current tyre compounds.
- Projected finishing order is not a race probability or a live telemetry forecast. Retired drivers and drivers without a completed lap at the selected lap are not forecast.
- This scenario model complements the independent pre-trained **AI Pre-Race Predictions vs Actual** feature and avoids requiring 10 historical races to run a scenario.

## Modules

- `Services/dbhandler.py`: read-only session, lap and weather queries.
- `ML/live_race_simulator.py`: scenario engine.
- `graphs/live_race_outlook.py`: Matplotlib figure.
- `UI/aiLiveRacePanel.py`: Qt controls, table and embedded chart.
- `UI/dataAnalysisPage.py`: graph factory registration and session changes.
- `tests/test_live_race_simulator.py`: isolated calculation and query tests.
- `scripts/smoke_live_race_simulator.py`: checks an actual loaded local race.

## Tests

```powershell
python -m unittest discover -s tests -p test_live_race_simulator.py -v
python -m scripts.smoke_live_race_simulator
python -m py_compile ML/live_race_simulator.py graphs/live_race_outlook.py UI/aiLiveRacePanel.py UI/dataAnalysisPage.py Services/dbhandler.py
```

In the dashboard, try a dry race halfway through. Run **Recorded** then **Heavy rain**, select a dry-tyre driver and **Pit for WET**. Inspect differences in baseline and scenario positions. These differences are hypothetical, not validated forecasts.
