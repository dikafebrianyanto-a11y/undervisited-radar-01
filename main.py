"""Undervisited Radar — rank the next breakout Roblox games.

Reads every ``*.in`` file in MAKEFUN_INPUT_DIR (default ``/input``) and
writes the matching ``*.out`` file in MAKEFUN_OUTPUT_DIR (default
``/output``).  Each input is ``{"snapshot_date": ..., "games": [...]}``;
each output is ``{"ranked": [<game id>, ...]}`` with at most 10 ids.

Approach: despike each game's daily-visits series sequentially, fit a
log-linear growth slope on the despiked active days, shrink that slope
toward the platform drift (median slope of established games), adjust
for the favorites share, project 30 days of exponential growth, and
score each eligible game by log(projected visits / visits still needed
to reach 100k).  Hard filters drop spike games, old games, and noisy
fits; a joint drift + established-ratio test empties the list in
no-breakout weeks.  Stdlib only; deterministic; never exits non-zero
on bad input.
"""

import json
import math
import os
import sys

DEFAULT_SLOPE_STAR = 0.08
SHRINK = 0.7
FAV_WEIGHT = 1.0
FAV_BASE = 0.05
G_CAP = 0.18
SCORE_CUTOFF = 0.45
MAX_PICKS = 10
ELIGIBLE_VISITS = 25000
TARGET_VISITS = 100000
MAX_AGE_DAYS = 60
SPIKE_VALUE = 300
SPIKE_BASELINE = 50
SPIKE_RATIO = 5.0
RESID_LIMIT = 0.35
RESID_MIN_ACT = 7
DRIFT_EMPTY = -0.018
RATIO_EMPTY = 0.90
MIN_ESTABLISHED = 10
HORIZON = 30


def median(values):
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        return 0.0
    mid = n // 2
    if n % 2 == 1:
        return float(ordered[mid])
    return (float(ordered[mid - 1]) + float(ordered[mid])) / 2.0


def despike(daily):
    """Sequential despike; returns (despiked list, spike count)."""
    cleaned = []
    spikes = 0
    for value in daily:
        v = float(value)
        previous = [x for x in cleaned[-3:] if x > 0]
        # Only the previous up-to-3 despiked positive days count, so
        # walk back over the cleaned list collecting positives.
        if len(previous) < 3:
            previous = [x for x in cleaned if x > 0][-3:]
        if previous:
            baseline = median(previous)
            if v > SPIKE_VALUE and baseline > SPIKE_BASELINE and v > SPIKE_RATIO * baseline:
                spikes += 1
                cleaned.append(baseline)
                continue
        cleaned.append(v)
    return cleaned, spikes


def ols_log_slope(cleaned):
    """OLS slope of log(daily) on day index over active days.

    Returns (slope, resid_sd).  Slope is 0.0 when fewer than 2 active
    days; resid_sd defaults to 0.3 when fewer than 3 active days.
    """
    active = [(i, math.log(v)) for i, v in enumerate(cleaned) if v > 0]
    nact = len(active)
    if nact < 2:
        return 0.0, 0.3
    xs = [float(i) for i, _ in active]
    ys = [y for _, y in active]
    x_mean = sum(xs) / nact
    y_mean = sum(ys) / nact
    denom = sum((x - x_mean) ** 2 for x in xs)
    if denom == 0.0:
        return 0.0, 0.3
    numer = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys))
    slope = numer / denom
    intercept = y_mean - slope * x_mean
    if nact < 3:
        return slope, 0.3
    residuals = [y - (intercept + slope * x) for x, y in zip(xs, ys)]
    variance = sum(r * r for r in residuals) / nact
    return slope, math.sqrt(variance)


