"""M1: calibrated probability that an open benefit period will be redeemed."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    roc_auc_score,
)

from ml.common import (
    build_preprocessor,
    make_classifier,
    reliability_table,
    save_artifact_bundle,
)
from ml.features import REDEMPTION_CONTRACT


@dataclass(slots=True)
class TemporalFrames:
    train: pd.DataFrame
    validation: pd.DataFrame
    test: pd.DataFrame


def temporal_split(
    frame: pd.DataFrame,
    *,
    train_end: str | pd.Timestamp,
    validation_end: str | pd.Timestamp,
    timestamp_column: str = "period_end",
) -> TemporalFrames:
    """Strictly ordered train/validation/test split."""

    time = pd.to_datetime(frame[timestamp_column])
    train_cut = pd.Timestamp(train_end)
    validation_cut = pd.Timestamp(validation_end)
    if validation_cut <= train_cut:
        raise ValueError("validation_end must be after train_end")
    return TemporalFrames(
        train=frame.loc[time <= train_cut].copy(),
        validation=frame.loc[(time > train_cut) & (time <= validation_cut)].copy(),
        test=frame.loc[time > validation_cut].copy(),
    )


class RedemptionPropensityModel:
    """Calibrated M1 used to convert probabilities into expected forfeiture.

    This model predicts behavior only. It never controls benefit visibility or
    contractual eligibility.
    """

    def __init__(self, *, backend: str = "auto", random_state: int = 42) -> None:
        self.preprocessor = build_preprocessor(
            list(REDEMPTION_CONTRACT.numeric),
            list(REDEMPTION_CONTRACT.categorical),
        )
        self.model, self.backend = make_classifier(
            backend,
            random_state=random_state,
        )
        self.calibrator = IsotonicRegression(
            y_min=0.0,
            y_max=1.0,
            out_of_bounds="clip",
        )
        self.metrics_: dict[str, object] | None = None
        self.fitted_ = False

    def fit(
        self,
        train: pd.DataFrame,
        validation: pd.DataFrame,
    ) -> dict[str, object]:
        features = REDEMPTION_CONTRACT.all_features
        y_train = train[REDEMPTION_CONTRACT.label].to_numpy(dtype=int)
        y_validation = validation[REDEMPTION_CONTRACT.label].to_numpy(dtype=int)
        if np.unique(y_train).size < 2 or np.unique(y_validation).size < 2:
            raise ValueError("Both train and validation must contain both outcome classes")
        x_train = self.preprocessor.fit_transform(train[features])
        x_validation = self.preprocessor.transform(validation[features])

        if self.backend == "xgboost":
            negative, positive = np.bincount(y_train, minlength=2)
            self.model.set_params(scale_pos_weight=negative / max(positive, 1))
            self.model.fit(
                x_train,
                y_train,
                eval_set=[(x_validation, y_validation)],
                verbose=False,
            )
        else:
            self.model.fit(x_train, y_train)
        raw_validation = self.model.predict_proba(x_validation)[:, 1]
        self.calibrator.fit(raw_validation, y_validation)
        calibrated = self.calibrator.predict(raw_validation)
        self.metrics_ = self._metrics(y_validation, calibrated)
        self.fitted_ = True
        return self.metrics_

    @staticmethod
    def _metrics(y_true: np.ndarray, probability: np.ndarray) -> dict[str, object]:
        return {
            "roc_auc": float(roc_auc_score(y_true, probability)),
            "pr_auc": float(average_precision_score(y_true, probability)),
            "brier_score": float(brier_score_loss(y_true, probability)),
            "reliability": reliability_table(y_true, probability),
        }

    def predict_proba(self, frame: pd.DataFrame) -> np.ndarray:
        if not self.fitted_:
            raise RuntimeError("Fit RedemptionPropensityModel before prediction")
        x = self.preprocessor.transform(frame[REDEMPTION_CONTRACT.all_features])
        raw = self.model.predict_proba(x)[:, 1]
        return np.asarray(self.calibrator.predict(raw), dtype=float)

    def score(self, frame: pd.DataFrame) -> dict[str, object]:
        y = frame[REDEMPTION_CONTRACT.label].to_numpy(dtype=int)
        return self._metrics(y, self.predict_proba(frame))

    def expected_forfeiture(self, frame: pd.DataFrame) -> pd.DataFrame:
        probability = self.predict_proba(frame)
        result = frame[
            ["member_id", "product_id", "benefit_id", "period_start", "period_end"]
        ].copy()
        result["p_redeem"] = probability
        result["remaining_cap_usd"] = frame["remaining_cap_usd"].to_numpy(dtype=float)
        result["expected_forfeiture_usd"] = (
            (1.0 - probability) * result["remaining_cap_usd"]
        ).round(2)
        return result

    def save(self, directory: Path) -> None:
        if not self.fitted_ or self.metrics_ is None:
            raise RuntimeError("Fit model before saving")
        save_artifact_bundle(
            directory,
            components={
                "preprocessor": self.preprocessor,
                "model": self.model,
                "calibrator": self.calibrator,
            },
            metrics={"backend": self.backend, **self.metrics_},
            purpose=(
                "Estimate calibrated redemption probability for an open "
                "member-benefit period. Used only for outreach prioritization."
            ),
        )
