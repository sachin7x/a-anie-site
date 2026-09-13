"""RLVR trading agent scaffold with Process Supervision & Pre-Execution Verifier Intercept.

This module provides the base class for RLVR trading agents. It implements
the core loop:
1. Observe market state
2. Formulate candidate action (Think-Plan-Act, World Model, Lateral Ensemble)
3. Pre-Execution Verifier Intercept Gate (audits leverage, stop-loss invariants, EV)
4. Execute action in environment or counterfactual fallback (HOLD)
5. Update policy using Canonical GRPO
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Any
import numpy as np


@dataclass(frozen=True)
class TradingAction:
    """Action space for trading agent."""

    BUY = 0
    SELL = 1
    HOLD = 2


class RLVRTradingAgent:
    """Base class for RLVR trading agents with pre-execution verifier intercept."""

    def __init__(self, seed: int = 42, enable_verifier_intercept: bool = True):
        self.seed = seed
        self.enable_verifier_intercept = enable_verifier_intercept
        self.policy = {}

    def act(self, state: Dict[str, float], step: int = 0) -> int:
        """Select an action for the given state. Default to HOLD."""
        return TradingAction.HOLD

    def observe(self, state: Dict[str, float], reward: float, done: bool = False):
        """Observe new state/reward."""
        return None

    def train_step(self, trajectory: List[Dict[str, float]], gamma: float = 0.99, lambda_: float = 0.95):
        """Train agent on trajectory."""
        return None

    def verify_action_intercept(self, state: Dict[str, Any], candidate_action: int) -> int:
        """Pre-Execution Verifier Intercept Gate (RAGEN / LEAP Standard).
        
        Audits candidate action before committing execution. If proposed action
        violates risk bounds or has negative expected value, intercepts and forces HOLD.
        """
        if not self.enable_verifier_intercept or candidate_action == TradingAction.HOLD:
            return candidate_action

        from src.verifiers.walk_forward_verifier import WalkForwardRLVRVerifier
        verifier = WalkForwardRLVRVerifier(min_ev_pct=0.005, min_fill_prob=0.35, min_profit_factor=1.6)

        price = float(state.get("price", 100.0))
        volatility = float(state.get("volatility", 0.02))
        obi = float(state.get("order_book_imbalance", 0.0))

        discount = max(0.012, volatility * 1.5)
        risk_buf = max(0.01, volatility * 1.0)
        is_buy = (candidate_action == TradingAction.BUY)

        # Immediate hard rejection for toxic order books (heavy adverse selling/buying pressure)
        if (is_buy and obi < -0.5) or (not is_buy and obi > 0.5):
            return TradingAction.HOLD

        if is_buy:
            entry = price * (1.0 - discount)
            sl = entry * (1.0 - risk_buf)
            tp = entry + (entry - sl) * 3.5
        else:
            entry = price * (1.0 + discount)
            sl = entry * (1.0 + risk_buf)
            tp = entry - (sl - entry) * 3.5

        # Calibrate win rate prior based on order book imbalance
        win_rate = 0.55 + 0.10 * (obi if is_buy else -obi)

        verdict = verifier.verify_setup(
            entry_price=entry,
            stop_loss=sl,
            take_profit=tp,
            current_market_price=price,
            is_buy=is_buy,
            order_book_imbalance=obi,
            volatility_sigma=volatility,
            win_rate_prior=win_rate,
        )

        if not verdict.passed:
            # Pre-flight intercept: Rejects bad setups to prevent reward hacking
            return TradingAction.HOLD

        return candidate_action

    def act_with_world_model(self, state: Dict[str, float]) -> int:
        """Choose an action after simulating market impact with seeded pseudo-random determinism."""
        from src.world_model.market_simulator import MarketWorldModel
        wm = MarketWorldModel(seed=self.seed)
        
        best_action = TradingAction.HOLD
        best_score = -float('inf')
        
        for action in [TradingAction.BUY, TradingAction.SELL, TradingAction.HOLD]:
            sim = wm.simulate(state, action, seed=self.seed)
            score = sim["expected_return"] - 0.1 * sim["volatility_pred"] - 0.05 * abs(sim["slippage_bps"]) / 100.0
            if score > best_score:
                best_score = score
                best_action = action

        return self.verify_action_intercept(state, best_action)

    def act_with_lateral_thinking(self, state: Dict[str, float]) -> int:
        """Run lateral thinking agents, merge beliefs with prior precision, then call policy."""
        from src.agents.lateral import technical_agent, fundamental_agent, sentiment_agent, risk_agent
        from src.agents.lateral.microstructure_agent import MicrostructureAgent
        from src.agents.lateral.derivatives_agent import DerivativesAgent

        agents = [
            technical_agent.TechnicalAgent("tech"),
            fundamental_agent.FundamentalAgent("fund"),
            sentiment_agent.SentimentAgent("sent"),
            risk_agent.RiskAgent("risk"),
            MicrostructureAgent(),
            DerivativesAgent(),
        ]
        # 1. Each agent observes raw market data
        for ag in agents:
            ag.observe(state)

        # 2. Lateral belief exchange with prior precision retention
        for _ in range(2):
            beliefs = [ag.get_belief() for ag in agents]
            for ag, b in zip(agents, beliefs):
                others = [b2 for i, b2 in enumerate(beliefs) if i != agents.index(ag)]
                ag.merge_beliefs(others)

        # 3. Consensus determination
        net_bias = np.mean([ag.belief_mu[0] for ag in agents])
        if net_bias > 0.25:
            chosen = TradingAction.BUY
        elif net_bias < -0.25:
            chosen = TradingAction.SELL
        else:
            chosen = TradingAction.HOLD

        return self.verify_action_intercept(state, chosen)

    def act_with_think_plan_act(self, state: Dict[str, float]) -> int:
        """Full Think-Plan-Act cycle using seeded hypothesis planning."""
        from src.think_plan_act.hypotheses import MarketHypotheses
        from src.think_plan_act.planner import FastPlanner
        from src.think_plan_act.feedback import SimpleFeedback

        hyps = MarketHypotheses.generate(state)
        if not hasattr(self, "_fb"):
            self._fb = SimpleFeedback()

        planner = FastPlanner(lookback=5)
        best_action = TradingAction.HOLD
        best_score = -float('inf')
        best_hyp = None

        for hyp in hyps:
            for action in [TradingAction.BUY, TradingAction.SELL, TradingAction.HOLD]:
                score = planner.evaluate(state, hyp, action)
                if score > best_score:
                    best_score = score
                    best_action = action
                    best_hyp = hyp["name"]

        self._last_hyp = best_hyp
        self._last_action = best_action
        return self.verify_action_intercept(state, best_action)

    def feedback(self, reward: float):
        """Update hypothesis beliefs from empirical reward."""
        if hasattr(self, "_last_hyp") and self._last_hyp:
            self._fb.update(self._last_hyp, reward)
