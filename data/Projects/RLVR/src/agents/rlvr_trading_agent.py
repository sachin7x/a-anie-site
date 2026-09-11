"""RLVR trading agent scaffold.

This module provides the base class for RLVR trading agents. It implements
the core loop:
1. Observe market state
2. Select action (buy/sell/hold)
3. Execute action in environment
4. Observe reward
5. Update policy using GRPO or other RL algorithm

The agent is intentionally minimal and deterministic so it can be used in
tests and backtests.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass(frozen=True)
class TradingAction:
    """Action space for trading agent."""

    BUY = 0
    SELL = 1
    HOLD = 2


class RLVRTradingAgent:
    """Base class for RLVR trading agents."""

    def __init__(self, seed: int = 42):
        self.seed = seed
        self.policy = {}

    def act(self, state: Dict[str, float], step: int = 0) -> int:
        """Select an action for the given state.

        This is a placeholder policy. The RLVR loop will replace this with
        the trained policy.
        """
        return TradingAction.HOLD

    def observe(self, state: Dict[str, float], reward: float, done: bool = False):
        """Observe new state/reward.

        Placeholder for future policy updates.
        """
        return None

    def train_step(self, trajectory: List[Dict[str, float]], gamma: float = 0.99, lambda_: float = 0.95):
        """Train agent on trajectory using GRPO or similar algorithm.

        Placeholder for future implementation.
        """
        return None
