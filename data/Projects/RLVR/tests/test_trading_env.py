"""Tests for TradingEnv."""

from environments.trading_env import TradingEnv


def test_env_step_buy():
    env = TradingEnv(prices=[100.0, 101.0, 102.0, 101.5, 103.0])
    state = env.reset()
    state, reward, done, info = env.step(0)  # BUY
    assert done is False
    assert state["step"] == 1.0


def test_env_step_sell():
    env = TradingEnv(prices=[100.0, 101.0, 102.0, 101.5, 103.0])
    state = env.reset()
    state, reward, done, info = env.step(1)  # SELL
    assert done is False


def test_env_step_hold():
    env = TradingEnv(prices=[100.0, 101.0, 102.0, 101.5, 103.0])
    state = env.reset()
    state, reward, done, info = env.step(2)  # HOLD
    assert done is False
    assert state["balance"] == 10000.0


def test_env_reset():
    env = TradingEnv(prices=[100.0, 101.0, 102.0])
    state = env.reset()
    assert state["balance"] == 10000.0
    assert state["position"] == 0.0
    assert state["step"] == 0.0


def test_env_done():
    env = TradingEnv(prices=[100.0])
    state = env.reset()
    state, reward, done, info = env.step(0)
    assert done is True
    assert state["step"] == 0.0
