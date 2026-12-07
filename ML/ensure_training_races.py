"""Load completed F1 races from all supported seasons for model training."""

import random
import sqlite3
from datetime import date

import fastf1
import pandas as pd

from ML.load_season_data import light_session
from ML.race_outcome import MIN_TRAIN_RACES
from Services.database import DB_PATH, DBhandler, load_session_into_db

TRAINING_START_YEAR = 2018
MIN_BALANCED_TRAINING_RACES = max(MIN_TRAIN_RACES + 1, 40)
MIN_RAINING_RACES = (MIN_BALANCED_TRAINING_RACES + 1) // 2
MIN_DRY_RACES = MIN_RAINING_RACES
TARGET_WEATHER_CLASSIFIED_RACES = MIN_RAINING_RACES + MIN_DRY_RACES
TRAINING_SESSION_CACHE_LIMIT = 500


def count_training_races(db_path=DB_PATH):
    with sqlite3.connect(db_path) as db:
        return db.execute("""
            SELECT COUNT(*) FROM sessions s
            WHERE s.session_type = 'Race'
            AND (
                SELECT COUNT(*) FROM results r
                WHERE r.session_id = s.session_id
            ) >= 10
        """).fetchone()[0]


def count_training_weather_mix(db_path=DB_PATH):
    with sqlite3.connect(db_path) as db:
        counts = db.execute("""
            WITH eligible_races AS (
                SELECT s.session_id
                FROM sessions s
                WHERE s.session_type = 'Race'
                AND (
                    SELECT COUNT(*) FROM results r
                    WHERE r.session_id = s.session_id
                ) >= 10
            ),
            race_weather AS (
                SELECT
                    session_id,
                    COUNT(rainfall) AS valid_samples,
                    MAX(CASE WHEN rainfall = 1 THEN 1 ELSE 0 END) AS has_rain
                FROM weather
                GROUP BY session_id
            )
            SELECT
                SUM(CASE
                    WHEN COALESCE(w.valid_samples, 0) > 0
                     AND COALESCE(w.has_rain, 0) = 1
                    THEN 1 ELSE 0
                END),
                SUM(CASE
                    WHEN COALESCE(w.valid_samples, 0) > 0
                     AND COALESCE(w.has_rain, 0) = 0
                    THEN 1 ELSE 0
                END)
            FROM eligible_races e
            LEFT JOIN race_weather w ON w.session_id = e.session_id
        """).fetchone()
    return int(counts[0] or 0), int(counts[1] or 0)


