"""Member-specific counterfactual valuation of lounge usage."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.linear_model import PoissonRegressor
from sklearn.metrics import mean_poisson_deviance
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler


@dataclass(slots=True)
class LoungeFitReport:
    mean_poisson_deviance: float
    calibration: pd.DataFrame
    n_member_months: int


class LoungeValuationModel:
    """Poisson GLM for counterfactual lounge visits from observed travel."""

    feature_names = (
        "log_airline_txns",
        "log_airline_spend",
        "tenure_years",
    )

    def __init__(self, *, alpha: float = 0.05) -> None:
        self.pipeline = Pipeline(
            [
                ("scale", StandardScaler()),
                (
                    "poisson",
                    PoissonRegressor(
                        alpha=alpha,
                        max_iter=1_000,
                    ),
                ),
            ]
        )
        self.report_: LoungeFitReport | None = None

    @staticmethod
    def build_member_months(
        transactions: pd.DataFrame,
        lounge_visits: pd.DataFrame,
        members: pd.DataFrame,
        *,
        start_date: str | pd.Timestamp,
        end_date: str | pd.Timestamp,
    ) -> pd.DataFrame:
        start = pd.Timestamp(start_date).to_period("M").start_time
        end = pd.Timestamp(end_date).to_period("M").start_time
        entitled = members.loc[members["product_id"].isin(["PLAT", "GREEN"])].copy()
        grid = entitled[["member_id", "member_since"]].merge(
            pd.DataFrame({"month": pd.date_range(start, end, freq="MS")}),
            how="cross",
        )
        grid = grid.loc[pd.to_datetime(grid["member_since"]) <= grid["month"]]

        airline = transactions.loc[
            (transactions["transaction_type"] == "PURCHASE")
            & (transactions["mcc_group"] == "airline")
        ].copy()
        airline["month"] = airline["event_ts"].dt.to_period("M").dt.start_time
        travel = (
            airline.groupby(["member_id", "month"], observed=True, as_index=False)
            .agg(
                airline_txns=("txn_id", "count"),
                airline_spend=("amount_usd", "sum"),
            )
        )
        if lounge_visits.empty:
            visits = pd.DataFrame(columns=["member_id", "month", "actual_visits"])
        else:
            lounge = lounge_visits.copy()
            lounge["month"] = lounge["visit_ts"].dt.to_period("M").dt.start_time
            visits = (
                lounge.groupby(["member_id", "month"], observed=True)
                .size()
                .rename("actual_visits")
                .reset_index()
            )
        frame = grid.merge(
            travel, on=["member_id", "month"], how="left"
        ).merge(visits, on=["member_id", "month"], how="left")
        frame[["airline_txns", "airline_spend", "actual_visits"]] = frame[
            ["airline_txns", "airline_spend", "actual_visits"]
        ].fillna(0.0)
        frame["tenure_years"] = (
            (frame["month"] - pd.to_datetime(frame["member_since"])).dt.days / 365.25
        ).clip(lower=0.0)
        frame["log_airline_txns"] = np.log1p(frame["airline_txns"])
        frame["log_airline_spend"] = np.log1p(frame["airline_spend"])
        return frame.reset_index(drop=True)

    def fit(self, frame: pd.DataFrame) -> LoungeFitReport:
        x = frame.loc[:, self.feature_names]
        y = frame["actual_visits"].to_numpy(dtype=float)
        self.pipeline.fit(x, y)
        prediction = np.clip(self.pipeline.predict(x), 1e-8, None)
        decile = pd.qcut(
            prediction,
            q=min(10, max(2, int(np.unique(prediction).size))),
            duplicates="drop",
        )
        calibration = (
            pd.DataFrame(
                {
                    "decile": decile,
                    "predicted": prediction,
                    "actual": y,
                }
            )
            .groupby("decile", observed=True, as_index=False)
            .agg(
                predicted_mean=("predicted", "mean"),
                actual_mean=("actual", "mean"),
                observations=("actual", "size"),
            )
        )
        self.report_ = LoungeFitReport(
            mean_poisson_deviance=float(mean_poisson_deviance(y, prediction)),
            calibration=calibration,
            n_member_months=len(frame),
        )
        return self.report_

    def predict_value(
        self,
        frame: pd.DataFrame,
        *,
        market_proxy_usd: float = 50.0,
    ) -> pd.DataFrame:
        if self.report_ is None:
            raise RuntimeError("Fit LoungeValuationModel before prediction")
        prediction = np.clip(
            self.pipeline.predict(frame.loc[:, self.feature_names]),
            0.0,
            None,
        )
        result = frame[["member_id", "month", "actual_visits"]].copy()
        result["expected_visits"] = prediction
        result["unrealized_visits"] = np.maximum(
            0.0,
            prediction - result["actual_visits"].to_numpy(dtype=float),
        )
        result["unrealized_lounge_value_usd"] = (
            result["unrealized_visits"] * market_proxy_usd
        ).round(2)
        return result
