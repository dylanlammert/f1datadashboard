"""Historical race outlook and transparent hypothetical weather scenarios.

Forecast inputs use completed laps up to the selected lap. A race's future
laps, its final results, and its future weather are not used to predict it.
Weather and tyre sensitivities are assumptions, NOT calibrated rain ML.
"""

import math

import pandas as pd

WEATHER_OPTIONS = ("Recorded", "Dry", "Light rain", "Heavy rain")
PIT_OPTIONS = ("Keep current tyres", "Pit for INTERMEDIATE", "Pit for WET", "Pit for MEDIUM", "Pit for HARD", "Pit for SOFT")

# Illustrative seconds added per remaining lap versus the reference dry tyre.
# These are adjustable simulation assumptions, not measured F1 performance.
WEATHER_PENALTY = {
    "Dry": {"SOFT": 0.0, "MEDIUM": 0.15, "HARD": 0.30,
            "INTERMEDIATE": 3.0, "WET": 5.0},
    "Light rain": {"SOFT": 3.2, "MEDIUM": 3.0, "HARD": 3.4,
                   "INTERMEDIATE": 0.5, "WET": 2.0},
    "Heavy rain": {"SOFT": 11.0, "MEDIUM": 10.5, "HARD": 11.5,
                   "INTERMEDIATE": 2.2, "WET": 0.5},
}


def _weather_seconds(value):
    if value is None or pd.isna(value):
        return None
    if isinstance(value, (float, int)):
        return float(value)
    try:
        result = pd.to_timedelta(str(value)).total_seconds()
        return float(result) if math.isfinite(result) else None
    except (ValueError, TypeError, OverflowError):
        return None


def _recorded_condition(weather, cutoff_time):
    """Only samples recorded at or before the selected lap end are eligible."""
    if weather is None or weather.empty or cutoff_time is None:
        return "Dry", False
    samples = weather.copy()
    samples["_seconds"] = samples["sample_time"].map(_weather_seconds)
    samples = samples.dropna(subset=["_seconds"])
    samples = samples[samples["_seconds"] <= cutoff_time]
    if samples.empty:
        return "Dry", False
    sample = samples.sort_values("_seconds").iloc[-1]
    rain = pd.to_numeric(pd.Series([sample["rainfall"]]), errors="coerce").iloc[0]
    return ("Light rain" if pd.notna(rain) and rain > 0 else "Dry"), True


def _tyre(raw):
    tyre = str(raw).upper().strip()
    return tyre if tyre in WEATHER_PENALTY["Dry"] else "MEDIUM"


def _penalty(tyre, condition):
    return WEATHER_PENALTY[condition][_tyre(tyre)]


def _wear_cost(laps, tyre):
    """Simple convex remaining-stint wear cost, in seconds."""
    slope = 0.010 if _tyre(tyre) in ("INTERMEDIATE", "WET") else 0.015
    return slope * laps * (laps + 1) / 2.0


def pretrained_position_prior(session_id, dbhandler):
    """Use the approved local pre-trained race bundle if it is installed."""
    try:
        from ML.pretrained_race import MODEL_FILE, predict_pretrained_race
        if not MODEL_FILE.is_file():
            return {}, "unavailable"
        predictions = predict_pretrained_race(session_id, dbhandler)
        return dict(zip(
            predictions["driver_code"].astype(str).str.upper(),
            predictions["predicted_position"].astype(int),
        )), "pre-trained"
    except (ImportError, FileNotFoundError, ValueError, KeyError, OSError):
        # Weather scenarios still work if the team has not distributed the JSON.
        return {}, "unavailable"


