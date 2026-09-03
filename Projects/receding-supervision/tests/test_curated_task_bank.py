"""Tests for CuratedTaskBank and TestCase (Ficek et al., 2026 pattern)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from receding_supervision import (
    ArithmeticTask,
    CuratedTask,
    CuratedTaskBank,
    TestCase,
)


class TestTestCase:
    def test_basic_construction(self):
        tc = TestCase(inputs=("x", 1), expected=42)
        assert tc.inputs == ("x", 1)
        assert tc.expected == 42
        assert tc.weight == 1.0

    def test_weight_override(self):
        tc = TestCase(inputs=(), expected=None, weight=0.5)
        assert tc.weight == 0.5


class TestCuratedTask:
    def test_to_arithmetic_task_preserves_spec(self):
        ct = CuratedTask(spec="3+4", expected_answer=7, test_cases=(TestCase(inputs=(), expected=7),))
        at = ct.to_arithmetic_task()
        assert at.spec == "3+4"
        assert at.expected_answer == 7
        assert at.metadata["bank_id"] == "arith-curated-v1"
        assert at.metadata["test_count"] == 1

    def test_task_id_is_unique(self):
        a = CuratedTask(spec="1+1", expected_answer=2)
        b = CuratedTask(spec="2+2", expected_answer=4)
        assert a.task_id != b.task_id


class TestCuratedTaskBank:
    def test_default_arithmetic_has_bucketed_difficulty(self):
        bank = CuratedTaskBank.default_arithmetic(n=50, seed=0)
        assert len(bank) == 50
        assert bank.bank_id == "arith-curated-v1"
        difficulties = {t.difficulty for t in bank}
        assert difficulties == {0.0, 0.25, 0.5, 0.75, 1.0}

    def test_default_arithmetic_seeded_reproducible(self):
        a = CuratedTaskBank.default_arithmetic(n=20, seed=42)
        b = CuratedTaskBank.default_arithmetic(n=20, seed=42)
        assert [t.spec for t in a] == [t.spec for t in b]

    def test_default_arithmetic_seeds_differ_gives_different_banks(self):
        a = CuratedTaskBank.default_arithmetic(n=20, seed=1)
        b = CuratedTaskBank.default_arithmetic(n=20, seed=2)
        assert [t.spec for t in a] != [t.spec for t in b]

    def test_empty_bank_rejected(self):
        with pytest.raises(ValueError):
            CuratedTaskBank(bank_id="empty", version="0.0.1", tasks=[])

    def test_sample_respects_difficulty(self):
        bank = CuratedTaskBank.default_arithmetic(n=50, seed=0)
        easy = bank.sample(5, difficulty=0.0, seed=99)
        assert len(easy) == 5
        assert all(t.difficulty == 0.0 for t in easy)

    def test_sample_unknown_difficulty_returns_empty(self):
        bank = CuratedTaskBank.default_arithmetic(n=10, seed=0)
        result = bank.sample(5, difficulty=0.99)
        assert result == []

    def test_sample_n_larger_than_pool(self):
        bank = CuratedTaskBank.default_arithmetic(n=10, seed=0)
        result = bank.sample(100, seed=0)
        assert len(result) == 10  # capped at pool size

    def test_sample_n_zero(self):
        bank = CuratedTaskBank.default_arithmetic(n=10, seed=0)
        assert bank.sample(0) == []

    def test_sample_negative_n(self):
        bank = CuratedTaskBank.default_arithmetic(n=10, seed=0)
        assert bank.sample(-1) == []

    def test_json_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "bank.json"
            original = CuratedTaskBank.default_arithmetic(n=20, seed=0)
            original.to_json(path)
            loaded = CuratedTaskBank.from_json(path)
            assert loaded.bank_id == original.bank_id
            assert loaded.version == original.version
            assert len(loaded) == len(original)
            assert [t.spec for t in loaded] == [t.spec for t in original]

    def test_test_cases_lookup(self):
        bank = CuratedTaskBank.default_arithmetic(n=10, seed=0)
        first = next(iter(bank))
        cases = bank.test_cases(first.task_id)
        assert len(cases) >= 1
        assert cases[0].expected == first.expected_answer

    def test_test_cases_unknown_id(self):
        bank = CuratedTaskBank.default_arithmetic(n=10, seed=0)
        assert bank.test_cases("nonexistent-id") == []

    def test_iteration(self):
        bank = CuratedTaskBank.default_arithmetic(n=5, seed=0)
        count = sum(1 for _ in bank)
        assert count == 5