def get_balanced_training_session_ids(db_path=DB_PATH):
    """Return eligible wet/dry race IDs in equal numbers."""
    with sqlite3.connect(db_path) as db:
        rows = db.execute("""
            WITH eligible_races AS (
                SELECT s.session_id, s.year
                FROM sessions s
                WHERE s.session_type = 'Race'
                AND (
                    SELECT COUNT(*) FROM results r
                    WHERE r.session_id = s.session_id
                ) >= 10
            ),
            race_weather AS (
                SELECT
                    session_id,
                    COUNT(rainfall) AS valid_samples,
                    MAX(CASE WHEN rainfall = 1 THEN 1 ELSE 0 END) AS has_rain
                FROM weather
                GROUP BY session_id
            )
            SELECT e.session_id, COALESCE(w.valid_samples, 0), COALESCE(w.has_rain, 0)
            FROM eligible_races e
            LEFT JOIN race_weather w ON w.session_id = e.session_id
            ORDER BY e.year, e.session_id
        """).fetchall()

    rainy = [
        session_id
        for session_id, valid_samples, has_rain in rows
        if valid_samples > 0 and has_rain
    ]
    dry = [
        session_id
        for session_id, valid_samples, has_rain in rows
        if valid_samples > 0 and not has_rain
    ]
    balanced_count = min(len(rainy), len(dry))

    def evenly_spaced(session_ids):
        if len(session_ids) <= balanced_count:
            return session_ids
        if balanced_count == 1:
            return [session_ids[len(session_ids) // 2]]
        return [
            session_ids[
                round(index * (len(session_ids) - 1) / (balanced_count - 1))
            ]
            for index in range(balanced_count)
        ]

    return evenly_spaced(rainy) + evenly_spaced(dry)


def ensure_training_races(db_path=DB_PATH, progress_callback=None):
    def report_progress(status):
        if progress_callback is None:
            return
        progress = min(
            rainy / MIN_RAINING_RACES,
            dry / MIN_DRY_RACES,
            1.0,
        )
        progress_callback(
            "Loading races",
            round(progress * 100),
            100,
            status,
        )

    DBhandler(
        db_path,
        maxCachedSessions=TRAINING_SESSION_CACHE_LIMIT,
    ).close()

    current = count_training_races(db_path)
    rainy, dry = count_training_weather_mix(db_path)
    classified = rainy + dry
    print(
        f"Training races available: {current}; "
        f"weather classified: {classified}/{TARGET_WEATHER_CLASSIFIED_RACES} "
        f"({rainy} wet, {dry} dry; need {MIN_RAINING_RACES} of each)"
    )
    report_progress("Checking stored race data")

    import subprocess
    import sys

    report_progress("Checking FastF1 authentication")
    status = subprocess.run(
        [sys.executable, "-m", "fastf1", "auth", "f1tv", "--status"],
        capture_output=True,
        text=True,
        timeout=15,
    )

    output = (status.stdout + status.stderr).lower()

    if status.returncode != 0 or "not authenticated" in output:
        report_progress("FastF1 authentication is required")
        raise RuntimeError(
            "FastF1 is not authenticated. Cannot download missing "
            "historical races. Sign in to FastF1 or provide a database "
            "with enough completed races and weather observations "
            f"({MIN_RAINING_RACES} wet and {MIN_DRY_RACES} dry races)."
        )
    candidates = []

    years = range(TRAINING_START_YEAR, date.today().year + 1)
    for current_year, year in enumerate(years, start=1):
        if progress_callback is not None:
            progress_callback(
                "Checking schedules",
                current_year,
                len(years),
                f"Checking {year}",
            )
        schedule = fastf1.get_event_schedule(
            year, include_testing=False
        )

        for _, event in schedule.iterrows():
            round_number = int(event["RoundNumber"])

            if round_number < 1:
                continue

            if pd.Timestamp(event["EventDate"]).date() > date.today():
                continue

            candidates.append(
                (year, round_number, str(event["EventName"]))
            )

    random.Random(42).shuffle(candidates)

    with sqlite3.connect(db_path) as db:
        existing = set(db.execute(
            "SELECT year, event_name FROM sessions WHERE session_type = 'Race'"
        ).fetchall())

    report_progress("Searching historical race candidates")
    for index, (year, round_number, name) in enumerate(candidates, start=1):
        if (year, name) in existing:
            if progress_callback is not None:
                progress_callback(
                    "Loading races",
                    index,
                    len(candidates),
                    f"Already cached: {year} {name}",
                )
            continue

        if progress_callback is None:
            print(f"Loading {year} {name}...", flush=True)
        else:
            progress_callback(
                "Loading races",
                index,
                len(candidates),
                f"Loading {year} {name}",
            )

        try:
            session = light_session(year, round_number)
            load_session_into_db(
                session,
                db_path,
                max_cached_sessions=TRAINING_SESSION_CACHE_LIMIT,
                include_telemetry=False,
            )
            existing.add((year, name))
            current = count_training_races(db_path)
            rainy, dry = count_training_weather_mix(db_path)
            classified = rainy + dry
            if progress_callback is not None:
                progress_callback(
                    "Loading races",
                    index,
                    len(candidates),
                    f"Loaded {year} {name}",
                )
        except Exception as error:
            if progress_callback is None:
                print(f"Skipped {year} {name}: {error}")
            else:
                progress_callback(
                    "Loading races",
                    index,
                    len(candidates),
                    f"Skipped {year} {name} ({type(error).__name__})",
                )

    if rainy < MIN_RAINING_RACES or dry < MIN_DRY_RACES:
        report_progress("Historical race candidates exhausted")
        raise RuntimeError(
            "Historical race candidates were exhausted before the required "
            f"weather mix was available: {rainy} wet, {dry} dry "
            f"({classified} weather-classified races; {current} completed "
            "races total). Required: "
            f"{MIN_RAINING_RACES} wet and {MIN_DRY_RACES} dry races."
        )

    selected = get_balanced_training_session_ids(db_path)
    print(
        f"Training data ready: {len(selected)} balanced races "
        f"({len(selected) // 2} wet and {len(selected) // 2} dry); "
        f"{current} completed races available."
    )
    report_progress("Balanced race data is ready")
    return selected
