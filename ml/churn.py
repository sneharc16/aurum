"""M2: censored churn hazard with XGBoost AFT and a sanity classifier."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance
from sklearn.metrics import average_precision_score, roc_auc_score

from ml.common import (
    build_preprocessor,
    make_classifier,
    save_artifact_bundle,
    xgboost_available,
)

CHURN_NUMERIC = [
    "rvr_12m",
    "unrealized_value_12m_usd",
    "structural_forfeiture_12m_usd",
    "behavioral_forfeiture_12m_usd",
    "days_to_anniversary",
    "service_complaints_12m",
    "tenure_days",
]
CHURN_CATEGORICAL = ["product_id", "spend_tier", "tenure_band"]


def harrell_c_index(
    time: np.ndarray,
    event_observed: np.ndarray,
    risk_score: np.ndarray,
) -> float:
    """Fraction of correctly ordered comparable survival pairs."""

    time = np.asarray(time, dtype=float)
    observed = np.asarray(event_observed, dtype=bool)
    risk = np.asarray(risk_score, dtype=float)
    concordant = 0.0
    comparable = 0
    for i in range(len(time)):
        if not observed[i]:
            continue
        later = time > time[i]
        if not np.any(later):
            continue
        comparable += int(later.sum())
        concordant += float((risk[i] > risk[later]).sum())
        concordant += 0.5 * float((risk[i] == risk[later]).sum())
    return concordant / comparable if comparable else float("nan")


def build_churn_frame(
    member_summary: pd.DataFrame,
    members: pd.DataFrame,
    membership_events: pd.DataFrame,
) -> pd.DataFrame:
    latest = (
        member_summary.sort_values("summary_month", kind="stable")
        .drop_duplicates("member_id", keep="last")
        .copy()
    )
    member_fields = members[
        [
            "member_id",
            "member_since",
            "spend_tier",
            "tenure_band",
            "service_complaints_12m",
        ]
    ]
    events = membership_events[
        ["member_id", "event_ts", "event_type", "observed_days"]
    ].copy()
    frame = latest.merge(
        member_fields, on="member_id", how="left", validate="one_to_one"
    ).merge(events, on="member_id", how="left", validate="one_to_one")
    snapshot = pd.to_datetime(frame["summary_month"])
    frame["tenure_days"] = (
        snapshot - pd.to_datetime(frame["member_since"])
    ).dt.days.clip(lower=0)
    frame["event_observed"] = (frame["event_type"] == "CHURN").astype(int)
    frame["time_days"] = frame["observed_days"].clip(lower=1).astype(float)
    frame["outcome_ts"] = pd.to_datetime(frame["event_ts"])
    return frame


def temporal_churn_split(
    frame: pd.DataFrame,
    *,
    train_fraction: float = 0.75,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split ordered renewal cohorts without allowing future outcomes to train."""

    if not 0.5 <= train_fraction < 1.0:
        raise ValueError("train_fraction must be in [0.5, 1.0)")
    outcome_time = pd.to_datetime(frame["outcome_ts"])
    cutoff = outcome_time.quantile(train_fraction)
    train = frame.loc[outcome_time <= cutoff].copy()
    test = frame.loc[outcome_time > cutoff].copy()
    if train.empty or test.empty:
        raise ValueError("Temporal churn split produced an empty fold")
    if train["event_observed"].nunique() < 2 or test["event_observed"].nunique() < 2:
        raise ValueError("Both temporal churn folds must contain events and censoring")
    return train, test


