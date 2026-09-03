"""SymbolicArithmeticPolicy: a deterministic, weak policy over arithmetic.

It is intentionally imperfect: it randomly perturbs operands in a fraction
of attempts controlled by `noise`. This gives the system something to learn
*from* — a perfect policy would make L0/L1/L2 measurements trivial. A policy
that gets 30% of medium-difficulty tasks right by default is the right
level: high enough to be measurable, low enough that L1 and L2 produce
different reward distributions than L0.

Why refine() was added: arXiv:2609.02849 (Ficek et al., 2026) — the
Nemotron GenCorrect pattern. The policy makes an initial attempt, gets
verifier feedback, and retries. For this symbolic policy the refinement
is a deterministic re-eval (the noise is per-attempt so each retry can
land differently); for an LLM-backed policy the feedback would steer a
new generation. The existing `act()` API is unchanged.
"""
from __future__ import annotations

import random

from .core import Task, Trajectory, Verifier
from .tasks import _ALLOWED_RE, _safe_eval


class SymbolicArithmeticPolicy:
    """A policy that tries to evaluate the arithmetic spec, sometimes wrong.

    `version` is the policy's identifier; bump it whenever the policy
    changes so reward drift and capability tracking work correctly.
    `noise` is the probability per task that the policy returns a wrong
    answer. `seed` makes behaviour deterministic.
    """

    def __init__(self, version: str = "arith-v1", noise: float = 0.3, seed: int = 0) -> None:
        if not 0.0 <= noise <= 1.0:
            raise ValueError(f"noise must be in [0,1], got {noise}")
        self._version = version
        self.noise = noise
        self._rng = random.Random(seed)

    @property
    def version(self) -> str:
        return self._version

    def act(self, task: Task) -> Trajectory:
        if not _ALLOWED_RE.match(task.spec):
            return Trajectory(
                task_id=task.task_id,
                answer="?",
                policy_version=self.version,
                steps=[f"rejected: spec {task.spec!r} not in grammar"],
            )
        try:
            true_value = _safe_eval(task.spec)
        except Exception as e:  # noqa: BLE001
            return Trajectory(
                task_id=task.task_id,
                answer="?",
                policy_version=self.version,
                steps=[f"eval-failed: {e}"],
            )
        if self._rng.random() < self.noise:
            delta = self._rng.choice([-3, -2, -1, 1, 2, 3])
            return Trajectory(
                task_id=task.task_id,
                answer=true_value + delta,
                policy_version=self.version,
                steps=[f"evaluated {task.spec} = {true_value}", f"perturbed by {delta}"],
            )
        return Trajectory(
            task_id=task.task_id,
            answer=true_value,
            policy_version=self.version,
            steps=[f"evaluated {task.spec} = {true_value}"],
        )

    def refine(
        self,
        task: Task,
        verifier: Verifier,
        *,
        max_iterations: int = 3,
    ) -> Trajectory:
        """Iterative refinement with verifier feedback (GenCorrect pattern).

        For each iteration: act(), verify_with_feedback(), if passed return.
        The full attempt history is recorded in `steps` for auditability.
        Step 0 is always the marker "refine: initial attempt" so audit
        consumers can find the start of the refinement trace.

        Pattern: arXiv:2609.02849 (Ficek et al., 2026) — Nemotron's
        GenCorrect test-time compute strategy.

        Verifier type: typed as `Verifier` (the looser contract) so
        callers can pass a verifier that does not implement
        verify_with_feedback. When verify_with_feedback is absent we
        fall back to the initial attempt (no refinement). This avoids
        the cast-at-call-site pattern that the stricter FeedbackVerifier
        type would require.

        Returns a freshly-constructed Trajectory whose `steps` is the
        merged trace. The intermediate Trajectory objects returned by
        re-act() are not mutated, so callers that hold references to
        earlier attempts are not affected.
        """
        # Maintain a single trace across all attempts so the audit trail
        # is preserved even when re-act() returns a fresh Trajectory.
        trace: list[str] = ["refine: initial attempt"]
        first = self.act(task)
        trace.extend(first.steps)
        verify_with_feedback = getattr(verifier, "verify_with_feedback", None)
        if verify_with_feedback is None:
            return self._with_steps(first, trace)
        last = first
        for i in range(max_iterations):
            result = verify_with_feedback(task, last)
            if result.passed:
                trace.append(f"refine: passed at iteration {i + 1}")
                return self._with_steps(last, trace)
            trace.append(f"refine: iter {i + 1} feedback: {result.feedback}")
            # Re-attempt. The noise parameter re-rolls so a different
            # outcome is possible on each attempt.
            last = self.act(task)
            trace.extend(last.steps)
        trace.append("refine: exhausted budget, returning last attempt")
        return self._with_steps(last, trace)

    @staticmethod
    def _with_steps(source: Trajectory, steps: list[str]) -> Trajectory:
        """Return a fresh Trajectory with the given steps (no mutation)."""
        return Trajectory(
            task_id=source.task_id,
            answer=source.answer,
            policy_version=source.policy_version,
            steps=list(steps),
            trajectory_id=source.trajectory_id,
        )
