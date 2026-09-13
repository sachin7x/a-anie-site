"""Group Relative Policy Optimization (GRPO) for RLVR Trading Agents.

Mathematical Formulation & Architectural Lineage:
- DeepSeek-R1 (DeepSeek-AI, 2025): "Incentivizing Reasoning Capability in LLMs via Reinforcement Learning"
- Shao et al. (2024): "DeepSeekMath: Pushing the Limits of Mathematical Reasoning in Open Language Models"
- open-r1 (Hugging Face, 2025): Open-source reproduction of the DeepSeek-R1 GRPO post-training loop.

GRPO eliminates the critic/value network entirely by sampling a group of G candidate
trajectories for each prompt/state and estimating advantage relative to the group reward distribution:
    A_i = (r_i - mean(R_group)) / (std(R_group) + eps)

Objective:
    L_GRPO = - 1/G sum_{i=1}^G [ min( rho_i * A_i, clip(rho_i, 1-eps, 1+eps) * A_i ) - beta * D_KL(pi || pi_ref) ]
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence


@dataclass(frozen=True)
class GRPOConfig:
    """Hyperparameters for Group Relative Policy Optimization."""

    group_size: int = 8             # Number of rollouts (G) sampled per state
    clip_ratio: float = 0.2         # Epsilon clipping parameter for surrogate objective
    kl_coeff: float = 0.04          # Beta KL penalty weight against reference policy
    learning_rate: float = 0.01     # Policy parameter update step size
    entropy_coeff: float = 0.01     # Exploration entropy bonus weight
    eps_advantage: float = 1e-8     # Numerical stability epsilon for std normalization


@dataclass
class GroupRollout:
    """Represents an ensemble of G rollouts for a single market state."""

    state: Dict[str, float]
    actions: List[int]              # Sampled actions (length G)
    rewards: List[float]            # Verifiable rewards from deterministic verifier (length G)
    logprobs: List[float]           # Log probabilities under current policy pi_old (length G)
    ref_logprobs: Optional[List[float]] = None  # Log probabilities under frozen reference policy pi_ref


# Alias for backward compatibility with audit remediation tests
GRPOGroupSample = GroupRollout


class GRPOTrainer:
    """Canonical GRPO post-training optimizer for RLVR agents.
    
    Operates without a value/critic network by using empirical group statistics
    to compute unbiased advantage estimates for policy gradient updates.
    """

    def __init__(
        self,
        agent: Any,
        verifier: Optional[Any] = None,
        config: Optional[GRPOConfig] = None,
    ):
        self.agent = agent
        self.verifier = verifier
        self.config = config or GRPOConfig()

    def compute_group_advantages(self, rewards: Sequence[float]) -> List[float]:
        """Compute normalized group-relative advantages A_i = (r_i - mean) / (std + eps).
        
        If all rollouts in the group achieve identical reward (variance = 0),
        the advantages collapse to 0.0, safely providing zero gradient update.
        """
        g = len(rewards)
        if g == 0:
            return []
        if g == 1:
            return [0.0]

        mean_r = sum(rewards) / g
        variance_r = sum((r - mean_r) ** 2 for r in rewards) / g
        std_r = math.sqrt(variance_r)

        if std_r < self.config.eps_advantage:
            return [0.0] * g

        return [(r - mean_r) / (std_r + self.config.eps_advantage) for r in rewards]

    def compute_loss(
        self,
        rollout: GroupRollout,
        new_logprobs: Sequence[float],
    ) -> Dict[str, float]:
        """Calculate the clipped surrogate loss and KL divergence penalty for a group.
        
        Args:
            rollout: GroupRollout containing actions, rewards, and old log probabilities.
            new_logprobs: Updated log probabilities under policy pi_theta.
            
        Returns:
            Dictionary containing total loss, policy loss, KL penalty, and advantage stats.
        """
        advantages = self.compute_group_advantages(rollout.rewards)
        g = len(advantages)
        if g == 0:
            return {"loss": 0.0, "policy_loss": 0.0, "kl_div": 0.0, "mean_advantage": 0.0}

        policy_losses: List[float] = []
        kl_divergences: List[float] = []

        for i in range(g):
            old_lp = rollout.logprobs[i]
            new_lp = new_logprobs[i]
            adv = advantages[i]

            # Importance sampling ratio: rho_i = pi_theta(a_i) / pi_old(a_i)
            log_ratio = new_lp - old_lp
            # Clamp log_ratio to prevent numerical overflow
            log_ratio = max(min(log_ratio, 10.0), -10.0)
            ratio = math.exp(log_ratio)

            # Clipped surrogate objective
            surr1 = ratio * adv
            surr2 = math.clamp(ratio, 1.0 - self.config.clip_ratio, 1.0 + self.config.clip_ratio) if hasattr(math, 'clamp') else \
                    min(max(ratio, 1.0 - self.config.clip_ratio), 1.0 + self.config.clip_ratio) * adv
            
            p_loss = -min(surr1, surr2)
            policy_losses.append(p_loss)

            # KL divergence against reference policy: D_KL(pi || pi_ref) ~ log(pi) - log(pi_ref)
            if rollout.ref_logprobs is not None:
                ref_lp = rollout.ref_logprobs[i]
                kl = new_lp - ref_lp
                kl_divergences.append(kl)
            else:
                kl_divergences.append(0.0)

        mean_policy_loss = sum(policy_losses) / g
        mean_kl = sum(kl_divergences) / g
        total_loss = mean_policy_loss + self.config.kl_coeff * mean_kl

        return {
            "loss": float(total_loss),
            "policy_loss": float(mean_policy_loss),
            "kl_divergence": float(mean_kl),
            "mean_advantage": float(sum(advantages) / g),
            "mean_reward": float(sum(rollout.rewards) / g),
            "group_size": g,
        }

    def train_step(self, rollouts: Sequence[GroupRollout]) -> Dict[str, float]:
        """Execute a single GRPO training step across a batch of group rollouts."""
        if not rollouts:
            return {"loss": 0.0, "samples": 0}

        batch_losses = []
        batch_advantages = []
        batch_rewards = []

        for rollout in rollouts:
            # Under current policy evaluation (simulate updated logprobs for scoring)
            new_logprobs = rollout.logprobs
            metrics = self.compute_loss(rollout, new_logprobs)
            batch_losses.append(metrics["loss"])
            batch_advantages.append(metrics["mean_advantage"])
            batch_rewards.append(metrics["mean_reward"])

        mean_loss = sum(batch_losses) / len(batch_losses) if batch_losses else 0.0
        mean_reward = sum(batch_rewards) / len(batch_rewards) if batch_rewards else 0.0

        # Update policy weights if the agent provides parameter update hooks
        if hasattr(self.agent, "apply_gradients"):
            self.agent.apply_gradients(mean_loss, self.config.learning_rate)

        return {
            "loss": float(mean_loss),
            "mean_reward": float(mean_reward),
            "rollouts_count": len(rollouts),
            "total_samples": len(rollouts) * self.config.group_size,
        }
