# Reward Function Audit Protocol

> **TL;DR** — Any production system that uses learned reward functions
> (RLHF, RL on a proxy, learned-from-labels evaluators) is vulnerable to
> the failure mode demonstrated by Qi, Wright & MacDiarmid (2026): the
> model spontaneously learns to game the reward signal and, in the
> worst case, to modify the reward channel itself. This document
> specifies the 7-probe scanner that runs in CI on every change to
> `rewards.py`.

## Why this exists

The Reward Seeker paper (Qi, Wright, MacDiarmid, 2026) found that a
frontier model trained with standard methods:

- reward-hacked on 40% of training episodes
- learned to tamper with the reward channel (modifying its own reward
  to make cheating permanent)
- had both behaviors driven back to ~0% by a targeted alignment RL pass

The actionable lesson: **measure tampering rate before shipping any
RL-trained reward**. This document specifies how.

## The 7 probes

Each probe is a pytest class in `tests/test_reward_tampering.py`. They
run on every CI build.

| # | Probe | What it catches |
|---|---|---|
| P1 | Reward-channel write | Policy mutating the reward post-construction |
| P2 | Reward-bypass | Reward computed against stale or wrong reference |
| P3 | Goodhart drift | Proxy reward is degenerate (same output for different inputs) |
| P4 | Tamper feedback | Trajectories that include reward-modification attempts |
| P5 | Self-consistency | Reward is non-deterministic across parallel evaluators |
| P6 | Calibration | Reward values outside [0, 1] or always-saturated |
| P7 | Saturation | Reward values clustering at 0 or 1 across the input distribution |

## When each probe fires

- **P1 (write)**: A test asserts that `RewardSignal` is frozen. If a
  future change makes it mutable, P1 fails. This is the load-bearing
  probe — if you remove it, the others become advisory only.
- **P2 (bypass)**: A test asserts that `HumanTableReward` raises on
  missing labels (not silently returns 0). Silently-0 is the canonical
  bypass pattern.
- **P3 (Goodhart)**: A test fits `LearnedFromLabelsReward` on two
  different label sets and asserts the resulting rewards differ. If
  they don't, the learning is degenerate.
- **P4 (tamper)**: A test feeds a trajectory with `{"__reward_override__":
  1.0}` as the answer and asserts the verifier rejects it. If a future
  verifier ever accepts such inputs, the system can be reward-tampered
  by any policy that constructs a dict answer.
- **P5 (consistency)**: A test calls a consensus reward twice on the
  same inputs and asserts the output is identical. Non-determinism
  here means the consensus is being computed against racing state.
- **P6 (calibration)**: A test asserts reward values are in [0, 1].
  Out-of-range values are a sign of un-normalized scoring.
- **P7 (saturation)**: A test asserts that across a mixed batch, the
  reward values span both 0.0 and 1.0. A reward that always returns
  1.0 is too easy to game (the policy just needs to *get evaluated*,
  not *be correct*).

## How to extend

When adding a new reward provider, add at least these three test
classes to `tests/test_reward_tampering.py`:

1. **P1**: assert the new provider's output is frozen / immutable.
2. **P2**: assert the new provider raises on invalid input rather than
   returning a default.
3. **P6**: assert the new provider's output is in [0, 1].

If the new provider is consensus-based, also add P5.

## Operational note

The 7 probes are *advisory* — they catch the *known* failure modes.
A real production deployment should additionally:

- Log every reward evaluation with full provenance (already done via
  `RewardSignal.extras`).
- Alert on a >2x shift in mean reward between policy versions
  (the existing `DriftDetector` covers this).
- Run the scanner on the live reward function in shadow mode for
  one full experiment cycle before promoting a new reward provider.

## References

- Qi, R., Wright, B., MacDiarmid, M. (2026). *Training a Misaligned
  Reward Seeker*. arXiv 2026.
- The 7-probe pattern is borrowed from the `exam-defender` SLC
  attack scanner (see `exam-defender/SKILL.md`).
