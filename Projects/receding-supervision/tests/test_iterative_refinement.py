"""Tests for IterativeRefinement + VerifyResult (Ficek et al., 2026 pattern)."""

from __future__ import annotations

import pytest

from receding_supervision import (
    ArithmeticTask,
    ExactArithmeticVerifier,
    SymbolicArithmeticPolicy,
    VerifyResult,
    arithmetic_task_from_spec,
)


def _build_pair(noise: float = 0.5, seed: int = 0):
    return (
        arithmetic_task_from_spec("6+7"),
        SymbolicArithmeticPolicy(noise=noise, seed=seed),
        ExactArithmeticVerifier(),
    )


class TestVerifyResult:
    def test_passed_result(self):
        r = VerifyResult(passed=True, feedback="correct", info={"v": "v1"})
        assert r.passed is True
        assert r.feedback == "correct"
        assert r.failing_inputs == ()

    def test_failed_result_with_inputs(self):
        r = VerifyResult(
            passed=False,
            feedback="wrong",
            failing_inputs=(("a", 1), ("b", 2)),
            info={},
        )
        assert r.passed is False
        assert len(r.failing_inputs) == 2


class TestVerifyWithFeedback:
    def test_passing_trajectory_feedback(self):
        task = arithmetic_task_from_spec("2+2")
        policy = SymbolicArithmeticPolicy(noise=0.0)
        verifier = ExactArithmeticVerifier()
        traj = policy.act(task)
        result = verifier.verify_with_feedback(task, traj)
        assert result.passed is True
        assert result.feedback == "correct"

    def test_failing_trajectory_feedback(self):
        task = arithmetic_task_from_spec("2+2")
        policy = SymbolicArithmeticPolicy(noise=1.0, seed=1)  # always wrong
        verifier = ExactArithmeticVerifier()
        traj = policy.act(task)
        result = verifier.verify_with_feedback(task, traj)
        assert result.passed is False
        assert "verifier said" in result.feedback

    def test_non_arithmetic_task_rejected(self):
        from receding_supervision.core import Task, Trajectory

        task = Task(spec="not-arithmetic", domain="other")
        traj = Trajectory(task_id=task.task_id, answer=42, policy_version="v1")
        verifier = ExactArithmeticVerifier()
        result = verifier.verify_with_feedback(task, traj)
        assert result.passed is False
        assert "not ArithmeticTask" in result.feedback


class TestRefine:
    def test_refine_with_noisy_policy_eventually_passes(self):
        task, policy, verifier = _build_pair(noise=0.5, seed=7)
        # noise=0.5 → each attempt is independent; over 10 iterations
        # the chance of all failing is (0.5)^10 = ~0.001, effectively zero.
        traj = policy.refine(task, verifier, max_iterations=10)
        assert traj.answer == 13
        # Step log should contain at least one "refine:" line.
        assert any(s.startswith("refine:") for s in traj.steps)

    def test_refine_zero_iterations_returns_initial(self):
        task, policy, verifier = _build_pair(noise=1.0, seed=1)
        traj = policy.refine(task, verifier, max_iterations=0)
        assert traj.answer != 13  # noise=1.0 always wrong
        assert "refine: initial attempt" in traj.steps

    def test_refine_audit_trail_present(self):
        task, policy, verifier = _build_pair(noise=0.3, seed=3)
        traj = policy.refine(task, verifier, max_iterations=5)
        # Every refinement must log at least the initial attempt.
        assert traj.steps[0] == "refine: initial attempt"

    def test_refine_falls_back_gracefully_without_feedback(self):
        from receding_supervision.core import Task, Trajectory

        class NoFeedbackVerifier:
            """A verifier that has only the legacy verify() — no feedback."""

            def verify(self, task: Task, trajectory: Trajectory) -> tuple[bool, float, dict]:
                return False, 0.0, {"reason": "test"}

        task = arithmetic_task_from_spec("1+1")
        policy = SymbolicArithmeticPolicy(noise=0.0)
        # Passing a Verifier (not FeedbackVerifier) is supported:
        # refine() detects the missing verify_with_feedback and returns
        # the initial trajectory unchanged. No cast needed because
        # NoFeedbackVerifier satisfies the Verifier protocol.
        traj = policy.refine(
            task,
            NoFeedbackVerifier(),
            max_iterations=3,
        )
        assert traj.answer == 2

    def test_refine_records_pass_at_iteration(self):
        task, policy, verifier = _build_pair(noise=0.0)  # always right on first try
        traj = policy.refine(task, verifier, max_iterations=3)
        assert any("passed at iteration" in s for s in traj.steps)
