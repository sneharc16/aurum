"""Attention-constrained outreach, experimentation, and product-fit policy."""

from nudge.bandit import ThompsonSlotBandit
from nudge.economics import EIVConfig, score_expected_incremental_value
from nudge.measurement import assign_measurement_holdout, measure_campaign
from nudge.optimizer import QueuePolicy, select_nudge_queue
from nudge.value_fit import (
    ValueFitPolicy,
    assign_next_best_action,
    counterfactual_product_fit,
)

__all__ = [
    "EIVConfig",
    "QueuePolicy",
    "ThompsonSlotBandit",
    "ValueFitPolicy",
    "assign_measurement_holdout",
    "assign_next_best_action",
    "counterfactual_product_fit",
    "measure_campaign",
    "score_expected_incremental_value",
    "select_nudge_queue",
]
