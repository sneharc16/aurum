"""Synthetic member population, product holdings, and enrollment generation."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from simulator.catalog import ARCHETYPES, CATEGORIES, benefit_catalog
from simulator.config import SimulationConfig


@dataclass(slots=True)
class Population:
    """Public member tables and simulator-only latent attributes."""

    members: pd.DataFrame
    card_holdings: pd.DataFrame
    enrollments: pd.DataFrame
    latent: pd.DataFrame


def _sample_rows(
    probabilities: np.ndarray,
    labels: np.ndarray,
    rng: np.random.Generator,
) -> np.ndarray:
    cumulative = np.cumsum(probabilities, axis=1)
    cumulative[:, -1] = 1.0
    selected = (rng.random(len(probabilities))[:, None] > cumulative).sum(axis=1)
    return labels[selected]


def _member_since_dates(
    end_date: pd.Timestamp,
    tenure_months: np.ndarray,
    rng: np.random.Generator,
) -> pd.Series:
    end_period = end_date.to_period("M")
    dates = []
    for months in tenure_months:
        period = end_period - int(months)
        max_day = min(int(rng.integers(1, 29)), period.days_in_month)
        dates.append(pd.Timestamp(year=period.year, month=period.month, day=max_day))
    return pd.Series(dates, dtype="datetime64[ns]")


def generate_population(config: SimulationConfig, rng: np.random.Generator) -> Population:
    """Generate members with hidden archetypes and auditable public attributes."""

    n = config.n_members
    member_number = np.arange(1, n + 1, dtype=np.int64)
    member_id = np.array([f"M{number:08d}" for number in member_number], dtype=object)

    product_id = rng.choice(
        np.array(["PLAT", "GOLD", "GREEN"], dtype=object),
        size=n,
        p=np.array([0.30, 0.45, 0.25]),
    )
    archetype_names = np.array(tuple(ARCHETYPES), dtype=object)
    archetype = rng.choice(
        archetype_names,
        size=n,
        p=np.array([ARCHETYPES[name].probability for name in archetype_names]),
    )

    theta = np.empty(n, dtype=np.float64)
    category_weights = np.empty((n, len(CATEGORIES)), dtype=np.float64)
    monthly_txn_mean = np.empty(n, dtype=np.float64)
    negative_binomial_r = np.empty(n, dtype=np.float64)
    for name, spec in ARCHETYPES.items():
        mask = archetype == name
        count = int(mask.sum())
        theta[mask] = rng.beta(spec.theta_a, spec.theta_b, size=count)
        gamma = rng.gamma(
            shape=np.asarray(spec.category_alpha, dtype=np.float64),
            scale=1.0,
            size=(count, len(CATEGORIES)),
        )
        category_weights[mask] = gamma / gamma.sum(axis=1, keepdims=True)
        monthly_txn_mean[mask] = spec.monthly_txn_mean
        negative_binomial_r[mask] = spec.negative_binomial_r

    tenure_group = rng.choice(
        np.array(["NEW", "ESTABLISHED", "LOYAL"], dtype=object),
        size=n,
        p=np.array([0.40, 0.35, 0.25]),
    )
    tenure_months = np.empty(n, dtype=np.int64)
    tenure_months[tenure_group == "NEW"] = rng.integers(
        1, 13, size=int((tenure_group == "NEW").sum())
    )
    tenure_months[tenure_group == "ESTABLISHED"] = rng.integers(
        13, 37, size=int((tenure_group == "ESTABLISHED").sum())
    )
    tenure_months[tenure_group == "LOYAL"] = rng.integers(
        37, 121, size=int((tenure_group == "LOYAL").sum())
    )
    member_since = _member_since_dates(config.end_date, tenure_months, rng)

    # Causal response types must be heterogeneous *and identifiable* from
    # behavior available to models. Random hidden labels would make uplift
    # recovery mathematically impossible and produce a dishonest benchmark.
    privacy_sensitive = rng.random(n) < 0.15
    response_segment = np.full(n, "PERSUADABLE", dtype=object)
    response_segment[(theta < 0.45) | (archetype == "DORMANT")] = "LOST_CAUSE"
    response_segment[theta > 0.74] = "SURE_THING"
    response_segment[privacy_sensitive] = "SLEEPING_DOG"
    # Retain realistic overlap/noise: not every behavioral signal maps
    # perfectly to a causal type.
    noisy = rng.random(n) < 0.08
    response_segment[noisy] = rng.choice(
        np.array(["PERSUADABLE", "SURE_THING", "LOST_CAUSE"], dtype=object),
        size=int(noisy.sum()),
        p=np.array([0.30, 0.20, 0.50]),
    )
    push_opt_in = rng.random(n) < np.clip(
        0.62 + 0.36 * theta - 0.45 * privacy_sensitive,
        0.05,
        0.98,
    )

    age_band = rng.choice(
        np.array(["18-34", "35-44", "45-54", "55+"], dtype=object),
        size=n,
        p=np.array([0.25, 0.31, 0.25, 0.19]),
    )
    spend_score = monthly_txn_mean * np.exp(rng.normal(0.0, 0.18, size=n))
    spend_tier = np.select(
        [spend_score >= 35.0, spend_score >= 15.0],
        ["HIGH", "MEDIUM"],
        default="LOW",
    )
    complaint_lambda = np.clip(0.08 + 0.38 * (1.0 - theta), 0.02, 0.65)
    service_complaints = rng.poisson(complaint_lambda).astype(np.int16)

    members = pd.DataFrame(
        {
            "member_id": member_id,
            "product_id": product_id,
            "member_since": member_since.dt.date,
            "anniversary_month": member_since.dt.month.astype("int8"),
            "age_band": age_band,
            "tenure_band": tenure_group,
            "spend_tier": spend_tier,
            "push_opt_in": push_opt_in,
            "privacy_sensitive": privacy_sensitive,
            "service_complaints_12m": service_complaints,
            "data_provenance": "SYNTHETIC",
        }
    )
    card_holdings = pd.DataFrame(
        {
            "holding_id": [f"H{number:08d}" for number in member_number],
            "member_id": member_id,
            "product_id": product_id,
            "active_from": member_since.dt.date,
            "active_to": pd.Series([None] * n, dtype=object),
            "status": "ACTIVE",
            "data_provenance": "SYNTHETIC",
        }
    )

    latent_data: dict[str, object] = {
        "member_id": member_id,
        "archetype": archetype,
        "theta": theta,
        "monthly_txn_mean": monthly_txn_mean,
        "negative_binomial_r": negative_binomial_r,
        "response_segment": response_segment,
    }
    for index, category in enumerate(CATEGORIES):
        latent_data[f"weight_{category}"] = category_weights[:, index]
    latent = pd.DataFrame(latent_data)

    catalog = benefit_catalog()
    enrollment_rows: list[pd.DataFrame] = []
    for product in ("PLAT", "GOLD", "GREEN"):
        member_mask = product_id == product
        product_members = members.loc[member_mask, ["member_id", "member_since"]].reset_index(drop=True)
        product_theta = theta[member_mask]
        product_benefits = catalog.loc[catalog["product_id"] == product]
        for benefit in product_benefits.itertuples(index=False):
            if not benefit.enrollment_required:
                enrolled = np.ones(len(product_members), dtype=bool)
            else:
                probability = np.clip(0.30 + 0.64 * product_theta, 0.05, 0.97)
                enrolled = rng.random(len(product_members)) < probability
            enrolled_ts = pd.to_datetime(product_members["member_since"])
            delay = pd.to_timedelta(rng.integers(0, 31, size=len(product_members)), unit="D")
            status_ts = (enrolled_ts + delay).dt.floor("s")
            status_ts = status_ts.where(enrolled, pd.NaT)
            enrollment_rows.append(
                pd.DataFrame(
                    {
                        "member_id": product_members["member_id"],
                        "benefit_id": benefit.benefit_id,
                        "product_id": product,
                        "enrollment_status": np.where(enrolled, "ENROLLED", "NOT_ENROLLED"),
                        "enrolled_ts": status_ts,
                        "source": np.where(
                            benefit.enrollment_required,
                            "SYNTHETIC_MEMBER_ACTION",
                            "AUTOMATIC",
                        ),
                        "data_provenance": "SYNTHETIC",
                    }
                )
            )
    enrollments = pd.concat(enrollment_rows, ignore_index=True)
    return Population(
        members=members,
        card_holdings=card_holdings,
        enrollments=enrollments,
        latent=latent,
    )
