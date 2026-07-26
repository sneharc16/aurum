"""Beta-Bernoulli Thompson sampler for channel and daypart selection."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd


@dataclass(slots=True)
class ThompsonSlotBandit:
    """Persistable open-rate bandit; causal targeting remains upstream."""

    seed: int = 42
    priors: dict[str, tuple[float, float]] = field(default_factory=dict)
    _rng: np.random.Generator = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._rng = np.random.default_rng(self.seed)

    @staticmethod
    def arm_name(channel: str, daypart: str) -> str:
        return f"{channel}|{daypart}"

    def ensure_arm(
        self,
        channel: str,
        daypart: str,
        *,
        alpha: float = 1.0,
        beta: float = 1.0,
    ) -> None:
        if alpha <= 0.0 or beta <= 0.0:
            raise ValueError("Beta posterior parameters must be positive")
        self.priors.setdefault(self.arm_name(channel, daypart), (alpha, beta))

    def choose(
        self,
        allowed_arms: list[tuple[str, str]],
    ) -> tuple[str, str]:
        if not allowed_arms:
            raise ValueError("allowed_arms cannot be empty")
        draws: list[float] = []
        for channel, daypart in allowed_arms:
            self.ensure_arm(channel, daypart)
            alpha, beta = self.priors[self.arm_name(channel, daypart)]
            draws.append(float(self._rng.beta(alpha, beta)))
        return allowed_arms[int(np.argmax(draws))]

    def update(
        self,
        channel: str,
        daypart: str,
        *,
        opened: bool,
    ) -> None:
        self.ensure_arm(channel, daypart)
        name = self.arm_name(channel, daypart)
        alpha, beta = self.priors[name]
        self.priors[name] = (
            alpha + float(opened),
            beta + float(not opened),
        )

    def to_frame(self) -> pd.DataFrame:
        rows = []
        for arm, (alpha, beta) in sorted(self.priors.items()):
            channel, daypart = arm.split("|", maxsplit=1)
            rows.append(
                {
                    "channel": channel,
                    "daypart": daypart,
                    "alpha": alpha,
                    "beta": beta,
                    "posterior_mean_open_rate": alpha / (alpha + beta),
                }
            )
        return pd.DataFrame(rows)

    @classmethod
    def from_frame(
        cls,
        frame: pd.DataFrame,
        *,
        seed: int = 42,
    ) -> ThompsonSlotBandit:
        bandit = cls(seed=seed)
        for row in frame.itertuples(index=False):
            bandit.ensure_arm(
                str(row.channel),
                str(row.daypart),
                alpha=float(row.alpha),
                beta=float(row.beta),
            )
        return bandit
