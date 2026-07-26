"""Train and evaluate AURUM's actuarial, predictive, survival, and uplift stack."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Sequence

import pandas as pd
import numpy as np

from actuarial.lounge import LoungeValuationModel
from actuarial.protection import estimate_member_protection_value
from ml.churn import ChurnHazardModel, build_churn_frame, temporal_churn_split
from ml.features import build_redemption_features, build_uplift_features
from ml.redemption import RedemptionPropensityModel, temporal_split
from ml.uplift import XLearner, qini_against_known_oracle, qini_curve
from simulator.catalog import benefit_catalog, card_products
from warehouse.offline_ledger import materialize_offline_ledger


def read_table(root: Path, namespace: str, table: str) -> pd.DataFrame:
    parts = sorted((root / namespace / table).glob("*.parquet"))
    if not parts:
        raise FileNotFoundError(f"No Parquet parts for {namespace}/{table} under {root}")
    return pd.concat((pd.read_parquet(path) for path in parts), ignore_index=True)


def train_all(
    data_root: Path,
    output_root: Path,
    *,
    backend: str = "auto",
    as_of_date: str | pd.Timestamp = "2026-06-30",
    run_id: str | None = None,
) -> dict[str, object]:
    """Train every model and regenerate reproducible metrics."""

    as_of = pd.Timestamp(as_of_date)
    version = run_id or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    raw_names = (
        "dim_member",
        "fact_transactions",
        "fact_redemptions",
        "fact_lounge_visits",
        "fact_protection_claims",
        "fact_app_events",
        "fact_nudges",
        "fact_membership_events",
    )
    raw = {name: read_table(data_root, "raw", name) for name in raw_names}
    entitlements = read_table(data_root, "ground_truth", "entitlement_periods")
    catalog = benefit_catalog()
    products = card_products()
    ledger = materialize_offline_ledger(
        entitlements,
        raw["fact_redemptions"],
        catalog,
        raw["dim_member"],
        products,
        as_of_date=as_of,
    )

    protection = estimate_member_protection_value(
        raw["fact_transactions"],
        raw["fact_protection_claims"],
        raw["dim_member"],
        as_of_date=as_of,
    )
    protection_output = output_root / "actuarial"
    protection_output.mkdir(parents=True, exist_ok=True)
    protection.to_parquet(
        protection_output / "member_protection_value.parquet",
        index=False,
    )

    lounge_frame = LoungeValuationModel.build_member_months(
        raw["fact_transactions"],
        raw["fact_lounge_visits"],
        raw["dim_member"],
        start_date=as_of - pd.DateOffset(years=1),
        end_date=as_of,
    )
    lounge_model = LoungeValuationModel()
    lounge_report = lounge_model.fit(lounge_frame)
    lounge_value = lounge_model.predict_value(lounge_frame)
    lounge_value.to_parquet(
        protection_output / "member_lounge_value.parquet",
        index=False,
    )

    redemption_features = build_redemption_features(
        ledger.member_value_ledger,
        raw["fact_redemptions"],
        catalog,
        raw["dim_member"],
        products,
        raw["fact_transactions"],
        raw["fact_app_events"],
        raw["fact_nudges"],
    )
    m1_frames = temporal_split(
        redemption_features,
        train_end="2026-01-31",
        validation_end="2026-04-30",
    )
    m1_directory = output_root / "m1_redemption" / version
    m1 = RedemptionPropensityModel(backend=backend)
    m1_validation = m1.fit(m1_frames.train, m1_frames.validation)
    m1_test = m1.score(m1_frames.test)
    m1.metrics_ = {
        "validation": m1_validation,
        "temporal_test": m1_test,
    }
    m1.save(m1_directory)
    m1.expected_forfeiture(m1_frames.test).to_parquet(
        m1_directory / "test_scores.parquet",
        index=False,
    )

    churn_frame = build_churn_frame(
        ledger.member_period_summary,
        raw["dim_member"],
        raw["fact_membership_events"],
    )
    churn_train, churn_test = temporal_churn_split(churn_frame)
    m2_directory = output_root / "m2_churn" / version
    m2 = ChurnHazardModel(backend=backend)
    m2_metrics = m2.fit(churn_train, churn_test)
    m2_importance = m2.global_feature_importance(churn_test)
    m2_metrics["top_explanatory_feature"] = str(
        m2_importance.iloc[0]["feature"]
    )
    m2_metrics["explanation_method"] = str(m2_importance.iloc[0]["method"])
    m2.save(m2_directory)
    m2_importance.to_csv(m2_directory / "shap_summary.csv", index=False)

    uplift_frame = build_uplift_features(
        raw["fact_nudges"],
        raw["dim_member"],
        ledger.member_period_summary,
        transactions=raw["fact_transactions"],
        app_events=raw["fact_app_events"],
        redemptions=raw["fact_redemptions"],
        benefit_catalog=catalog,
    )
    cutoff = uplift_frame["eligible_ts"].quantile(0.75)
    uplift_train = uplift_frame.loc[uplift_frame["eligible_ts"] <= cutoff].copy()
    uplift_test = uplift_frame.loc[uplift_frame["eligible_ts"] > cutoff].copy()
    m3_directory = output_root / "m3_uplift" / version
    m3 = XLearner(backend=backend).fit(uplift_train)
    m3_metrics = m3.evaluate(uplift_test)
    try:
        nudge_truth = read_table(data_root, "ground_truth", "nudge_effects")
    except FileNotFoundError:
        nudge_truth = pd.DataFrame()
    if not nudge_truth.empty:
        oracle = uplift_test[["nudge_id"]].copy()
        oracle["predicted_uplift"] = m3.predict(uplift_test)
        oracle = oracle.merge(
            nudge_truth[
                ["nudge_id", "response_segment", "true_individual_uplift"]
            ],
            on="nudge_id",
            how="inner",
            validate="one_to_one",
        )
        oracle = oracle.merge(
            uplift_test[
                ["nudge_id", "treated", "redeemed_within_14d"]
            ],
            on="nudge_id",
            how="inner",
            validate="one_to_one",
        )
        m3_metrics["correlation_with_simulator_true_uplift"] = float(
            np.corrcoef(
                oracle["predicted_uplift"],
                oracle["true_individual_uplift"],
            )[0, 1]
        )
        m3_metrics["simulator_oracle_normalized_qini"] = (
            qini_against_known_oracle(
                oracle["redeemed_within_14d"].to_numpy(dtype=float),
                oracle["treated"].to_numpy(dtype=int),
                oracle["predicted_uplift"].to_numpy(dtype=float),
                oracle["true_individual_uplift"].to_numpy(dtype=float),
            )
        )
        top_30_cutoff = oracle["predicted_uplift"].quantile(0.70)
        positive_target = oracle["predicted_uplift"] >= top_30_cutoff
        persuadable = oracle["response_segment"] == "PERSUADABLE"
        sleeping_dog = oracle["response_segment"] == "SLEEPING_DOG"
        m3_metrics["persuadable_recall_at_30pct"] = float(
            positive_target[persuadable].mean()
        )
        m3_metrics["sleeping_dog_negative_score_rate"] = float(
            (oracle.loc[sleeping_dog, "predicted_uplift"] < 0.0).mean()
        )
    m3.save(m3_directory)
    uplift_score = m3.predict(uplift_test)
    qini_curve(
        uplift_test["redeemed_within_14d"].to_numpy(),
        uplift_test["treated"].to_numpy(),
        uplift_score,
    ).to_csv(m3_directory / "qini_curve.csv", index=False)

    metrics: dict[str, object] = {
        "backend_requested": backend,
        "artifact_version": version,
        "all_data_is_synthetic": True,
        "m1_validation": m1_validation,
        "m1_test": m1_test,
        "m2": m2_metrics,
        "m3": m3_metrics,
        "actuarial": {
            "protection_member_benefit_rows": len(protection),
            "expected_protection_value_usd": round(
                float(protection["expected_value_usd"].sum()), 2
            ),
            "lounge_mean_poisson_deviance": lounge_report.mean_poisson_deviance,
            "lounge_member_months": lounge_report.n_member_months,
        },
    }
    output_root.mkdir(parents=True, exist_ok=True)
    (output_root / "metrics.json").write_text(
        json.dumps(metrics, indent=2, sort_keys=True, default=float) + "\n",
        encoding="utf-8",
    )
    for model_name in ("m1_redemption", "m2_churn", "m3_uplift"):
        model_root = output_root / model_name
        model_root.mkdir(parents=True, exist_ok=True)
        (model_root / "latest.json").write_text(
            json.dumps({"artifact_version": version}, indent=2) + "\n",
            encoding="utf-8",
        )
    return metrics


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("models/demo"))
    parser.add_argument(
        "--backend",
        choices=("auto", "xgboost", "sklearn"),
        default="auto",
    )
    parser.add_argument("--as-of-date", default="2026-06-30")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    metrics = train_all(
        args.data,
        args.output,
        backend=args.backend,
        as_of_date=args.as_of_date,
    )
    print(json.dumps(metrics, indent=2, sort_keys=True, default=float))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
