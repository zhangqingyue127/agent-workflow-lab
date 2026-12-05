"""Reconstruct the archived two-stage sector structure rule from its four input metrics."""
import pandas as pd


def structure_snapshot(path, display_days):
    cols = ["day", "industry"] + [f"{window}_{metric}_mean" for window in ("sig", "lab") for metric in ("breadth", "topk")]
    frame = pd.read_parquet(path, columns=cols).sort_values(["industry", "day"]).reset_index(drop=True)

    def past_median(series):
        return series.shift(1).rolling(40, min_periods=8).median()

    for window in ("sig", "lab"):
        breadth = frame[f"{window}_breadth_mean"]
        concentration = frame[f"{window}_topk_mean"]
        sector = frame["industry"]
        gap = breadth - breadth.groupby(sector).transform(past_median)
        gap -= concentration - concentration.groupby(sector).transform(past_median)
        rank = gap.groupby(frame.day).rank(pct=True)
        frame[window] = rank - rank.groupby(sector).transform(past_median)
    frame = frame.dropna(subset=["lab"]).copy()
    frame["actual"] = (frame.lab >= 0).astype(int)
    frame["previous"] = frame.groupby("industry").actual.shift()
    frame = frame.dropna(subset=["sig"])
    data = {}
    for day, rows in frame.groupby("day"):
        if str(day) in display_days:
            data[str(day)] = [[r.industry, round(r.sig, 4), int(r.sig >= 0),
                               None if pd.isna(r.previous) else int(r.previous), int(r.actual)]
                              for r in rows.sort_values("sig").itertuples()]
    return data