def game_features(game):
    """Despiked features for one game; None when it cannot be scored."""
    daily = game.get("daily_visits") or []
    cleaned, nspike = despike(daily)
    active = [v for v in cleaned if v > 0]
    nact = len(active)
    if nact == 0:
        return None
    slope, resid_sd = ols_log_slope(cleaned)
    if nact <= 1:
        level = cleaned[-1] if cleaned else 0.0
    else:
        tail = cleaned[-3:]
        level = sum(tail) / len(tail) if tail else 0.0
    visits = game.get("visits") or 0
    favorites = game.get("favorites") or 0
    if visits > 0:
        fav = favorites / visits
    else:
        fav = 0.0
    return {
        "id": game.get("id"),
        "visits": visits,
        "age": game.get("days_since_release") or 0,
        "nact": nact,
        "nspike": nspike,
        "slope": slope,
        "resid_sd": resid_sd,
        "level": level,
        "fav": fav,
        "need": TARGET_VISITS - visits,
        "cleaned": cleaned,
    }


def growth_sum(g):
    if g <= 1e-9:
        return float(HORIZON)
    return math.exp(g) * (math.exp(HORIZON * g) - 1.0) / (math.exp(g) - 1.0)


def rank_snapshot(data):
    games = data.get("games") or []

    established = []
    features = []
    for game in games:
        if not isinstance(game, dict):
            continue
        feat = game_features(game)
        if feat is None:
            continue
        features.append(feat)
        if feat["visits"] >= ELIGIBLE_VISITS:
            established.append(feat)

    if len(established) >= MIN_ESTABLISHED:
        drift = median([f["slope"] for f in established])
    else:
        drift = 0.0

    first_sum = 0.0
    last_sum = 0.0
    for feat in established:
        cleaned = feat["cleaned"]
        if not cleaned:
            continue
        first_sum += cleaned[0]
        last_sum += cleaned[-1]
    if first_sum == 0.0:
        est_ratio = 1.0
    else:
        est_ratio = last_sum / first_sum

    if drift < DRIFT_EMPTY and est_ratio < RATIO_EMPTY:
        return []

    scored = []
    for feat in features:
        if feat["visits"] >= ELIGIBLE_VISITS:
            continue
        if feat["age"] >= MAX_AGE_DAYS:
            continue
        if feat["nspike"] != 0:
            continue
        if feat["nact"] >= RESID_MIN_ACT and feat["resid_sd"] > RESID_LIMIT:
            continue
        level = feat["level"]
        need = feat["need"]
        if level <= 0.0 or need <= 0:
            continue
        if feat["nact"] <= 3:
            slope_star = DEFAULT_SLOPE_STAR
        else:
            slope_star = feat["slope"]
        g_eff = drift + SHRINK * (slope_star - drift) + FAV_WEIGHT * (feat["fav"] - FAV_BASE)
        if g_eff < 0.0:
            g_eff = 0.0
        elif g_eff > G_CAP:
            g_eff = G_CAP
        score = math.log(level * growth_sum(g_eff) / need)
        scored.append((score, level, feat["id"]))

    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    ranked = []
    for score, _level, gid in scored:
        if score < SCORE_CUTOFF:
            continue
        ranked.append(gid)
        if len(ranked) >= MAX_PICKS:
            break
    return ranked


def process_file(input_path, output_path):
    try:
        with open(input_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
        ranked = rank_snapshot(data)
    except Exception:
        ranked = []
    try:
        os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    except Exception:
        pass
    try:
        with open(output_path, "w", encoding="utf-8") as handle:
            json.dump({"ranked": ranked}, handle)
            handle.write("\n")
    except Exception:
        pass


def main():
    input_dir = os.environ.get("MAKEFUN_INPUT_DIR") or "/input"
    output_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    try:
        os.makedirs(output_dir, exist_ok=True)
    except Exception:
        pass
    try:
        names = sorted(os.listdir(input_dir))
    except Exception:
        return 0
    for name in names:
        if not name.endswith(".in"):
            continue
        stem = name[:-3]
        process_file(
            os.path.join(input_dir, name),
            os.path.join(output_dir, stem + ".out"),
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
