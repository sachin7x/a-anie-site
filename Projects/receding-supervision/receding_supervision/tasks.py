"""Arithmetic task: the synthetic substrate for the implementation.

Why arithmetic: a closed-form exact answer exists, the grammar is finite and
small, the verifier is trivial (eval the expression), difficulty is
controllable, and the system can generate arbitrarily many novel instances
without ever touching a real model. Every L0–L3 claim in the report rests on
this being exact, deterministic, and reproducible.

The grammar is deliberately restricted to integers, +, -, *, parentheses,
and single-digit numbers. This avoids:
  * division (which has edge cases and float precision issues)
  * exponentiation (which can be slow or produce large numbers)
  * strings, names, or other eval-time hazards
"""
from __future__ import annotations

import ast
import hashlib
import json
import random
import re
from dataclasses import dataclass, field
from typing import Optional

from .core import Task


# Allowed tokens after sanitization. Anything else is rejected at generation.
_ALLOWED_RE = re.compile(r"^[0-9+\-*\s()]+$")
_MAX_INT = 10_000  # safety rail on eval to keep runtimes bounded


@dataclass(frozen=True)
class ArithmeticTask(Task):
    """A Task whose spec is an arithmetic expression string.

    The Task base class already has task_id, domain, metadata; we add
    `expected_answer` so the verifier and the policy can both ground
    against the same canonical value.
    """
    expected_answer: int = 0

    def __post_init__(self):
        # Validate at construction so bad tasks fail fast.
        spec = self.spec
        if not _ALLOWED_RE.match(spec):
            raise ValueError(f"Disallowed token in arithmetic spec: {spec!r}")
        # Dry-run the eval to confirm the spec is actually well-formed.
        try:
            val = _safe_eval(spec)
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"Arithmetic spec does not evaluate: {spec!r} ({e})") from e
        if abs(val) > _MAX_INT:
            raise ValueError(f"Arithmetic spec out of range: {spec!r} -> {val}")
        if self.expected_answer != 0 and self.expected_answer != val:
            raise ValueError(
                f"expected_answer {self.expected_answer} disagrees with eval {val}"
            )
        # If expected_answer is the default 0 but the eval produces something
        # else, raise. This catches the "forgot to set expected_answer" bug.
        if self.expected_answer == 0 and val != 0:
            raise ValueError(
                f"expected_answer unset (0) but spec evaluates to {val}; "
                "pass expected_answer=val explicitly"
            )


def render_expression(spec: str) -> str:
    """Render an arithmetic spec into a human-readable expression.

    Currently a no-op; kept as a separate function so display logic can
    evolve without touching task construction.
    """
    return spec


def _safe_eval(spec: str) -> int:
    """Evaluate an integer-only arithmetic expression safely using AST.

    Only allows: integers, +, -, *, parentheses. Rejects all other nodes.
    """
    if not _ALLOWED_RE.match(spec):
        raise ValueError(f"unsafe spec: {spec!r}")

    tree = ast.parse(spec, mode="eval")

    def _eval_node(node: ast.AST) -> int:
        match node:
            case ast.Expression(body=body):
                return _eval_node(body)
            case ast.BinOp(left=l, op=op, right=r):
                left_val = _eval_node(l)
                right_val = _eval_node(r)
                match op:
                    case ast.Add():
                        return left_val + right_val
                    case ast.Sub():
                        return left_val - right_val
                    case ast.Mult():
                        return left_val * right_val
                    case _:
                        raise ValueError(f"unsupported operator: {type(op).__name__}")
            case ast.UnaryOp(op=op, operand=o):
                val = _eval_node(o)
                match op:
                    case ast.UAdd():
                        return +val
                    case ast.USub():
                        return -val
                    case _:
                        raise ValueError(f"unsupported unary operator: {type(op).__name__}")
            case ast.Constant(value=int(v)):
                return v
            case ast.Constant():
                raise ValueError("only integer constants allowed")
            case _:
                raise ValueError(f"unsupported AST node: {type(node).__name__}")

    result = _eval_node(tree)
    if abs(result) > _MAX_INT:
        raise ValueError(f"result exceeds safety bound: {result}")
    return result


def arithmetic_task_from_spec(spec: str, *, metadata: Optional[dict] = None) -> ArithmeticTask:
    """Build an ArithmeticTask from a spec string.

    `metadata` is optional; callers can stash difficulty, novelty, parent
    task, etc. The expected answer is computed from the spec.
    """
    val = _safe_eval(spec)
    return ArithmeticTask(
        spec=spec,
        expected_answer=val,
        domain="arithmetic",
        metadata=dict(metadata or {}),
    )


