"""Portable pre-race finishing-position model.

Train using historical race results locally, then predict with one race loaded.
The JSON bundle stores fitted coefficients and derived pre-race form summaries,
not a copy of the original race database. Confirm redistribution rights before
committing or sharing the trained bundle.
"""

import json
import logging
import os
import shutil
import sqlite3
import sys
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path

import pandas as pd

from ML.race_outcome import (
    FEATURES,
    MIN_TRAIN_RACES,
    TEAM_ALIASES,
    load_results,
    train,
)

MODEL_FILE = Path(__file__).with_name("race_outcome_pretrained.json")
PROFILE_FEATURES = [key for key in FEATURES if key != "grid_position"]
BUNDLE_VERSION = 1


def _fitted_model(history: pd.DataFrame) -> dict:
    fitted = train(history)
    return {
        "intercept": float(fitted.intercept_),
        "weights": [float(value) for value in fitted.coef_],
    }


def _pre_race_profile(row) -> dict:
    return {key: float(row[key]) for key in PROFILE_FEATURES}


def _current_profiles(history: pd.DataFrame) -> dict:
    """Driver and team form at the end of the local training history."""
    drivers = {}
    for driver_code, rows in history.groupby("driver_code"):
        rows = rows.sort_values("race_index")
        recent = rows.tail(5)
        drivers[str(driver_code).upper()] = {
            "driver_form": float(recent["finish_position"].mean()),
            "driver_gain": float((recent["grid_position"] - recent["finish_position"]).mean()),
            "driver_dnf_rate": float(rows.tail(10)["dnf"].mean()),
        }

    team_races = (
        history.groupby(["team", "race_index"], as_index=False)["finish_position"].mean()
    )
    teams = {}
    for team, rows in team_races.groupby("team"):
        teams[str(team)] = float(
            rows.sort_values("race_index").tail(5)["finish_position"].mean()
        )
    return {"drivers": drivers, "teams": teams}


def build_bundle(df: pd.DataFrame, progress_callback=None) -> dict:
    """Build walk-forward historical snapshots and a model for later seasons."""
    if df.empty or df["race_index"].nunique() <= MIN_TRAIN_RACES:
        raise ValueError(f"Need more than {MIN_TRAIN_RACES} historical races with results.")

    df = df.sort_values(["race_index", "finish_position"]).copy()
    # The legacy feature builder fills a debut driver's DNF rate using the
    # full dataset average. Replace that fallback using strictly earlier races.
    grouped = df.groupby("race_index")["dnf"].agg(["sum", "count"]).sort_index()
    prior = grouped.cumsum().shift(1, fill_value=0)
    default_rates = {
        index: float(prior.at[index, "sum"] / prior.at[index, "count"])
        if prior.at[index, "count"] else 0.0
        for index in grouped.index
    }
    first_driver_race = df.groupby("driver_code").cumcount().eq(0)
    df.loc[first_driver_race, "driver_dnf_rate"] = (
        df.loc[first_driver_race, "race_index"].map(default_rates)
    )

    race_indices = sorted(df["race_index"].unique())
    eligible_race_indices = [
        race_index
        for race_index in race_indices
        if df.loc[df["race_index"] < race_index, "race_index"].nunique()
        >= MIN_TRAIN_RACES
    ]
    training_steps = len(eligible_race_indices) + 1
    snapshots = {}
    for race_index in race_indices:
        history = df[df["race_index"] < race_index]
        if history["race_index"].nunique() < MIN_TRAIN_RACES:
            continue
        race = df[df["race_index"] == race_index]
        year = int(race["year"].iloc[0])
        event = str(race["event_name"].iloc[0])
        key = f"{year}|{event}"
        if key in snapshots:
            raise ValueError(f"Duplicate historical race key: {key}")
        model = _fitted_model(history)
        snapshot_profiles = {}
        team_profiles = {}
        for _, row in race.iterrows():
            driver = str(row["driver_code"]).upper()
            snapshot_profiles[driver] = _pre_race_profile(row)
            team_profiles[str(row["team"])] = float(row["team_form"])
        snapshots[key] = {
            "model": model,
            "drivers": snapshot_profiles,
            "teams": team_profiles,
            "default_dnf_rate": float(history["dnf"].mean()),
        }
        if progress_callback is not None:
            progress_callback(
                "Training model",
                len(snapshots),
                training_steps,
                f"Fitting {event} {year}",
            )

    if not snapshots:
        raise ValueError("No eligible race snapshots were generated.")
    profiles = _current_profiles(df)
    future_model = _fitted_model(df)
    if progress_callback is not None:
        progress_callback(
            "Training model",
            training_steps,
            training_steps,
            "Fitting future-race model",
        )
    return {
        "version": BUNDLE_VERSION,
        "features": list(FEATURES),
        "trained_through_year": int(df["year"].max()),
        "trained_through_date": str(pd.to_datetime(df["date"]).max().date()),
        "training_race_count": int(df["race_index"].nunique()),
        "historical": snapshots,
        "future": {
            "model": future_model,
            "drivers": profiles["drivers"],
            "teams": profiles["teams"],
            "default_dnf_rate": float(df["dnf"].mean()),
        },
    }


