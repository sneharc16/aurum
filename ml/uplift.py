"""M3: X-learner causal uplift and randomized-wave evaluation."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ml.common import (
    build_preprocessor,
    make_regressor,
    save_artifact_bundle,
)
from ml.features import UPLIFT_CONTRACT


def _integrate(y: np.ndarray | pd.Series, x: np.ndarray | pd.Series) -> float:
    if hasattr(np, "trapezoid"):
        return float(np.trapezoid(y, x))
    return float(np.trapz(y, x))


def qini_curve(
    y: np.ndarray,
    treatment: np.ndarray,
    uplift_score: np.ndarray,
) -> pd.DataFrame:
    """Cumulative incremental responders ordered by predicted uplift."""

    y = np.asarray(y, dtype=float)
    treatment = np.asarray(treatment, dtype=int)
    score = np.asarray(uplift_score, dtype=float)
    order = np.argsort(-score, kind="stable")
    y_sorted = y[order]
    t_sorted = treatment[order]
    treated_n = np.cumsum(t_sorted)
    control_n = np.cumsum(1 - t_sorted)
    treated_y = np.cumsum(y_sorted * t_sorted)
    control_y = np.cumsum(y_sorted * (1 - t_sorted))
    scale = np.divide(
        treated_n,
        control_n,
        out=np.zeros_like(treated_n, dtype=float),
        where=control_n > 0,
    )
    qini = treated_y - control_y * scale
    population = np.arange(1, len(y) + 1)
    final_gain = float(qini[-1]) if len(qini) else 0.0
    random_gain = final_gain * population / max(len(y), 1)
    return pd.DataFrame(
        {
            "population": population,
            "population_fraction": population / max(len(y), 1),
            "incremental_responders": qini,
            "random_targeting": random_gain,
        }
    )


def qini_coefficient(
    y: np.ndarray,
    treatment: np.ndarray,
    uplift_score: np.ndarray,
) -> float:
    """Qini gain normalized by an inverse-propensity oracle ranking.

    The numerator is the area between the model and random-targeting curves.
    The denominator is the same area after ranking by the randomized trial's
    inverse-propensity transformed outcome. This yields a scale-free value that
    is comparable across campaign sizes while preserving the observed-outcome
    definition of Qini.
    """

    curve = qini_curve(y, treatment, uplift_score)
    if curve.empty:
        return 0.0
    model_area = _integrate(
        curve["incremental_responders"] - curve["random_targeting"],
        curve["population_fraction"],
    )
    y_array = np.asarray(y, dtype=float)
    treatment_array = np.asarray(treatment, dtype=int)
    propensity = float(treatment_array.mean())
    if propensity <= 0.0 or propensity >= 1.0:
        return 0.0
    transformed_outcome = y_array * (
        treatment_array / propensity
        - (1 - treatment_array) / (1.0 - propensity)
    )
    oracle = qini_curve(y_array, treatment_array, transformed_outcome)
    oracle_area = _integrate(
        oracle["incremental_responders"] - oracle["random_targeting"],
        oracle["population_fraction"],
    )
    if oracle_area <= 0.0:
        return 0.0
    return float(model_area / oracle_area)


def qini_against_known_oracle(
    y: np.ndarray,
    treatment: np.ndarray,
    uplift_score: np.ndarray,
    true_uplift: np.ndarray,
) -> float:
    """Normalize model Qini gain by known simulator treatment effects.

    This metric is valid only in synthetic evaluation where both potential
    outcome probabilities are known. It is deliberately separate from the
    observable-trial Qini coefficient to prevent ground truth from entering a
    production model or campaign report.
    """

    model = qini_curve(y, treatment, uplift_score)
    oracle = qini_curve(y, treatment, true_uplift)
    if model.empty or oracle.empty:
        return 0.0
    model_area = _integrate(
        model["incremental_responders"] - model["random_targeting"],
        model["population_fraction"],
    )
    oracle_area = _integrate(
        oracle["incremental_responders"] - oracle["random_targeting"],
        oracle["population_fraction"],
    )
    return float(model_area / oracle_area) if oracle_area > 0.0 else 0.0


def auuc(
    y: np.ndarray,
    treatment: np.ndarray,
    uplift_score: np.ndarray,
) -> float:
    curve = qini_curve(y, treatment, uplift_score)
    if curve.empty:
        return 0.0
    return float(
        _integrate(
            curve["incremental_responders"],
            curve["population_fraction"],
        )
        / len(curve)
    )


def uplift_at_k(
    y: np.ndarray,
    treatment: np.ndarray,
    uplift_score: np.ndarray,
    k: float,
) -> float:
    if not 0.0 < k <= 1.0:
        raise ValueError("k must be in (0, 1]")
    order = np.argsort(-np.asarray(uplift_score), kind="stable")
    count = max(1, int(np.ceil(len(order) * k)))
    selected = order[:count]
    y_selected = np.asarray(y, dtype=float)[selected]
    t_selected = np.asarray(treatment, dtype=int)[selected]
    treated = y_selected[t_selected == 1]
    control = y_selected[t_selected == 0]
    if len(treated) == 0 or len(control) == 0:
        return float("nan")
    return float(treated.mean() - control.mean())


class XLearner:
    """X-learner with XGBoost base learners and a tested sklearn fallback."""

    def __init__(self, *, backend: str = "auto", random_state: int = 42) -> None:
        self.backend_requested = backend
        self.random_state = random_state
        self.preprocessor = build_preprocessor(
            list(UPLIFT_CONTRACT.numeric),
            list(UPLIFT_CONTRACT.categorical),
        )
        self.mu1, backend_name = make_regressor(backend, random_state=random_state)
        self.mu0, _ = make_regressor(backend, random_state=random_state + 1)
        self.tau1, _ = make_regressor(backend, random_state=random_state + 2)
        self.tau0, _ = make_regressor(backend, random_state=random_state + 3)
        self.transformed_model, _ = make_regressor(
            backend, random_state=random_state + 4
        )
        self.backend = backend_name
        self.propensity_: float | None = None
        self.metrics_: dict[str, float | str] | None = None
        self.fitted_ = False

    def fit(self, frame: pd.DataFrame) -> XLearner:
        features = UPLIFT_CONTRACT.all_features
        x = self.preprocessor.fit_transform(frame[features])
        treatment = frame["treated"].to_numpy(dtype=int)
        outcome = frame[UPLIFT_CONTRACT.label].to_numpy(dtype=float)
        if set(np.unique(treatment)) != {0, 1}:
            raise ValueError("X-learner requires treated and control observations")
        treated = treatment == 1
        control = ~treated
        self.mu1.fit(x[treated], outcome[treated])
        self.mu0.fit(x[control], outcome[control])
        d1 = outcome[treated] - np.clip(self.mu0.predict(x[treated]), 0.0, 1.0)
        d0 = np.clip(self.mu1.predict(x[control]), 0.0, 1.0) - outcome[control]
        self.tau1.fit(x[treated], d1)
        self.tau0.fit(x[control], d0)
        self.propensity_ = float(treatment.mean())
        transformed_outcome = (
            outcome
            * (treatment - self.propensity_)
            / max(self.propensity_ * (1.0 - self.propensity_), 1e-6)
        )
        self.transformed_model.fit(x, transformed_outcome)
        self.fitted_ = True
        return self

    def predict(self, frame: pd.DataFrame) -> np.ndarray:
        if not self.fitted_ or self.propensity_ is None:
            raise RuntimeError("Fit XLearner before prediction")
        x = self.preprocessor.transform(frame[UPLIFT_CONTRACT.all_features])
        # X-learner combination from the specification:
        # tau = g * tau0 + (1-g) * tau1.
        prediction = (
            self.propensity_ * self.tau0.predict(x)
            + (1.0 - self.propensity_) * self.tau1.predict(x)
        )
        return np.clip(np.asarray(prediction, dtype=float), -1.0, 1.0)

    def predict_t_learner(self, frame: pd.DataFrame) -> np.ndarray:
        if not self.fitted_:
            raise RuntimeError("Fit XLearner before prediction")
        x = self.preprocessor.transform(frame[UPLIFT_CONTRACT.all_features])
        return np.clip(
            np.asarray(self.mu1.predict(x) - self.mu0.predict(x), dtype=float),
            -1.0,
            1.0,
        )

    def predict_class_transformation(self, frame: pd.DataFrame) -> np.ndarray:
        if not self.fitted_:
            raise RuntimeError("Fit XLearner before prediction")
        x = self.preprocessor.transform(frame[UPLIFT_CONTRACT.all_features])
        return np.clip(
            np.asarray(self.transformed_model.predict(x), dtype=float),
            -1.0,
            1.0,
        )

    def evaluate(self, frame: pd.DataFrame) -> dict[str, float | str]:
        score = self.predict(frame)
        t_learner_score = self.predict_t_learner(frame)
        transformed_score = self.predict_class_transformation(frame)
        y = frame[UPLIFT_CONTRACT.label].to_numpy(dtype=float)
        treatment = frame["treated"].to_numpy(dtype=int)
        self.metrics_ = {
            "backend": self.backend,
            "qini_coefficient": qini_coefficient(y, treatment, score),
            "auuc": auuc(y, treatment, score),
            "t_learner_qini": qini_coefficient(y, treatment, t_learner_score),
            "class_transformation_qini": qini_coefficient(
                y, treatment, transformed_score
            ),
            "uplift_at_10pct": uplift_at_k(y, treatment, score, 0.10),
            "uplift_at_20pct": uplift_at_k(y, treatment, score, 0.20),
            "uplift_at_30pct": uplift_at_k(y, treatment, score, 0.30),
        }
        return self.metrics_

    def save(self, directory: Path) -> None:
        if not self.fitted_:
            raise RuntimeError("Fit model before saving")
        save_artifact_bundle(
            directory,
            components={
                "preprocessor": self.preprocessor,
                "mu1": self.mu1,
                "mu0": self.mu0,
                "tau1": self.tau1,
                "tau0": self.tau0,
                "class_transformation": self.transformed_model,
            },
            metrics={
                "backend": self.backend,
                "propensity": self.propensity_,
                **(self.metrics_ or {}),
            },
            purpose=(
                "Estimate incremental redemption caused by proactive outreach, "
                "not baseline redemption propensity. Negative estimates are "
                "hard-suppressed by the decision engine."
            ),
        )