# ---------------------------------------------------------------------------
# Grammar-based task generator
# ---------------------------------------------------------------------------

_OPS = ["+", "-", "*"]
_DIGITS = list("0123456789")


def _random_atom(rng: random.Random) -> str:
    """A number in [0, 9] as a string."""
    return rng.choice(_DIGITS)


def _random_term(rng: random.Random, depth: int = 0) -> str:
    """A term: number or parenthesized expression. Bounded depth."""
    if depth >= 2 or rng.random() < 0.4:
        return _random_atom(rng)
    inner = _random_expr(rng, depth + 1)
    return f"({inner})"


def _random_expr(rng: random.Random, depth: int = 0, length: int = 2) -> str:
    """An expression of `length` terms joined by operators."""
    if length <= 0:
        return _random_term(rng, depth)
    parts = [_random_term(rng, depth)]
    for _ in range(length - 1):
        op = rng.choice(_OPS)
        parts.append(op)
        parts.append(_random_term(rng, depth))
    return "".join(parts)


def generate_arithmetic_task(
    rng: random.Random,
    *,
    target_difficulty: float = 0.5,
    max_attempts: int = 50,
) -> ArithmeticTask:
    """Generate one task near a target difficulty in [0, 1].

    Difficulty is operationalized as: length of expression + depth, mapped
    to [0, 1] by clamping to a max. A difficulty of 0.0 means a single
    digit; 1.0 means a deep 5-term expression.
    """
    for _ in range(max_attempts):
        # length 1..5 maps roughly to difficulty 0..1
        length = max(1, min(5, round(target_difficulty * 4) + 1))
        depth = max(0, min(2, round(target_difficulty * 2)))
        spec = _random_expr(rng, depth=depth, length=length)
        try:
            task = arithmetic_task_from_spec(
                spec, metadata={"difficulty": target_difficulty, "length": length, "depth": depth}
            )
            return task
        except ValueError:
            continue
    # Fallback: trivially small but always-valid task.
    return arithmetic_task_from_spec("1+1", metadata={"difficulty": 0.0, "fallback": True})


def difficulty_of(task: ArithmeticTask) -> float:
    """Estimate difficulty in [0, 1] from a task's metadata (set by generator)."""
    md = task.metadata or {}
    if "difficulty" in md:
        try:
            return max(0.0, min(1.0, float(md["difficulty"])))
        except (TypeError, ValueError):
            return 0.5
    # Fallback heuristic: rough proxy from spec length.
    return min(1.0, max(0.0, (len(task.spec) - 1) / 20.0))


# ---------------------------------------------------------------------------
# Curated task bank (additive; Ficek et al., 2026, arXiv:2609.02849)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TestCase:
    """A single verifiable test case for a task.

    Pattern: arXiv:2609.02849 (Ficek et al., 2026) — test cases are the
    *reward signal* in verifiable RL. For arithmetic tasks the test
    collapses to (input, expected_output); for richer tasks (code, math,
    theorem proving) it can carry multi-line inputs and expected outputs.
    The shape is intentionally generic.
    """
    # `__test__ = False` tells pytest not to try collecting this class as
    # a test class. PytestCollectionWarning otherwise fires because the
    # class is named TestCase and has an __init__.
    __test__ = False
    inputs: tuple
    expected: object
    weight: float = 1.0


@dataclass(frozen=True)
class CuratedTask:
    """A versioned, test-cased task entry in a CuratedTaskBank.

    The (spec, test_cases, difficulty) triple is what the policy trains
    against; the (bank_id, version) pair is what makes the bank citable
    and reproducible across runs.
    """
    spec: str
    expected_answer: int
    test_cases: tuple = ()
    difficulty: float = 0.5
    bank_id: str = "arith-curated-v1"
    version: str = "1.0.0"
    task_id: str = ""
    metadata: dict = field(default_factory=dict)

    def __post_init__(self):
        if not self.task_id:
            # Derive a stable 32-bit integer from (spec, bank_id, version).
            # We use hashlib.blake2b (not Python's builtin hash()) because
            # hash() is process-randomized under PEP 456 unless
            # PYTHONHASHSEED is pinned. A cryptographic hash makes the
            # task_id stable across processes and Python versions — a
            # requirement for citation reproducibility ("trained on
            # arith-curated-v1@1.0.0, task curated-3a7f8b91").
            digest = hashlib.blake2b(
                f"{self.spec}|{self.bank_id}|{self.version}".encode("utf-8"),
                digest_size=4,
            ).digest()
            seed = int.from_bytes(digest, "big")
            object.__setattr__(self, "task_id", f"curated-{seed:08x}")

    def to_arithmetic_task(self) -> ArithmeticTask:
        return ArithmeticTask(
            spec=self.spec,
            expected_answer=self.expected_answer,
            domain="arithmetic",
            metadata={
                "difficulty": self.difficulty,
                "bank_id": self.bank_id,
                "version": self.version,
                "test_count": len(self.test_cases),
                **self.metadata,
            },
        )


