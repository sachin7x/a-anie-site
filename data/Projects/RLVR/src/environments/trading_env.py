"""Simple deterministic trading environment.

This environment provides a minimal but functional trading environment for
testing the RLVR loop. It is intentionally small so it can be used in unit
tests and as a starting point for more realistic environments.
"""

from __future__ import annotations

from typing import Dict, List


class TradingEnv:
    """Simple trading environment."""

    def __init__(self, prices: List[float], start_balance: float = 10000.0, fee_rate: float = 0.001):
        self.prices = prices
        self.start_balance = start_balance
        self.fee_rate = fee_rate
        self.reset()

    def reset(self) -> Dict[str, float]:
        """Reset environment."""
        self.balance = self.start_balance
        self.position = 0.0
        self.current_step = 0
        return self._state()

    def step(self, action: int) -> tuple[Dict[str, float], float, bool, dict]:
        """Execute one step."""
        if self.current_step >= len(self.prices) - 1:
            return self._state(), 0.0, True, {}

        prev_price = self.prices[self.current_step]
        curr_price = self.prices[self.current_step + 1]
        prev_return = (curr_price - prev_price) / prev_price

        if action == 0:  # BUY
            if self.position <= 0:
                self.position = self.balance / curr_price
                self.balance = 0.0
        elif action == 1:  # SELL
            if self.position > 0:
                proceeds = self.position * curr_price * (1.0 - self.fee_rate)
                self.balance += proceeds
                self.position = 0.0
        elif action == 2:  # HOLD
            pass
        else:
            raise ValueError(f"Invalid action: {action}")

        self.current_step += 1
        reward = prev_return * self.position if self.position > 0 else 0.0
        return self._state(), reward, self.current_step >= len(self.prices) - 1, {}

    def _state(self) -> Dict[str, float]:
        """Return current state."""
        return {
            "balance": self.balance,
            "position": self.position,
            "price": self.prices[self.current_step] if self.current_step < len(self.prices) else 0.0,
            "step": float(self.current_step),
        }