def train_bundle(
    db_path=None,
    model_path=MODEL_FILE,
    progress_callback=None,
    session_ids=None,
):
    """Train on selected historical races and save a compact JSON bundle."""
    if progress_callback is not None:
        progress_callback("Preparing data", 0, 1, "Reading historical race results")
    if db_path is None:
        data = load_results()
    else:
        data = load_results(str(db_path))
    if session_ids is not None:
        data = data[data["session_id"].isin(session_ids)].copy()
        if data.empty:
            raise ValueError("No training results found for the selected races.")
    if progress_callback is not None:
        progress_callback(
            "Preparing data",
            1,
            1,
            f"Loaded {data['race_index'].nunique()} races",
        )
    bundle = build_bundle(data, progress_callback=progress_callback)
    target = Path(model_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if progress_callback is not None:
        progress_callback("Saving model", 0, 1, str(target))
    target.write_text(json.dumps(bundle, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    if progress_callback is not None:
        progress_callback(
            "Saving model",
            1,
            1,
            f"Trained on {bundle['training_race_count']} races; model JSON saved",
        )
    return bundle


def _load_bundle(model_path):
    path = Path(model_path)
    if not path.is_file():
        raise FileNotFoundError(
            f"Pre-trained race model missing: {path}. Run: python -m ML.pretrained_race train"
        )
    bundle = json.loads(path.read_text(encoding="utf-8"))
    if bundle.get("version") != BUNDLE_VERSION or bundle.get("features") != FEATURES:
        raise ValueError("Pre-trained race model version or features do not match this code.")
    return bundle


def predict_pretrained_race(session_id: int, dbhandler, model_path=MODEL_FILE) -> pd.DataFrame:
    """Predict a race, logging expected model/data failures before re-raising."""
    try:
        return _predict_pretrained_race(session_id, dbhandler, model_path)
    except (OSError, ValueError, KeyError, sqlite3.Error) as error:
        print(
            f"Race prediction unavailable for session {session_id}: {error}",
            file=sys.stderr,
            flush=True,
        )
        raise


def _predict_pretrained_race(
    session_id: int,
    dbhandler,
    model_path=MODEL_FILE,
) -> pd.DataFrame:
    """Predict one local race without loading its historical races into the DB.

    The selected race must have a grid, driver codes and teams in its results
    tables. Its finish positions are displayed only as actual outcomes.
    Historical races use models and driver forms frozen before their race.
    For a later season, the model uses forms frozen at the training cutoff.
    """
    bundle = _load_bundle(model_path)
    race_info, drivers = dbhandler.getRacePredictionInput(session_id)
    year = int(race_info["year"])
    event = str(race_info["event_name"])
    key = f"{year}|{event}"
    if key in bundle["historical"]:
        selected = bundle["historical"][key]
        mode = "historical walk-forward"
    elif year > bundle["trained_through_year"]:
        selected = bundle["future"]
        mode = "frozen future model"
    else:
        raise ValueError(
            f"No leakage-safe pre-race snapshot for {event} {year}. "
            "Train with additional earlier races to cover it."
        )
    if drivers.empty:
        raise ValueError("No grid or driver results available for this session.")
    if drivers["grid_position"].isna().any():
        raise ValueError("Grid positions are missing for this session.")

    n = len(drivers)
    candidates = []
    for _, driver in drivers.iterrows():
        code = str(driver["driver_code"]).upper()
        team = TEAM_ALIASES.get(str(driver["team"]), str(driver["team"]))
        grid = float(driver["grid_position"])
        if grid <= 0:
            grid = float(n)  # pit-lane start

        stored = selected["drivers"].get(code)
        team_form = selected["teams"].get(team)
        if mode == "historical walk-forward" and stored:
            profile = stored
        else:
            driver_form = stored["driver_form"] if stored else (
                team_form if team_form is not None else n / 2.0
            )
            profile = {
                "driver_form": float(driver_form),
                "team_form": float(team_form if team_form is not None else driver_form),
                "driver_gain": float(stored["driver_gain"] if stored else 0.0),
                "driver_dnf_rate": float(
                    stored["driver_dnf_rate"] if stored else selected["default_dnf_rate"]
                ),
            }

        features = {"grid_position": grid, **profile}
        model = selected["model"]
        delta = float(model["intercept"]) + sum(
            weight * float(features[feature])
            for weight, feature in zip(model["weights"], FEATURES)
        )
        candidates.append({
            "driver_code": code,
            "full_name": driver["full_name"],
            "team": team,
            "grid_position": grid,
            "finish_position": driver["finish_position"],
            "score": grid + delta,
        })

    result = pd.DataFrame(candidates).sort_values(
        ["score", "grid_position", "driver_code"]
    ).reset_index(drop=True)
    result["predicted_position"] = range(1, len(result) + 1)
    result.attrs["model_mode"] = mode
    result.attrs["trained_through"] = bundle["trained_through_date"]
    return result[
        ["driver_code", "full_name", "team", "grid_position", "predicted_position", "finish_position"]
    ]


class _CLIProgressBar:
    def __init__(self):
        self.stream = sys.stderr
        self.is_tty = self.stream.isatty()
        self.last_line_length = 0

    def __call__(self, stage, current, total, status):
        fraction = min(max(current / total, 0), 1) if total else 1
        percent = round(fraction * 100)
        terminal_width = shutil.get_terminal_size((80, 20)).columns
        bar_width = 20
        filled = round(bar_width * fraction)
        bar = "#" * filled + "-" * (bar_width - filled)
        prefix = f"{stage}: [{bar}] {percent:3d}% "
        status_width = max(0, terminal_width - len(prefix) - 1)
        line = prefix + str(status)[:status_width]

        if self.is_tty:
            self.stream.write(
                "\r" + line + " " * max(0, self.last_line_length - len(line))
            )
            self.last_line_length = len(line)
        else:
            self.stream.write(line + "\n")
        self.stream.flush()

    def finish(self):
        if self.is_tty:
            self.stream.write("\n")
            self.stream.flush()


@contextmanager
def _quiet_training_output():
    previous_logging_disable = logging.root.manager.disable
    try:
        logging.disable(logging.CRITICAL)
        with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
            yield
    finally:
        logging.disable(previous_logging_disable)


def main():
    import argparse
    from tempfile import TemporaryDirectory

    parser = argparse.ArgumentParser(description="Train portable F1 race prediction bundle")
    parser.add_argument("command", choices=["train", "info"])
    parser.add_argument(
        "--db",
        default=None,
        help=(
            "Persistent training database path "
            "(default: temporary database removed after training)"
        ),
    )
    parser.add_argument("--model", default=str(MODEL_FILE))
    args = parser.parse_args()
    if args.command == "train":
        from ML.ensure_training_races import ensure_training_races

        progress = _CLIProgressBar()
        try:
            with _quiet_training_output():
                if args.db:
                    session_ids = ensure_training_races(
                        args.db, progress_callback=progress
                    )
                    train_bundle(
                        db_path=args.db,
                        model_path=args.model,
                        progress_callback=progress,
                        session_ids=session_ids,
                    )
                else:
                    with TemporaryDirectory(prefix="f1-race-training-") as temp_dir:
                        training_db = Path(temp_dir) / "training.db"
                        session_ids = ensure_training_races(
                            str(training_db),
                            progress_callback=progress,
                        )
                        train_bundle(
                            db_path=str(training_db),
                            model_path=args.model,
                            progress_callback=progress,
                            session_ids=session_ids,
                        )
        finally:
            progress.finish()

    else:
        result = _load_bundle(args.model)
        print(f"Model: {args.model}")
        print(f"Training races: {result['training_race_count']}")
        print(f"Historical snapshots: {len(result['historical'])}")
        print(f"Training cutoff: {result['trained_through_date']}")


if __name__ == "__main__":
    main()