class CuratedTaskBank:
    """A versioned bank of curated tasks with verified test cases.

    Pattern: arXiv:2609.02849 (Ficek et al., 2026). The bank can be
    pre-populated at module load (deterministic), generated on demand
    (for tests), or loaded from a JSON file. The bank_id + version make
    every experiment citable: "trained on arith-curated-v1@1.0.0".
    """

    def __init__(self, bank_id: str, version: str, tasks) -> None:
        if not tasks:
            raise ValueError("CuratedTaskBank requires at least one task")
        self.bank_id = bank_id
        self.version = version
        self._tasks = list(tasks)

    @classmethod
    def default_arithmetic(cls, *, n: int = 50, seed: int = 0) -> CuratedTaskBank:
        """Build the default arithmetic bank: difficulty-bucketed tasks.

        Distributed across 5 difficulty buckets (0.0, 0.25, 0.5, 0.75, 1.0)
        so curriculum sampling can probe each level.
        """
        rng = random.Random(seed)
        buckets = [0.0, 0.25, 0.5, 0.75, 1.0]
        per_bucket = max(1, n // len(buckets))
        tasks = []
        for diff in buckets:
            for _ in range(per_bucket):
                task = generate_arithmetic_task(rng, target_difficulty=diff)
                test = TestCase(inputs=("expr",), expected=task.expected_answer)
                tasks.append(
                    CuratedTask(
                        spec=task.spec,
                        expected_answer=task.expected_answer,
                        test_cases=(test,),
                        difficulty=diff,
                        metadata={"generated_by": "default_arithmetic"},
                    )
                )
        return cls(bank_id="arith-curated-v1", version="1.0.0", tasks=tasks)

    @classmethod
    def from_json(cls, path) -> CuratedTaskBank:
        from pathlib import Path
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        tasks = [
            CuratedTask(
                spec=t["spec"],
                expected_answer=t["expected_answer"],
                test_cases=tuple(
                    TestCase(
                        inputs=tuple(tc["inputs"]),
                        expected=tc["expected"],
                        weight=tc.get("weight", 1.0),
                    )
                    for tc in t.get("test_cases", [])
                ),
                difficulty=t.get("difficulty", 0.5),
                bank_id=t.get("bank_id", "loaded"),
                version=t.get("version", "1.0.0"),
                metadata=t.get("metadata", {}),
            )
            for t in data["tasks"]
        ]
        return cls(bank_id=data["bank_id"], version=data["version"], tasks=tasks)

    def to_json(self, path) -> None:
        from pathlib import Path
        data = {
            "bank_id": self.bank_id,
            "version": self.version,
            "tasks": [
                {
                    "spec": t.spec,
                    "expected_answer": t.expected_answer,
                    "difficulty": t.difficulty,
                    "bank_id": t.bank_id,
                    "version": t.version,
                    "test_cases": [
                        {"inputs": list(tc.inputs), "expected": tc.expected, "weight": tc.weight}
                        for tc in t.test_cases
                    ],
                    "metadata": dict(t.metadata),
                }
                for t in self._tasks
            ],
        }
        Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")

    def __len__(self) -> int:
        return len(self._tasks)

    def __iter__(self):
        return iter(self._tasks)

    def sample(self, n: int, difficulty=None, seed: int = 0) -> list:
        if n <= 0:
            return []
        rng = random.Random(seed)
        pool = self._tasks
        if difficulty is not None:
            pool = [t for t in pool if abs(t.difficulty - difficulty) < 1e-6]
        if not pool:
            return []
        return [pool[rng.randrange(len(pool))] for _ in range(min(n, len(pool)))]

    def test_cases(self, task_id: str) -> list:
        for t in self._tasks:
            if t.task_id == task_id:
                return list(t.test_cases)
        return []
