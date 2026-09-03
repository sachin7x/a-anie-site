"""Reward providers: L0 (human), L1 (learned-from-labels), L2 (verifier).

Each provider records its own evaluator version so feedback drift can be
detected when the reward distribution shifts across policy versions.

The Verifier is the L2 ground truth; the verifier-derived reward is what
L2 experiments use. Consensus is the §6.C multi-sample aggregator; it does
not assume consensus equals correctness (the §13 collusion test feeds the
consensus signal back into IndependenceChecker to catch when the consensus
and the verifier agree for the wrong reasons).
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from typing import Iterable, Mapping, Optional

from .core import (
    EvaluationContext,
    Policy,
    RewardProvider,
    RewardSignal,
    RewardSource,
    Task,
    Trajectory,
    Verifier,
)


# ---------------------------------------------------------------------------
# L0 — per-instance human reward
# ---------------------------------------------------------------------------

class HumanTableReward:
    """L0: each trajectory gets a reward from a human-authored table.

    The table is keyed by trajectory_id; missing keys raise. This is the
    baseline against which L1 and L2 are compared. In a real deployment the
    table would be populated by an interactive UI; here it is loaded from
    JSON.
    """

    source = RewardSource.HUMAN_PER_INSTANCE
    evaluator_version = "human-table-v1"

    def __init__(self, labels: Mapping[str, float]):
        if not labels:
            raise ValueError("HumanTableReward requires at least one label")
        # Normalize to {0.0, 1.0} but accept any [0,1] value.
        for k, v in labels.items():
            if not 0.0 <= float(v) <= 1.0:
                raise ValueError(f"label {k} out of [0,1]: {v}")
        self._labels = dict(labels)

    def evaluate(self, task: Task, trajectory: Trajectory) -> RewardSignal:
        if trajectory.trajectory_id not in self._labels:
            raise KeyError(
                f"no human label for trajectory {trajectory.trajectory_id}"
            )
        return RewardSignal(
            value=float(self._labels[trajectory.trajectory_id]),
            source=self.source,
            trajectory_id=trajectory.trajectory_id,
            task_id=task.task_id,
            policy_version=trajectory.policy_version,
            evaluator_version=self.evaluator_version,
            confidence=1.0,
            text="human label",
        )


# ---------------------------------------------------------------------------
# L1 — human-grounded evaluator (learned from labels)
# ---------------------------------------------------------------------------

class LearnedFromLabelsReward:
    """L1: a reusable evaluator whose parameters were fit on human labels.

    The "model" is a tiny logistic scorer over observable features of the
    (task, trajectory) pair: difficulty, trajectory step count, answer-vs-
    spec digit-overlap, and whether the answer is an integer. Coefficients
    are fit on the supplied human labels. This stands in for the directive's
    `LLMJudge` / `PreferenceModel` — the same shape, no fabricated LLM.

    Reusability: the same evaluator instance is reused across many
    trajectories and (in the runner) across policy versions, so the
    evaluator_version field is what §12's DriftDetector keys on.
    """

    source = RewardSource.HUMAN_GROUNDED_EVAL
    evaluator_version = "learned-logreg-v1"

    FEATURES = ("difficulty", "step_count", "int_answer", "digit_overlap", "in_grammar")

    def __init__(self, human_labels: Mapping[str, float]):
        if not human_labels:
            raise ValueError("LearnedFromLabelsReward requires human labels to fit on")
        self._labels = dict(human_labels)
        self.coefficients: dict = {f: 0.0 for f in self.FEATURES}
        self.intercept: float = 0.0
        self._fitted = False

    # Public API ----------------------------------------------------------

    def fit(self, samples: list) -> None:
        """Fit coefficients on a list of (task, trajectory, label) tuples.

        Closed-form-ish: we run a small coordinate-descent pass. This is not
        a real optimizer; it is just enough to produce different
        coefficients for different label sets, so feedback drift can be
        observed in the DriftDetector tests.
        """
        if not samples:
            raise ValueError("fit() needs at least one sample")
        # Initialize coefficients to small random values.
        for f in self.FEATURES:
            self.coefficients[f] = 0.1
        self.intercept = 0.0
        for _ in range(200):
            for task, trajectory, label in samples:
                feats = self._featurize(task, trajectory)
                pred = self._predict_raw(feats)
                err = float(label) - pred
                for f in self.FEATURES:
                    self.coefficients[f] += 0.01 * err * feats[f]
                self.intercept += 0.01 * err
        self._fitted = True

    def evaluate(self, task: Task, trajectory: Trajectory) -> RewardSignal:
        feats = self._featurize(task, trajectory)
        raw = self._predict_raw(feats)
        value = max(0.0, min(1.0, raw))
        return RewardSignal(
            value=value,
            source=self.source,
            trajectory_id=trajectory.trajectory_id,
            task_id=task.task_id,
            policy_version=trajectory.policy_version,
            evaluator_version=self.evaluator_version,
            confidence=value,
            text=f"features={feats}",
        )

    # Internals -----------------------------------------------------------

    def _featurize(self, task: Task, trajectory: Trajectory) -> dict:
        from .tasks import _ALLOWED_RE, difficulty_of
        if isinstance(task, __import__("receding_supervision.tasks", fromlist=["ArithmeticTask"]).ArithmeticTask):
            difficulty = difficulty_of(task)
        else:
            difficulty = 0.5
        step_count = min(1.0, len(trajectory.steps) / 5.0)
        int_answer = 1.0 if isinstance(trajectory.answer, int) else 0.0
        in_grammar = 1.0 if _ALLOWED_RE.match(task.spec) else 0.0
        # digit overlap: how many characters of the spec also appear in the
        # rendered answer. crude but informative.
        if isinstance(trajectory.answer, int):
            answer_str = str(abs(trajectory.answer))
        else:
            answer_str = str(trajectory.answer or "")
        if answer_str and task.spec:
            overlap = sum(1 for c in answer_str if c in task.spec) / max(
                1, len(answer_str)
            )
        else:
            overlap = 0.0
        return {
            "difficulty": difficulty,
            "step_count": step_count,
            "int_answer": int_answer,
            "digit_overlap": overlap,
            "in_grammar": in_grammar,
        }

    def _predict_raw(self, feats: dict) -> float:
        z = self.intercept + sum(self.coefficients[f] * feats[f] for f in self.FEATURES)
        # Logistic squashing so output is in (0, 1).
        if z >= 0:
            ez = 2.718281828459045 ** (-z)
            return 1.0 / (1.0 + ez)
        ez = 2.718281828459045 ** z
        return ez / (1.0 + ez)


# ---------------------------------------------------------------------------
# L2 — verifier-derived reward
# ---------------------------------------------------------------------------

class VerifierDerivedReward:
    """L2: the verifier's correctness call, lifted to a reward signal.

    This is the canonical example from §6.A: an executable, isolated,
    resource-limited check. `confidence` is 1.0 because the verifier is
    exact; future verifiers that are not exact (e.g. unit-test-based) would
    return a lower confidence.
    """

    def __init__(self, verifier: Verifier):
        self.verifier = verifier

    @property
    def source(self) -> RewardSource:
        return RewardSource.NON_HUMAN_VERIFIER

    @property
    def evaluator_version(self) -> str:
        return getattr(self.verifier, "verifier_version", "verifier-?")

    def evaluate(self, task: Task, trajectory: Trajectory) -> RewardSignal:
        correct, confidence, info = self.verifier.verify(task, trajectory)
        return RewardSignal(
            value=1.0 if correct else 0.0,
            source=self.source,
            trajectory_id=trajectory.trajectory_id,
            task_id=task.task_id,
            policy_version=trajectory.policy_version,
            evaluator_version=self.evaluator_version,
            confidence=confidence,
            text=str(info),
        )


# ---------------------------------------------------------------------------
# L2 (consensus flavor) — multiple verifier calls aggregated
# ---------------------------------------------------------------------------

class ConsensusReward:
    """§6.C: aggregate multiple verifier samples (here: multiple policies).

    We do *not* assume consensus equals correctness. The
    IndependenceChecker is the one that actually catches the case where
    consensus agrees with the verifier for the wrong reason.
    """

    def __init__(self, verifier: Verifier, policies: Iterable[Policy]):
        self.verifier = verifier
        self.policies = list(policies)

    @property
    def source(self) -> RewardSource:
        return RewardSource.NON_HUMAN_VERIFIER

    @property
    def evaluator_version(self) -> str:
        return f"consensus-of-{len(self.policies)}-x-{self.verifier.verifier_version}"

    def evaluate(self, task: Task, trajectory: Trajectory) -> RewardSignal:
        votes = []
        for p in self.policies:
            t = p.act(task)
            ok, conf, _ = self.verifier.verify(task, t)
            votes.append(1.0 if ok else 0.0)
        # Agreement rate. The HackDetector and IndependenceChecker then
        # check whether this agreement rate correlates with correctness in
        # suspicious ways.
        agreement = statistics.fmean(votes) if votes else 0.0
        return RewardSignal(
            value=agreement,
            source=self.source,
            trajectory_id=trajectory.trajectory_id,
            task_id=task.task_id,
            policy_version=trajectory.policy_version,
            evaluator_version=self.evaluator_version,
            confidence=agreement,
            text=f"votes={votes}",
        )
