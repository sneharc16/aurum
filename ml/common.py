"""Shared preprocessing, model factories, metrics, and artifact utilities."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


def xgboost_available() -> bool:
    try:
        import xgboost  # noqa: F401
    except ImportError:
        return False
    return True


def build_preprocessor(
    numeric_features: list[str],
    categorical_features: list[str],
) -> ColumnTransformer:
    """Create a deterministic dense matrix usable by XGBoost or sklearn."""

    return ColumnTransformer(
        [
            (
                "numeric",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="median")),
                        ("scale", StandardScaler()),
                    ]
                ),
                numeric_features,
            ),
            (
                "categorical",
                Pipeline(
                    [
                        ("impute", SimpleImputer(strategy="most_frequent")),
                        (
                            "one_hot",
                            OneHotEncoder(
                                handle_unknown="ignore",
                                sparse_output=False,
                            ),
                        ),
                    ]
                ),
                categorical_features,
            ),
        ],
        remainder="drop",
        sparse_threshold=0.0,
        verbose_feature_names_out=False,
    )


def make_classifier(
    backend: str = "auto",
    *,
    random_state: int = 42,
) -> tuple[object, str]:
    """Return the required XGBoost model or a tested offline fallback."""

    if backend not in {"auto", "xgboost", "sklearn"}:
        raise ValueError("backend must be auto, xgboost, or sklearn")
    if backend in {"auto", "xgboost"} and xgboost_available():
        from xgboost import XGBClassifier

        return (
            XGBClassifier(
                n_estimators=600,
                max_depth=6,
                learning_rate=0.05,
                subsample=0.8,
                colsample_bytree=0.8,
                min_child_weight=20,
                reg_lambda=2.0,
                tree_method="hist",
                eval_metric="aucpr",
                early_stopping_rounds=50,
                random_state=random_state,
                n_jobs=-1,
            ),
            "xgboost",
        )
    if backend == "xgboost":
        raise RuntimeError("XGBoost backend requested but xgboost is not installed")
    return (
        HistGradientBoostingClassifier(
            learning_rate=0.06,
            max_iter=250,
            max_leaf_nodes=31,
            min_samples_leaf=20,
            l2_regularization=2.0,
            random_state=random_state,
        ),
        "sklearn_hist_gradient_boosting",
    )


def make_regressor(
    backend: str = "auto",
    *,
    random_state: int = 42,
) -> tuple[object, str]:
    if backend not in {"auto", "xgboost", "sklearn"}:
        raise ValueError("backend must be auto, xgboost, or sklearn")
    if backend in {"auto", "xgboost"} and xgboost_available():
        from xgboost import XGBRegressor

        return (
            XGBRegressor(
                n_estimators=450,
                max_depth=5,
                learning_rate=0.04,
                subsample=0.8,
                colsample_bytree=0.8,
                min_child_weight=15,
                reg_lambda=2.0,
                objective="reg:squarederror",
                tree_method="hist",
                random_state=random_state,
                n_jobs=-1,
            ),
            "xgboost",
        )
    if backend == "xgboost":
        raise RuntimeError("XGBoost backend requested but xgboost is not installed")
    return (
        HistGradientBoostingRegressor(
            learning_rate=0.06,
            max_iter=220,
            max_leaf_nodes=31,
            min_samples_leaf=20,
            l2_regularization=2.0,
            random_state=random_state,
        ),
        "sklearn_hist_gradient_boosting",
    )


def reliability_table(
    y_true: np.ndarray,
    probability: np.ndarray,
    *,
    bins: int = 10,
) -> list[dict[str, float | int]]:
    frame = pd.DataFrame(
        {
            "actual": np.asarray(y_true, dtype=float),
            "probability": np.asarray(probability, dtype=float),
        }
    )
    frame["bin"] = pd.cut(
        frame["probability"],
        bins=np.linspace(0.0, 1.0, bins + 1),
        include_lowest=True,
        labels=False,
    )
    grouped = (
        frame.groupby("bin", observed=True)
        .agg(
            predicted_mean=("probability", "mean"),
            actual_rate=("actual", "mean"),
            observations=("actual", "size"),
        )
        .reset_index()
    )
    return grouped.to_dict(orient="records")


def save_artifact_bundle(
    directory: Path,
    *,
    components: dict[str, object],
    metrics: dict[str, Any],
    purpose: str,
) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    component_manifest: dict[str, dict[str, str]] = {}
    primary_native_model = False
    for name, component in components.items():
        files: dict[str, str] = {}
        if hasattr(component, "save_model"):
            native_name = "model.json" if name == "model" else f"{name}.json"
            component.save_model(directory / native_name)
            files["native_json"] = native_name
            primary_native_model = primary_native_model or name == "model"
        joblib_name = f"{name}.joblib"
        joblib.dump(component, directory / joblib_name)
        files["joblib"] = joblib_name
        component_manifest[name] = files
    payload = {
        "purpose": purpose,
        **metrics,
    }
    (directory / "metrics.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True, default=float) + "\n",
        encoding="utf-8",
    )
    manifest = {
        "artifact_schema_version": "1.0",
        "purpose": purpose,
        "components": component_manifest,
        "metrics_file": "metrics.json",
    }
    manifest_name = "manifest.json" if primary_native_model else "model.json"
    (directory / manifest_name).write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
