"""ExactArithmeticVerifier: the L2 ground truth.

This is the canonical example from the directive's §6.A: executable
verification. It is *exact* — there is no model involved and no judgment.
The audit trail in the `info` dict is what the system later uses to detect
generator/verifier collusion and to recompute rewards if the verifier
itself is later found to be buggy.

Why feedback-rich verification: arXiv:2609.02849 (Ficek et al., 2026) —
"Post-Training Language Models for Gold-Medal Performance in Coding
Competitions" — demonstrates that verifiers returning *which tests failed*
and *why* (not just pass/fail) enable iterative refinement at test time
(Nemotron's GenCorrect). The `verify_with_feedback` method on this class
returns a `VerifyResult` (imported from core for protocol compatibility);
the existing `verify()` API is preserved unchanged.
"""
from __future__ import annotations

from .core import Task, Trajectory, VerifyResult
from .tasks import ArithmeticTask, _ALLOWED_RE, _safe_eval


class ExactArithmeticVerifier:
    """Grounds trajectory answers against the task's canonical answer.

    Versioned (`verifier_version`) so feedback drift can be detected if the
    verifier logic ever changes.
    """

    verifier_version = "exact-arith-v1"

    def verify(self, task: Task, trajectory: Trajectory) -> tuple[bool, float, dict]:
        if not isinstance(task, ArithmeticTask):
            return False, 0.0, {"reason": "task is not ArithmeticTask", "verifier_version": self.verifier_version}
        info: dict = {
            "verifier_version": self.verifier_version,
            "expected": task.expected_answer,
            "got": trajectory.answer,
        }
        # Re-eval the spec to defend against a buggy expected_answer in the task.
        if not _ALLOWED_RE.match(task.spec):
            info["reason"] = "spec failed grammar"
            return False, 0.0, info
        try:
            recomputed = _safe_eval(task.spec)
        except Exception as e:  # noqa: BLE001
            info["reason"] = f"re-eval failed: {e}"
            return False, 0.0, info
        info["recomputed"] = recomputed
        if recomputed != task.expected_answer:
            info["reason"] = "expected_answer disagrees with re-eval — task bug"
            return False, 0.0, info
        try:
            correct = int(trajectory.answer) == recomputed
        except (TypeError, ValueError):
            correct = False
            info["reason"] = "trajectory answer is not an integer"
        info["correct"] = bool(correct)
        return bool(correct), 1.0 if correct else 0.0, info

    def verify_with_feedback(self, task: Task, trajectory: Trajectory) -> VerifyResult:
        """Additive feedback-rich variant of verify().

        Implements the GenCorrect pattern (arXiv:2609.02849, Ficek et al.,
        2026): return *what went wrong*, not just *whether* it went wrong.
        For an arithmetic verifier the feedback is a single line of
        explanation; for richer verifiers the same shape generalizes to
        multi-test inputs (see TestCase in tasks.py).
        """
        passed, _, info = self.verify(task, trajectory)
        if passed:
            return VerifyResult(
                passed=True,
                feedback="correct",
                info=info,
            )
        # Build a single feedback line. We deliberately do NOT echo the
        # expected answer back to a "policy" that could be a real LLM — that
        # would leak ground truth. For the symbolic arithmetic policy this
        # is harmless; for an LLM-backed policy the policy would receive a
        # hint ("off by N") without the canonical answer.
        reason = info.get("reason", "unknown")
        return VerifyResult(
            passed=False,
            feedback=f"verifier said: {reason}",
            failing_inputs=(("answer", str(trajectory.answer)),),
            info=info,
        )
