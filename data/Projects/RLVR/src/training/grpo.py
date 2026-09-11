"""GRPO training loop for RLVR trading agents.

This module implements the Generalized Advantage Estimation (GAE) and
Generalized Advantage Estimation (GRPO) patterns described in the KAIST
paper and Stanford CRFM RLVR code.

GRPO trains a policy without a value function by using the mean advantage
across a batch of trajectories. This makes it well-suited for environments
where rewards are noisy or sparse, such as trading.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class GRPOConfig:
    """Configuration for GRPO training."""

    batch_size: int = 8
    gamma: float = 0.99
    lambda_: float = 0.95
    clip_ratio: float = 0.2
    value_coef: float = 0.5
    entropy_coef: float = 0.01


class GRPOTrainer:
    """GRPO trainer for RLVR trading agents."""

    def __init__(self, agent, config: Optional[GRPOConfig] = None):
        self.agent = agent
        self.config = config or GRPOConfig()

    def train(self, trajectories: List[List[Dict[str, float]]]) -> Dict[str, float]:
        """Train on a batch of trajectories.

        Returns:
            Training metrics dictionary
        """
        if not trajectories:
            return {"loss": 0.0, "advantage_mean": 0.0}

        # Placeholder implementation. The core loop is:
        # 1. Collect trajectories
        # 2. Compute returns
        # 3. Compute advantages using GAE
        # 4. Update policy with clipped objective
        # 5. Log metrics

        advantages = []
        returns = []
        for traj in trajectories:
            for step in traj:
                returns.append(step.get("return", 0.0))
                advantages.append(step.get("advantage", 0.0))

        advantage_mean = sum(advantages) / len(advantages) if advantages else 0.0
        return_loss = self._squared_error(returns, advantage_mean)

        return {
            "loss": return_loss,
            "advantage_mean": advantage_mean,
            "samples": len(advantages),
        }

    @staticmethod
    def _squared_error(values: List[float], mean: float) -> float:
        """Compute mean squared error."""
        if not values:
            return 0.0
        return sum((v - mean) ** 2 for v in values) / len(values)