class ChurnHazardModel:
    """AFT survival model with a calibrated 12-month classification twin."""

    def __init__(self, *, backend: str = "auto", random_state: int = 42) -> None:
        if backend not in {"auto", "xgboost", "sklearn"}:
            raise ValueError("backend must be auto, xgboost, or sklearn")
        self.preprocessor = build_preprocessor(CHURN_NUMERIC, CHURN_CATEGORICAL)
        self.classifier, classifier_backend = make_classifier(
            "sklearn" if backend == "sklearn" else backend,
            random_state=random_state,
        )
        self.classifier_backend = classifier_backend
        self.backend = (
            "xgboost_aft"
            if backend in {"auto", "xgboost"} and xgboost_available()
            else f"{classifier_backend}_survival_fallback"
        )
        self.aft_model: object | None = None
        self.metrics_: dict[str, float | str] | None = None
        self.fitted_ = False

    def fit(
        self,
        frame: pd.DataFrame,
        validation: pd.DataFrame | None = None,
    ) -> dict[str, float | str]:
        evaluation = frame if validation is None else validation
        x = self.preprocessor.fit_transform(
            frame[[*CHURN_NUMERIC, *CHURN_CATEGORICAL]]
        )
        x_evaluation = self.preprocessor.transform(
            evaluation[[*CHURN_NUMERIC, *CHURN_CATEGORICAL]]
        )
        event = frame["event_observed"].to_numpy(dtype=int)
        time = frame["time_days"].to_numpy(dtype=float)
        event_evaluation = evaluation["event_observed"].to_numpy(dtype=int)
        time_evaluation = evaluation["time_days"].to_numpy(dtype=float)
        if np.unique(event).size < 2:
            raise ValueError("Churn training frame must contain events and censoring")
        if self.classifier_backend == "xgboost":
            self.classifier.fit(
                x,
                event,
                eval_set=[(x_evaluation, event_evaluation)],
                verbose=False,
            )
        else:
            self.classifier.fit(x, event)
        probability = self.classifier.predict_proba(x_evaluation)[:, 1]

        if self.backend == "xgboost_aft":
            import xgboost as xgb

            matrix = xgb.DMatrix(x)
            matrix.set_float_info("label_lower_bound", time)
            upper = np.where(event == 1, time, np.inf)
            matrix.set_float_info("label_upper_bound", upper)
            params = {
                "objective": "survival:aft",
                "eval_metric": "aft-nloglik",
                "aft_loss_distribution": "logistic",
                "aft_loss_distribution_scale": 1.0,
                "max_depth": 5,
                "eta": 0.05,
                "subsample": 0.8,
                "tree_method": "hist",
                "seed": 42,
            }
            self.aft_model = xgb.train(params, matrix, num_boost_round=500)
            evaluation_matrix = xgb.DMatrix(x_evaluation)
            predicted_time = np.asarray(
                self.aft_model.predict(evaluation_matrix), dtype=float
            )
            risk = -predicted_time
        else:
            risk = probability

        self.metrics_ = {
            "backend": self.backend,
            "evaluation_rows": len(evaluation),
            "harrell_c_index": float(
                harrell_c_index(time_evaluation, event_evaluation, risk)
            ),
            "sanity_roc_auc": float(roc_auc_score(event_evaluation, probability)),
            "sanity_pr_auc": float(
                average_precision_score(event_evaluation, probability)
            ),
        }
        self.fitted_ = True
        return self.metrics_

    def predict_churn_probability(self, frame: pd.DataFrame) -> np.ndarray:
        if not self.fitted_:
            raise RuntimeError("Fit ChurnHazardModel before prediction")
        x = self.preprocessor.transform(
            frame[[*CHURN_NUMERIC, *CHURN_CATEGORICAL]]
        )
        return np.asarray(self.classifier.predict_proba(x)[:, 1], dtype=float)

    def global_feature_importance(
        self,
        frame: pd.DataFrame,
        *,
        max_rows: int = 1_000,
    ) -> pd.DataFrame:
        """Return mean absolute SHAP values, with a declared offline fallback."""

        if not self.fitted_:
            raise RuntimeError("Fit ChurnHazardModel before explanation")
        sample = frame.head(max_rows)
        x = self.preprocessor.transform(
            sample[[*CHURN_NUMERIC, *CHURN_CATEGORICAL]]
        )
        names = np.asarray(self.preprocessor.get_feature_names_out(), dtype=object)
        method = "permutation_fallback"
        importance: np.ndarray
        try:
            import shap

            explainer = shap.TreeExplainer(self.classifier)
            values = explainer.shap_values(x)
            if isinstance(values, list):
                values = values[-1]
            importance = np.mean(np.abs(np.asarray(values, dtype=float)), axis=0)
            method = "mean_absolute_shap"
        except (ImportError, RuntimeError, TypeError, ValueError):
            result = permutation_importance(
                self.classifier,
                x,
                sample["event_observed"].to_numpy(dtype=int),
                scoring="roc_auc",
                n_repeats=5,
                random_state=42,
                n_jobs=-1,
            )
            importance = np.maximum(result.importances_mean, 0.0)
        return (
            pd.DataFrame(
                {
                    "feature": names,
                    "importance": importance,
                    "method": method,
                }
            )
            .sort_values("importance", ascending=False, kind="stable")
            .reset_index(drop=True)
        )

    def save(self, directory: Path) -> None:
        if not self.fitted_ or self.metrics_ is None:
            raise RuntimeError("Fit model before saving")
        components = {
            "preprocessor": self.preprocessor,
            "model": self.classifier,
        }
        if self.aft_model is not None:
            components["aft_model"] = self.aft_model
        save_artifact_bundle(
            directory,
            components=components,
            metrics=self.metrics_,
            purpose=(
                "Estimate time-to-churn and 12-month churn risk from realized "
                "member value. Never used to restrict benefit transparency."
            ),
        )
