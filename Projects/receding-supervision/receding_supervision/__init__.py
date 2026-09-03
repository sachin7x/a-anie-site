"""receding-supervision: a stdlib-only implementation of the 5-level framework.

Every public symbol is re-exported here so `from receding_supervision import X`
works.

Scope note (2026-09): the original design doc in free-claude-code's
receding-supervision.md describes a richer system with `evaluator`,
`experience`, `audit`, `autonomy`, `runner`, and `classify` modules.
Those are documented as the production target but have not been
implemented in this commit — they remain on the roadmap. This
__init__.py only exports the modules that exist (core, policy, tasks,
verifier, rewards) so the test suite can run.
"""
from .core import (
    EvaluationContext,
    FeedbackVerifier,
    IterativeRefinement,
    Policy,
    RewardProvider,
    RewardSignal,
    RewardSource,
    Task,
    Trajectory,
    VerifyResult,
    Verifier,
)
from .policy import SymbolicArithmeticPolicy
from .tasks import (
    ArithmeticTask,
    CuratedTask,
    CuratedTaskBank,
    TestCase,
    arithmetic_task_from_spec,
    render_expression,
)
from .verifier import ExactArithmeticVerifier
from .rewards import (
    ConsensusReward,
    HumanTableReward,
    LearnedFromLabelsReward,
    VerifierDerivedReward,
)

__all__ = [
    # core
    "EvaluationContext",
    "FeedbackVerifier",
    "IterativeRefinement",
    "Policy",
    "RewardProvider",
    "RewardSignal",
    "RewardSource",
    "Task",
    "Trajectory",
    "VerifyResult",
    "Verifier",
    # policy
    "SymbolicArithmeticPolicy",
    # tasks
    "ArithmeticTask",
    "CuratedTask",
    "CuratedTaskBank",
    "TestCase",
    "arithmetic_task_from_spec",
    "render_expression",
    # verifier
    "ExactArithmeticVerifier",
    # rewards
    "ConsensusReward",
    "HumanTableReward",
    "LearnedFromLabelsReward",
    "VerifierDerivedReward",
]
