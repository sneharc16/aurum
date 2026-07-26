"""Versioned synthetic card, benefit, merchant, and behavioral catalogs."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

CATEGORIES: tuple[str, ...] = (
    "airline",
    "lodging",
    "dining",
    "grocery",
    "rideshare",
    "streaming",
    "electronics",
    "retail",
    "other",
)

MCC_BY_CATEGORY: dict[str, str] = {
    "airline": "4511",
    "lodging": "7011",
    "dining": "5812",
    "grocery": "5411",
    "rideshare": "4121",
    "streaming": "4899",
    "electronics": "5732",
    "retail": "5311",
    "other": "5999",
}

MERCHANTS_BY_CATEGORY: dict[str, tuple[str, ...]] = {
    "airline": ("Skyward Air", "Meridian Airlines", "Northstar Airways"),
    "lodging": ("Harbor Hotels", "Aster Suites", "Fine Travel Hotels"),
    "dining": ("Table & Vine", "City Kitchen", "QuickBite Delivery"),
    "grocery": ("Fresh Basket", "Daily Market", "Green Grocer"),
    "rideshare": ("MetroRide", "CityCab", "Swift Mobility"),
    "streaming": ("ViewStream", "SoundWave", "Daily Digital"),
    "electronics": ("Circuit House", "Device Depot", "TechSquare"),
    "retail": ("Luxe Avenue", "North Department Store", "Everyday Retail"),
    "other": ("ClearPass", "General Services", "Local Merchant"),
}


@dataclass(frozen=True, slots=True)
class ArchetypeSpec:
    """Parameters for one latent behavioral archetype."""

    probability: float
    monthly_txn_mean: float
    negative_binomial_r: float
    theta_a: float
    theta_b: float
    category_alpha: tuple[float, ...]


ARCHETYPES: dict[str, ArchetypeSpec] = {
    "ROAD_WARRIOR": ArchetypeSpec(
        0.12,
        45.0,
        25.0,
        8.0,
        2.0,
        (8.0, 6.0, 3.0, 1.5, 3.0, 1.0, 1.5, 2.0, 2.0),
    ),
    "URBAN_OPTIMIZER": ArchetypeSpec(
        0.23,
        32.0,
        20.0,
        6.0,
        3.0,
        (1.5, 1.5, 7.0, 3.0, 5.0, 4.0, 1.5, 3.5, 2.0),
    ),
    "ASPIRATIONAL": ArchetypeSpec(
        0.25,
        18.0,
        12.0,
        4.0,
        4.0,
        (2.0, 2.0, 4.0, 4.0, 2.0, 2.0, 2.5, 5.0, 3.0),
    ),
    "PASSIVE_AFFLUENT": ArchetypeSpec(
        0.25,
        12.0,
        8.0,
        3.0,
        4.0,
        (2.5, 3.0, 4.0, 2.0, 1.5, 1.5, 4.0, 5.0, 3.0),
    ),
    "DORMANT": ArchetypeSpec(
        0.15,
        4.0,
        3.0,
        1.5,
        6.0,
        (1.0, 1.0, 2.0, 3.5, 1.0, 1.5, 1.0, 2.0, 4.0),
    ),
}


@dataclass(frozen=True, slots=True)
class TicketSpec:
    mean_usd: float
    sigma: float

    @property
    def lognormal_mu(self) -> float:
        return float(np.log(self.mean_usd) - 0.5 * self.sigma**2)


TICKET_SPECS: dict[str, TicketSpec] = {
    "airline": TicketSpec(420.0, 0.55),
    "lodging": TicketSpec(310.0, 0.45),
    "dining": TicketSpec(68.0, 0.70),
    "grocery": TicketSpec(95.0, 0.45),
    "rideshare": TicketSpec(24.0, 0.65),
    "streaming": TicketSpec(17.0, 0.22),
    "electronics": TicketSpec(310.0, 0.80),
    "retail": TicketSpec(125.0, 0.70),
    "other": TicketSpec(75.0, 0.85),
}

PRODUCT_ROWS: tuple[dict[str, object], ...] = (
    {
        "product_id": "PLAT",
        "card_name": "Platinum-tier",
        "annual_fee_usd": 895.0,
        "currency": "USD",
        "effective_from": "2024-01-01",
        "effective_to": None,
    },
    {
        "product_id": "GOLD",
        "card_name": "Gold-tier",
        "annual_fee_usd": 325.0,
        "currency": "USD",
        "effective_from": "2024-01-01",
        "effective_to": None,
    },
    {
        "product_id": "GREEN",
        "card_name": "Green-tier",
        "annual_fee_usd": 150.0,
        "currency": "USD",
        "effective_from": "2024-01-01",
        "effective_to": None,
    },
)


def _benefit(
    product_id: str,
    benefit_id: str,
    name: str,
    benefit_type: str,
    cadence: str,
    cap: float | None,
    categories: tuple[str, ...],
    *,
    enrollment_required: bool = False,
    valuation_method: str = "FACE_VALUE",
    market_proxy_usd: float | None = None,
    risk_window_days: int = 7,
    december_cap_usd: float | None = None,
) -> dict[str, object]:
    eligible_mcc = [MCC_BY_CATEGORY[category] for category in categories]
    merchants = [
        merchant
        for category in categories
        for merchant in MERCHANTS_BY_CATEGORY[category]
    ]
    return {
        "benefit_id": benefit_id,
        "product_id": product_id,
        "benefit_name": name,
        "benefit_type": benefit_type,
        "cadence": cadence,
        "period_cap_usd": cap,
        "eligible_mcc": eligible_mcc,
        "eligible_mcc_groups": list(categories),
        "eligible_merchants": merchants,
        "enrollment_required": enrollment_required,
        "valuation_method": valuation_method,
        "market_proxy_usd": market_proxy_usd,
        "risk_window_days": risk_window_days,
        "december_cap_usd": december_cap_usd,
        "effective_from": pd.Timestamp("2024-01-01").date(),
        "effective_to": None,
        "rules_version": "2026.1-synthetic",
    }


BENEFIT_ROWS: tuple[dict[str, object], ...] = (
    _benefit("PLAT", "AIR_CREDIT", "Airline incidental credit", "STATEMENT_CREDIT",
             "ANNUAL_CALENDAR", 200.0, ("airline",), enrollment_required=True, risk_window_days=45),
    _benefit("PLAT", "HOTEL_CREDIT", "Prepaid hotel credit", "STATEMENT_CREDIT",
             "SEMI_ANNUAL", 150.0, ("lodging",), risk_window_days=30),
    _benefit("PLAT", "DIGITAL_ENT", "Digital entertainment credit", "STATEMENT_CREDIT",
             "MONTHLY", 25.0, ("streaming",), enrollment_required=True),
    _benefit("PLAT", "RIDESHARE", "Rideshare credit", "STATEMENT_CREDIT",
             "MONTHLY", 15.0, ("rideshare",), december_cap_usd=35.0),
    _benefit("PLAT", "RETAIL_LUX", "Luxury retail credit", "STATEMENT_CREDIT",
             "SEMI_ANNUAL", 50.0, ("retail",), enrollment_required=True, risk_window_days=30),
    _benefit("PLAT", "DINING", "Dining credit", "STATEMENT_CREDIT",
             "QUARTERLY", 100.0, ("dining",), enrollment_required=True, risk_window_days=21),
    _benefit("PLAT", "LOUNGE", "Airport lounge access", "LOUNGE",
             "PER_EVENT", None, ("airline",), valuation_method="MARKET_PROXY",
             market_proxy_usd=50.0),
    _benefit("PLAT", "CLEAR_CREDIT", "Expedited-security credit", "FEE_CREDIT",
             "ANNUAL_MEMBERSHIP", 209.0, ("other",), enrollment_required=True,
             risk_window_days=45),
    _benefit("PLAT", "PURCH_PROT", "Purchase protection", "PROTECTION",
             "PER_EVENT", None, ("electronics", "retail"), valuation_method="ACTUARIAL_EV"),
    _benefit("PLAT", "RET_PROT", "Return protection", "PROTECTION",
             "PER_EVENT", None, ("electronics", "retail"), valuation_method="ACTUARIAL_EV"),
    _benefit("PLAT", "TRIP_DELAY", "Trip-delay protection", "PROTECTION",
             "PER_EVENT", None, ("airline",), valuation_method="ACTUARIAL_EV"),
    _benefit("GOLD", "DINING", "Dining credit", "STATEMENT_CREDIT",
             "MONTHLY", 10.0, ("dining",)),
    _benefit("GOLD", "FOOD_DELIVERY", "Food-delivery credit", "STATEMENT_CREDIT",
             "MONTHLY", 10.0, ("dining",), enrollment_required=True),
    _benefit("GOLD", "AIR_CREDIT", "Airline incidental credit", "STATEMENT_CREDIT",
             "ANNUAL_CALENDAR", 100.0, ("airline",), enrollment_required=True,
             risk_window_days=45),
    _benefit("GOLD", "PURCH_PROT", "Purchase protection", "PROTECTION",
             "PER_EVENT", None, ("electronics", "retail"), valuation_method="ACTUARIAL_EV"),
    _benefit("GOLD", "RET_PROT", "Return protection", "PROTECTION",
             "PER_EVENT", None, ("electronics", "retail"), valuation_method="ACTUARIAL_EV"),
    _benefit("GREEN", "CLEAR_CREDIT", "Expedited-security credit", "FEE_CREDIT",
             "ANNUAL_MEMBERSHIP", 209.0, ("other",), enrollment_required=True,
             risk_window_days=45),
    _benefit("GREEN", "LOUNGE_PASS", "Airport lounge passes", "LOUNGE",
             "ANNUAL_CALENDAR", 2.0, ("airline",), valuation_method="MARKET_PROXY",
             market_proxy_usd=50.0, risk_window_days=45),
    _benefit("GREEN", "TRIP_DELAY", "Trip-delay protection", "PROTECTION",
             "PER_EVENT", None, ("airline",), valuation_method="ACTUARIAL_EV"),
)


def card_products() -> pd.DataFrame:
    frame = pd.DataFrame(PRODUCT_ROWS)
    frame["effective_from"] = pd.to_datetime(frame["effective_from"]).dt.date
    return frame


def benefit_catalog() -> pd.DataFrame:
    return pd.DataFrame(BENEFIT_ROWS)


def mcc_map() -> pd.DataFrame:
    rows: list[dict[str, str]] = []
    for category, mcc in MCC_BY_CATEGORY.items():
        for merchant in MERCHANTS_BY_CATEGORY[category]:
            rows.append(
                {
                    "mcc": mcc,
                    "mcc_group": category,
                    "merchant_name": merchant,
                    "rules_version": "2026.1-synthetic",
                }
            )
    return pd.DataFrame(rows)


def category_seasonality(month: np.ndarray) -> np.ndarray:
    """Return row-wise category multipliers for integer calendar months."""

    result = np.ones((len(month), len(CATEGORIES)), dtype=np.float64)
    airline = CATEGORIES.index("airline")
    lodging = CATEGORIES.index("lodging")
    retail = CATEGORIES.index("retail")
    peak_travel = np.isin(month, [6, 7, 12])
    holiday_retail = np.isin(month, [11, 12])
    result[peak_travel, airline] = 1.5
    result[peak_travel, lodging] = 1.35
    result[holiday_retail, retail] = 1.8
    return result