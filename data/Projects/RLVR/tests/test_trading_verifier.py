"""Tests for TradingStrategyVerifier."""

from src.verifiers.trading_verifier import TradingStrategyVerifier, Verdict


def test_verify_empty_returns():
    verifier = TradingStrategyVerifier()
    verdict = verifier.verify([])
    assert verdict.passed is False
    assert verdict.score == 0.0


def test_verify_high_sharpe_passes():
    """A high-Sharpe strategy should pass."""
    verifier = TradingStrategyVerifier(min_sharpe=0.5, max_drawdown=0.25, min_win_rate=0.45)
    returns = [0.02, 0.03, -0.01, 0.04, 0.02, 0.01, 0.03, -0.01]
    trades = [{"pnl": 100.0}] * 5 + [{"pnl": -20.0}] * 2
    verdict = verifier.verify(returns, trades=trades)
    assert verdict.passed is True
    assert verdict.score > 0.0


def test_verify_low_sharpe_fails():
    """A low-Sharpe strategy should fail."""
    verifier = TradingStrategyVerifier(min_sharpe=1.0, max_drawdown=0.1, min_win_rate=0.7)
    returns = [0.001, -0.001, 0.002, -0.002, 0.001]
    trades = [{"pnl": 1.0}] * 3 + [{"pnl": -5.0}] * 2
    verdict = verifier.verify(returns, trades=trades)
    assert verdict.passed is False


def test_verify_different_configs():
    """Verify with different thresholds."""
    verifier = TradingStrategyVerifier(min_sharpe=0.1, max_drawdown=1.0, min_win_rate=0.1)
    returns = [0.01, -0.02, 0.03, 0.01, 0.02]
    trades = [{"pnl": 1.0}, {"pnl": -0.5}]
    verdict = verifier.verify(returns, trades=trades)
    assert verdict.passed is True


def test_verify_deterministic():
    """Same input always produces same output."""
    verifier = TradingStrategyVerifier()
    returns = [0.01, 0.02, 0.015, -0.005, 0.02]
    trades = [{"pnl": 10.0}, {"pnl": -5.0}]
    v1 = verifier.verify(returns, trades=trades)
    v2 = verifier.verify(returns, trades=trades)
    assert v1.score == v2.score
    assert v1.passed == v2.passed
