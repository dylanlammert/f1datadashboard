"""Fast, deterministic checks for the race scenario calculations and dashboard figure."""

import sqlite3
import unittest

import pandas as pd

from ML.live_race_simulator import simulate_race
from graphs.live_race_outlook import build_live_race_outlook_figure
from Services.dbhandler import DBhandler


DRIVERS = ("VER", "NOR", "LEC", "HAM", "RUS", "ALO")


def create_fixture(include_future=True):
    rows = []
    for index, driver in enumerate(DRIVERS):
        for lap in range(1, 26 if include_future else 11):
            pace = 87.0 + index * 0.55
            if lap > 10:
                pace += 30.0 + index * 9.0  # must not affect lap-10 forecast
            rows.append({
                "driver": driver,
                "lap_number": lap,
                "lap_time_seconds": pace,
                "position": index + 1,
                "compound": "MEDIUM" if index < 4 else "HARD",
                "tyre_life": lap,
                "is_pit_lap": 0,
                "track_status": "1",
                "lap_end_time": lap * 90 + index * 2.5,
            })
    return {
        "race": {"year": 2024, "event_name": "Test Grand Prix", "total_laps": 25},
        "laps": pd.DataFrame(rows),
        "weather": pd.DataFrame([
            {"sample_time": "00:10:00", "rainfall": 0},
            {"sample_time": "01:05:00", "rainfall": 1},
        ]),
    }


class SimulatorTests(unittest.TestCase):
    def test_does_not_use_future_laps(self):
        a = simulate_race(create_fixture(True), 10)
        b = simulate_race(create_fixture(False), 10)
        self.assertEqual(a["driver"].tolist(), b["driver"].tolist())
        self.assertEqual(a["scenario_score"].round(5).tolist(), b["scenario_score"].round(5).tolist())
        self.assertEqual(a.attrs["recorded_weather"], "Dry")

    def test_rain_scenario_changes_estimated_time(self):
        data = create_fixture()
        dry = simulate_race(data, 10, weather="Dry")
        wet = simulate_race(data, 10, weather="Heavy rain")
        self.assertTrue((wet["estimated_time_change_s"] > dry["estimated_time_change_s"]).all())
        self.assertEqual(len(wet), len(DRIVERS))

    def test_focused_pit_strategy_isolated(self):
        data = create_fixture()
        base = simulate_race(data, 10, weather="Heavy rain")
        pitted = simulate_race(data, 10, weather="Heavy rain", focus_driver="VER",
                               pit_action="Pit for WET", pit_lap=11, pit_loss_s=20)
        before = base.set_index("driver")
        after = pitted.set_index("driver")
        self.assertEqual(after.loc["VER", "forecast_tyre"], "WET")
        self.assertLess(after.loc["VER", "scenario_score"], before.loc["VER", "scenario_score"])
        for driver in DRIVERS[1:]:
            self.assertAlmostEqual(after.loc[driver, "scenario_score"], before.loc[driver, "scenario_score"])

    def test_ai_prior_fades_as_laps_accumulate(self):
        inputs = create_fixture()
        no_prior = simulate_race(inputs, 2)
        with_prior = simulate_race(inputs, 2, ai_prior={"VER": 6, "ALO": 1})
        self.assertTrue(with_prior.attrs["ai_prior_used"])
        self.assertNotEqual(
            no_prior.set_index("driver").loc["VER", "baseline_score"],
            with_prior.set_index("driver").loc["VER", "baseline_score"],
        )
        later = simulate_race(inputs, 10, ai_prior={"VER": 6, "ALO": 1})
        self.assertTrue(later.attrs["ai_prior_used"])
        after = simulate_race(inputs, 11, ai_prior={"VER": 6, "ALO": 1})
        self.assertFalse(after.attrs["ai_prior_used"])

    def test_figure_and_result_shape(self):
        frame = simulate_race(create_fixture(), 10, weather="Light rain")
        fig = build_live_race_outlook_figure(frame)
        self.assertEqual(len(fig.axes), 1)
        self.assertEqual(sorted(frame["scenario_position"].tolist()), list(range(1, 7)))

    def test_no_weather_samples_and_bad_lap(self):
        data = create_fixture()
        data["weather"] = pd.DataFrame(columns=["sample_time", "rainfall"])
        output = simulate_race(data, 10)
        self.assertFalse(output.attrs["weather_recorded"])
        with self.assertRaises(ValueError):
            simulate_race(data, 25)

    def test_database_handler_reads_only_one_race(self):
        conn = sqlite3.connect(":memory:")
        conn.executescript("""
            CREATE TABLE sessions (session_id INTEGER, year INTEGER, event_name TEXT,
                                  session_type TEXT, total_laps INTEGER);
            CREATE TABLE laps (session_id INTEGER, driver TEXT, lap_number INTEGER,
                               lap_time_seconds REAL, compound TEXT, tyre_life INTEGER,
                               is_pit_lap INTEGER, position INTEGER, lap_end_time REAL,
                               track_status TEXT);
            CREATE TABLE weather (session_id INTEGER, sample_time TEXT, rainfall INTEGER,
                                  air_temp REAL, track_temp REAL, humidity REAL);
        """)
        conn.executemany("INSERT INTO sessions VALUES (?, ?, ?, ?, ?)", [
            (1, 2024, "A Grand Prix", "Race", 25),
            (2, 2024, "B Grand Prix", "Race", 25),
        ])
        rows = create_fixture(False)["laps"]
        conn.executemany(
            "INSERT INTO laps VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [(1, r.driver, int(r.lap_number), float(r.lap_time_seconds),
              r.compound, int(r.tyre_life), int(r.is_pit_lap), int(r.position),
              float(r.lap_end_time), r.track_status)
             for r in rows.itertuples()],
        )
        conn.execute("INSERT INTO laps VALUES (2, 'BAD', 1, 55, 'SOFT', 1, 0, 1, 80, '1')")
        conn.execute("INSERT INTO weather VALUES (1, '00:10:00', 0, 20, 30, 40)")
        conn.commit()
        db = DBhandler.__new__(DBhandler)
        db.conn = conn
        try:
            inputs = db.getRaceSimulationInput(1)
            self.assertEqual(inputs["race"]["event_name"], "A Grand Prix")
            self.assertEqual(set(inputs["laps"]["driver"]), set(DRIVERS))
            self.assertEqual(len(simulate_race(inputs, 10)), len(DRIVERS))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