def simulate_race(data, current_lap, weather="Recorded", focus_driver=None,
                  pit_action="Keep current tyres", pit_lap=None, pit_loss_s=22.0,
                  ai_prior=None):
    """Return driver-by-driver current order and hypothetical final outlook.

    `data` comes from DBhandler.getRaceSimulationInput(). The optional learned
    pre-race ranking is a weak, fading prior over the first ten laps. Weather
    and future tyre/stop effects remain explicit scenario assumptions.
    """
    if weather not in WEATHER_OPTIONS:
        raise ValueError("Unknown weather scenario")
    if pit_action not in PIT_OPTIONS:
        raise ValueError("Unknown pit action")
    if not 0 <= float(pit_loss_s) <= 120:
        raise ValueError("Pit loss must be 0 to 120 seconds")

    laps = data["laps"].copy()
    if laps.empty:
        raise ValueError("No lap data is available for this race")
    race = data["race"]
    total_laps = int(race.get("total_laps") or laps["lap_number"].max())
    lap = int(current_lap)
    if lap < 1 or lap >= total_laps:
        raise ValueError(f"Select a lap between 1 and {total_laps - 1}")
    if pit_lap is None:
        pit_lap = lap + 1
    pit_lap = int(pit_lap)
    if not lap < pit_lap <= total_laps:
        raise ValueError("Pit lap must be after the selected lap and within the race")

    # Strict cutoff: no future lap times, tyre choices, positions, or weather.
    past = laps.loc[laps["lap_number"].le(lap)].copy()
    here = past.loc[past["lap_number"].eq(lap)].copy()
    here = here.sort_values("driver").drop_duplicates("driver", keep="last")
    if here.empty:
        raise ValueError(f"No completed laps recorded for lap {lap}")
    here["position"] = pd.to_numeric(here["position"], errors="coerce")
    here["lap_end_time"] = pd.to_numeric(here["lap_end_time"], errors="coerce")

    # Recorded standings first; use lap completion time when position is absent.
    has_position = here["position"].notna().any()
    if has_position:
        here = here.sort_values(["position", "lap_end_time", "driver"],
                                na_position="last")
    elif here["lap_end_time"].notna().any():
        here = here.sort_values(["lap_end_time", "driver"], na_position="last")
    else:
        here = here.sort_values("driver")
    here = here.reset_index(drop=True)
    here["current_position"] = range(1, len(here) + 1)

    valid_end = here["lap_end_time"].dropna()
    leader_time = float(here["lap_end_time"].iloc[0]) if pd.notna(here["lap_end_time"].iloc[0]) else None
    cutoff_time = float(valid_end.max()) if not valid_end.empty else None
    recorded, weather_found = _recorded_condition(data.get("weather"), cutoff_time)
    scenario_weather = recorded if weather == "Recorded" else weather

    past["lap_time_seconds"] = pd.to_numeric(past["lap_time_seconds"], errors="coerce")
    past["is_pit_lap"] = pd.to_numeric(past["is_pit_lap"], errors="coerce").fillna(0)
    candidates = past.loc[
        past["lap_time_seconds"].between(40.0, 360.0)
        & past["is_pit_lap"].eq(0)
        & past["lap_number"].gt(1)
    ].sort_values("lap_number")
    # Prefer green-flag pace to avoid safety-car distortions. If no clean
    # green laps exist yet, use known laps rather than any future observations.
    green = candidates.loc[
        candidates["track_status"].isna()
        | candidates["track_status"].astype(str).eq("1")
    ]
    good = green if not green.empty else candidates
    pool = good["lap_time_seconds"]
    fallback_pace = float(pool.median()) if not pool.empty else 100.0
    remaining = total_laps - lap
    focus = str(focus_driver or "").upper()
    if pit_action != "Keep current tyres" and focus not in set(here["driver"].astype(str).str.upper()):
        raise ValueError("Select an active driver for the pit strategy")

    ai_prior = ai_prior or {}
    prior_weight = max(0.0, 1.0 - (lap - 1) / 10.0)
    results = []
    for _, row in here.iterrows():
        code = str(row["driver"]).upper()
        recent = good.loc[good["driver"].eq(code), "lap_time_seconds"].tail(5)
        if recent.empty:
            recent = past.loc[
                past["driver"].eq(code) & past["lap_time_seconds"].between(40.0, 360.0),
                "lap_time_seconds",
            ].tail(5)
        pace = float(recent.median()) if not recent.empty else fallback_pace
        tyre = _tyre(row.get("compound"))
        end_time = row["lap_end_time"]
        if leader_time is not None and pd.notna(end_time):
            gap = float(end_time) - leader_time
            if not 0 <= gap <= 2 * fallback_pace:
                gap = (int(row["current_position"]) - 1) * 2.5
        else:
            gap = (int(row["current_position"]) - 1) * 2.5

        # Learned pre-race ordering provides a modest bias only while lap
        # history is scarce. No future race results enter the estimate.
        ai_bias = 0.0
        if code in ai_prior:
            ai_bias = (int(ai_prior[code]) - int(row["current_position"])) * 1.5 * prior_weight
        baseline_score = gap + remaining * pace + _wear_cost(remaining, tyre) + ai_bias
        baseline_weather_penalty = _penalty(tyre, recorded)
        scenario_delta = _penalty(tyre, scenario_weather) - baseline_weather_penalty
        scenario_wear = _wear_cost(remaining, tyre)
        scenario_score = gap + remaining * (pace + scenario_delta) + scenario_wear + ai_bias
        final_tyre = tyre
        pit_description = "No simulated stop"

        if code == focus and pit_action != "Keep current tyres":
            new_tyre = pit_action.rsplit(" ", 1)[-1]
            before = pit_lap - lap - 1
            after = remaining - before
            # Complete laps until the pit lap on current tyres, then use new tyres.
            delta_before = _penalty(tyre, scenario_weather) - baseline_weather_penalty
            delta_after = _penalty(new_tyre, scenario_weather) - baseline_weather_penalty
            scenario_wear = _wear_cost(before, tyre) + _wear_cost(after, new_tyre)
            scenario_score = (gap + remaining * pace + before * delta_before
                              + after * delta_after + scenario_wear + float(pit_loss_s)
                              + ai_bias)
            final_tyre = new_tyre
            pit_description = f"Pit lap {pit_lap}: {new_tyre}"
            scenario_delta = (before * delta_before + after * delta_after) / remaining

        results.append({
            "driver": code,
            "current_position": int(row["current_position"]),
            "tyre": tyre,
            "forecast_tyre": final_tyre,
            "estimated_pace_s": round(pace, 2),
            "gap_estimate_s": round(gap, 2),
            "weather_adjustment_s_per_lap": round(scenario_delta, 2),
            "estimated_time_change_s": round(scenario_score - baseline_score, 2),
            "baseline_score": baseline_score,
            "scenario_score": scenario_score,
            "strategy": pit_description,
        })

    frame = pd.DataFrame(results)
    base_order = frame.sort_values(["baseline_score", "current_position", "driver"])
    scenario_order = frame.sort_values(["scenario_score", "current_position", "driver"])
    frame["baseline_position"] = frame["driver"].map(
        {d: i + 1 for i, d in enumerate(base_order["driver"])}
    )
    frame["scenario_position"] = frame["driver"].map(
        {d: i + 1 for i, d in enumerate(scenario_order["driver"])}
    )
    frame["gain_vs_baseline"] = frame["baseline_position"] - frame["scenario_position"]
    frame["gain_vs_now"] = frame["current_position"] - frame["scenario_position"]
    frame = frame.sort_values(["scenario_position", "driver"]).reset_index(drop=True)
    # Final results are kept entirely separate from the forecast.
    frame.attrs.update({
        "lap": lap,
        "total_laps": total_laps,
        "recorded_weather": recorded if weather_found else "Unknown (dry fallback)",
        "scenario_weather": scenario_weather,
        "weather_recorded": weather_found,
        "remaining_laps": remaining,
        "method": "Recent clean-lap pace + optional pre-race ML ranking + illustrative scenario assumptions",
        "ai_prior_used": bool(ai_prior) and prior_weight > 0,
    })
    return frame
