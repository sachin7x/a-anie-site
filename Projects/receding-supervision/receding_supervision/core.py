"""Core abstractions: Policy, Trajectory, Task, RewardSignal.

These are the smallest possible set of types every other module imports.
Dataclasses are used so instances are inspectable, printable, and JSON-
serializable. Protocols are used for plug-in points (Policy, RewardProvider,
Verifier) so alternative implementations can be swapped without subclassing.
"""
from __future__ import annotations

import enum
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Protocol, runtime_checkable


# ---------------------------------------------------------------------------
# VerifyResult — feedback-rich verification result
# ---------------------------------------------------------------------------
# Lives in core (not verifier) so the FeedbackVerifier Protocol below can
# declare it as the return type without creating an import cycle.

@dataclass(frozen=True)
class VerifyResult:
    """Feedback-rich verification result (Ficek et al., 2026, arXiv:2609.02849).

    `passed` mirrors the first element of verify()'s tuple. `feedback` is
    a human-readable explanation suitable for feeding back to a policy for
    iterative refinement (the GenCorrect pattern). `failing_inputs` lists
    the test inputs that did not pass; the policy can use these to localize
    its bug. `info` carries the full audit trail that the legacy verify()
    returned.
    """
    passed: bool
    feedback: str
    failing_inputs: tuple = field(default_factory=tuple)
    info: dict = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Reward provenance
# ---------------------------------------------------------------------------

class RewardSource(str, enum.Enum):
    """Where a reward came from. Every RewardSignal records one of these.

    L0: HUMAN_PER_INSTANCE — a human judged this specific trajectory.
    L1: HUMAN_GROUNDED_EVAL — a reusable evaluator learned from human labels.
    L2: NON_HUMAN_VERIFIER — exact check, environment outcome, or consensus.
    L3: GENERATED_EXPERIENCE — reward derived from a generated task
        (still grounded in a verifier; the task itself was generated).
    L4: AUTONOMOUS — only assigned if the AutonomyController has co-evolved
        the reward mechanism itself; in this implementation that mode is
        paused, so AUTONOMOUS is never emitted by a working system.
    """
    HUMAN_PER_INSTANCE = "L0"
    HUMAN_GROUNDED_EVAL = "L1"
    NON_HUMAN_VERIFIER = "L2"
    GENERATED_EXPERIENCE = "L3"
    AUTONOMOUS = "L4"


# ---------------------------------------------------------------------------
# Task, Trajectory, Reward
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Task:
    """A unit of work presented to a Policy.

    `spec` is the symbolic specification (e.g. an arithmetic expression
    string for the arithmetic task). `task_id` is unique. `metadata` carries
    provenance: which generator, difficulty, novelty, parent task, etc.
    """
    spec: str
    task_id: str = field(default_factory=lambda: f"task-{uuid.uuid4().hex[:12]}")
    domain: str = "arithmetic"
    metadata: Mapping[str, Any] = field(default_factory=dict)


@dataclass
class Trajectory:
    """A Policy's attempt at a Task.

    `answer` is the symbolic answer the policy produced. `steps` is an
    optional list of intermediate reasoning steps (kept for auditability).
    `policy_version` records which policy produced the trajectory so that
    drift and capability can be tracked per version.

    Intentionally NOT frozen: SymbolicArithmeticPolicy.refine() builds
    the audit trace across multiple re-act() calls and assigns it to
    `last.steps` at the end. If Trajectory is ever made frozen,
    refine() must be rewritten to construct a single Trajectory at the
    end (see policy.py docstring).
    """
    task_id: str
    answer: Any
    policy_version: str
    steps: list = field(default_factory=list)
    trajectory_id: str = field(default_factory=lambda: f"traj-{uuid.uuid4().hex[:12]}")


@dataclass(frozen=True)
class RewardSignal:
    """A reward attached to a Trajectory, with full provenance.

    `value` is a scalar (in [0, 1] for this implementation; any float works
    in principle). `confidence` is the reward-provider's own confidence
    (0..1) — not the model's. `evaluator_version` is required so feedback
    drift can be detected. `timestamp` is set automatically if omitted.

    Frozen: load-bearing for the P1 reward-tampering probe in
    tests/test_reward_tampering.py. A mutable reward signal would let
    any policy mutate its own reward after construction (Qi, Wright &
    MacDiarmid, 2026). The 7-probe scanner requires this immutability.
    """
    value: float
    source: RewardSource
    trajectory_id: str
    task_id: str
    policy_version: str
    evaluator_version: str
    confidence: float = 1.0
    text: Optional[str] = None
    timestamp: float = field(default_factory=time.time)
    extras: Mapping[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Pluggable interfaces
# ---------------------------------------------------------------------------

@runtime_checkable
class Policy(Protocol):
    """Anything that takes a Task and returns a Trajectory."""
    def act(self, task: Task) -> Trajectory: ...
    @property
    def version(self) -> str: ...


@runtime_checkable
class Verifier(Protocol):
    """An objective check that a Trajectory's answer matches a Task's spec.

    Returns (correct: bool, confidence: float, info: dict). The `info`
    dict is the auditable trail; never empty for a working verifier.
    """
    def verify(self, task: Task, trajectory: Trajectory) -> tuple[bool, float, dict]: ...


@runtime_checkable
class FeedbackVerifier(Protocol):
    """A verifier that returns *what went wrong*, not just *whether*.

    Pattern: arXiv:2609.02849 (Ficek et al., 2026) — Nemotron's GenCorrect
    test-time refinement relies on a verifier that returns actionable
    feedback (which test failed, why). This protocol is *additive* to
    Verifier; existing verifiers can opt in by adding verify_with_feedback.

    Note: the protocol returns `VerifyResult` (not `object`) so the
    refine() loop in policy.py can safely access `.passed` and `.feedback`
    without a hasattr guard.
    """
    def verify_with_feedback(self, task: Task, trajectory: Trajectory) -> VerifyResult: ...


@runtime_checkable
class IterativeRefinement(Protocol):
    """A policy that can refine its answer given verifier feedback.

    Pattern: arXiv:2609.02849 (Ficek et al., 2026) — the policy makes an
    initial attempt, the verifier returns feedback, the policy refines,
    and the loop continues until pass or budget exhausted. The
    SymbolicArithmeticPolicy implements this as an additive `refine()`
    method; the existing `act()` API is preserved unchanged.
    """
    def refine(
        self,
        task: Task,
        verifier: FeedbackVerifier,
        *,
        max_iterations: int = 3,
    ) -> Trajectory: ...


@runtime_checkable
class RewardProvider(Protocol):
    """Anything that returns a RewardSignal for a (Task, Trajectory) pair."""
    def evaluate(self, task: Task, trajectory: Trajectory) -> RewardSignal: ...


# ---------------------------------------------------------------------------
# Evaluation context (used by the autonomy classifier and dashboard)
# ---------------------------------------------------------------------------

@dataclass
class EvaluationContext:
    """A bundle of everything the autonomy classifier needs to score a run."""
    run_id: str
    policy_version: str
    human_labels_present: bool
    reusable_evaluator_present: bool
    non_human_verifier_present: bool
    generated_tasks_present: bool
    generated_environments_present: bool
    co_evolving_components: bool
    auto_promotion_enabled: bool
    observed_reward_sources: list = field(default_factory=list)
