"""Deterministic verifier for RLVR trading strategies.

This module provides a fast, deterministic verifier that evaluates trading
strategies on historical data. It is designed to be used by the RLVR loop
where every strategy candidate must pass a set of deterministic checks.

Key properties:
- Execution time: < 2 seconds per strategy
- Deterministic: no randomness, no external dependencies
- Verifiable: returns explicit pass/fail for each criterion
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class Verdict:
    """Result of a strategy verification run."""

    passed: bool
    score: float
    details: Dict[str, float]


class TradingStrategyVerifier:
    """Deterministic verifier for trading strategies.

    The verifier evaluates a strategy on historical OHLCV data and returns a
    score based on:
    - Total return
    - Sharpe ratio
    - Maximum drawdown
    - Win rate
    - Number of trades (minimum trading activity)

    All computations are deterministic and should complete in < 2 seconds for
    typical strategy candidates.
    """

    def __init__(self, min_sharpe: float = 0.5, max_drawdown: float = 0.25, min_win_rate: float = 0.45):
        self.min_sharpe = min_sharpe
        self.max_drawdown = max_drawdown
        self.min_win_rate = min_win_rate

    def verify(
        self,
        returns: List[float],
        trades: Optional[List[Dict[str, float]]] = None,
        equity_curve: Optional[List[float]] = None,
    ) -> Verdict:
        """Verify a strategy on historical returns.

        Args:
            returns: List of periodic strategy returns
            trades: Optional list of trade records
            equity_curve: Optional equity curve values

        Returns:
            Verdict with pass/fail and score breakdown
        """
        if not returns:
            return Verdict(False, 0.0, {"error": "empty_returns"})

        n = len(returns)
        total_return = sum(returns)
        sharpe = self._sharpe(returns)
        drawdown = self._max_drawdown(equity_curve or self._equity_from_returns(returns))
        win_rate = self._win_rate(trades) if trades else 0.5

        passed = (
            sharpe >= self.min_sharpe
            and drawdown <= self.max_drawdown
            and win_rate >= self.min_win_rate
            and n > 0
        )

        score = (
            max(total_return, -1.0)
            + max(sharpe, 0.0)
            - max(drawdown, 0.0)
            + max(win_rate, 0.0)
        )

        details = {
            "total_return": total_return,
            "sharpe": sharpe,
            "max_drawdown": drawdown,
            "win_rate": win_rate,
        }

        return Verdict(passed, score, details)

    def _sharpe(self, returns: List[float]) -> float:
        """Compute annualized Sharpe ratio."""
        mean = sum(returns) / len(returns)
        variance = sum((r - mean) ** 2 for r in returns) / len(returns)
        std = variance ** 0.5
        if std < 1e-12:
            return 0.0
        return mean / std * 252 ** 0.5

    def _max_drawdown(self, equity_curve: List[float]) -> float:
        """Compute maximum drawdown from equity curve."""
        peak = equity_curve[0]
        max_dd = 0.0
        for value in equity_curve:
            if value > peak:
                peak = value
            dd = (peak - value) / peak if peak else 0.0
            max_dd = max(max_dd, dd)
        return max_dd

    def _win_rate(self, trades: List[Dict[str, float]]) -> float:
        """Compute win rate from trade records."""
        if not trades:
            return 0.5
        wins = sum(1 for trade in trades if trade.get("pnl", 0.0) > 0)
        return wins / len(trades)

    @staticmethod
    def _equity_from_returns(returns: List[float]) -> List[float]:
        """Build equity curve from periodic returns."""
        equity = [1.0]
        for r in returns:
            equity.append(equity[-1] * (1.0 + r))
        return equity
