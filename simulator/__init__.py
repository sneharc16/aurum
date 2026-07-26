"""AURUM's reproducible synthetic card-member data simulator.

The public tables imitate a card issuer's analytical data plane. Latent data
generating variables are deliberately written to a separate ground-truth
namespace and must never be consumed as model features.
"""

from simulator.config import SimulationConfig
from simulator.pipeline import SimulationResult, run_simulation

__all__ = ["SimulationConfig", "SimulationResult", "run_simulation"]
__version__ = "0.1.0"