"""Check the live race simulator against one loaded race in local f1_data.db."""

from Services.dbhandler import DBhandler
from ML.live_race_simulator import simulate_race
from graphs.live_race_outlook import build_live_race_outlook_figure


def main():
    db = DBhandler()
    try:
        row = db.conn.execute(
            """SELECT s.session_id, s.event_name, s.total_laps
               FROM sessions AS s
               WHERE LOWER(s.session_type) IN ('race', 'r')
                 AND EXISTS (
                    SELECT 1 FROM laps AS l
                    WHERE l.session_id = s.session_id AND l.lap_number >= 5
                 )
               ORDER BY s.year DESC, s.session_id DESC LIMIT 1"""
        ).fetchone()
        if row is None:
            raise ValueError("Load a race with at least five laps before running the smoke test")
        race_id, event_name, _ = row
        data = db.getRaceSimulationInput(race_id)
        available = sorted(data["laps"]["lap_number"].dropna().unique())
        lap = max(2, min(15, int(available[-1]) - 1))
        baseline = simulate_race(data, current_lap=lap)
        assert len(baseline) >= 2, "Need multiple drivers at selected lap"
        focused = baseline.sort_values("current_position")["driver"].iloc[0]
        scenario = simulate_race(
            data, current_lap=lap, weather="Heavy rain", focus_driver=focused,
            pit_action="Pit for WET", pit_lap=lap + 1,
        )
        figure = build_live_race_outlook_figure(scenario)
        assert len(figure.axes) == 1
        assert len(scenario) == len(baseline)
        print("Race:", event_name)
        print("Simulation lap:", lap)
        print("Drivers forecast:", len(scenario))
        print("Selected driver:", focused)
        print("Baseline condition:", baseline.attrs["recorded_weather"])
        print("Scenario condition:", scenario.attrs["scenario_weather"])
        print("Graph axes:", len(figure.axes))
        print("LIVE RACE SIMULATOR SMOKE TEST PASSED")
    finally:
        db.close()


if __name__ == "__main__":
    main()
