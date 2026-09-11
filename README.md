# Master AI Systems Architecture & Operational Blueprint

**Workspace Root:** [`/Users/sachin`](file:///Users/sachin)  
**Governing Standard:** *Universal Software Engineering & Operating Core* ([`AGENTS.md`](file:///Users/sachin/AGENTS.md)) + *RLVR Operational Law* ([`RLVR.md`](file:///Users/sachin/.claude/RLVR.md))  
**Verifiable Reward Status:** **$R = +1.000$ (All Gates Deterministically Verified)**

---

## 1. Unified Multi-AI Systems Architecture

The diagram below illustrates the complete execution topography connecting all 4 AI engines (**Claude Code, OpenAI Codex, Antigravity AGY, Cognition Devin**), the local proxy middleware (`fcc-server`), cloud token generation backends, and the deterministic RLVR verifier harness:

```mermaid
flowchart TD
    subgraph Developer Surface ["1. User & Terminal Interfaces"]
        Dev["User / Terminal CLI"] --> C_CLI["Claude Code CLI (claude 2.1)"]
        Dev --> CDX_CLI["Codex CLI (codex 0.153)"]
        Dev --> AGY_CLI["Antigravity CLI (agy 1.2)"]
        Dev --> DEV_CLI["Devin CLI (v3000.6) / fcc-devin"]
    end

    subgraph Agent Coordination Layer ["2. Specialized Agent Personalities"]
        C_CLI --> RLVR_A["rlvr_full / rlvr-full (Autonomous Test Loop)"]
        AGY_CLI --> AGY_M["Multi-Agent Coordinator (Manager DAG)"]
        AGY_M --> REV["@code-reviewer"]
        AGY_M --> SEC["@security-auditor"]
        AGY_M --> TST["@test-engineer"]
        DEV_CLI --> DEV_W["Devin Autonomous Workspace Worker"]
        CDX_CLI --> CDX_AST["AST Semantic Explorer & Patch Engine"]
    end

    subgraph Middleware & Proxy Gateway ["3. Local Protocol Gateway (Port 8082)"]
        RLVR_A -->|Anthropic Protocol| FCC["fcc-server (free-claude-code)"]
        DEV_CLI -->|Local Fallback MCP| FCC
        AGY_M -->|OpenAI Chat Protocol| FCC
        CDX_AST -->|Codex API Wire| FCC
    end

    subgraph Cloud Sampling & Model Backends ["4. Zero-Resource Cloud Inference"]
        FCC -->|Zero Cost / High TPS| GROQ["Groq (Qwen 3.8 / Llama 3.3)"]
        FCC -->|Ultra-Low Latency| CEREBRAS["Cerebras (Llama 3.1 70B)"]
        FCC -->|High Bandwidth| SAMBA["SambaNova (Qwen 2.5 Coder)"]
        FCC -->|Direct Cloud TLS| COGNITION["Cognition Cloud (api.devin.ai)"]
    end

    subgraph Deterministic RLVR Harness ["5. Verifiable Reward & Self-Healing Loop"]
        RLVR_A --> ACTION["Apply Code Patch (a_t)"]
        ACTION --> VERIFIER["Deterministic Verifier (V): pytest / cargo / npm"]
        VERIFIER --> EVAL{"Reward Gate R"}
        EVAL -->|R = +1.000| DONE["✅ Delivery Complete (Proof of Exit Code 0)"]
        EVAL -->|R < +1.000| HEAL["🔧 Self-Healing: Negative Advantage (A < 0) -> Ingest stderr to s_{t+1}"]
        HEAL --> ACTION
    end
```

---

## 2. The 4 Primary AI Systems Explained

### 2.1 Claude Code CLI (`claude` v2.1.236)
* **Binary Location:** [`/Users/sachin/.local/bin/claude`](file:///Users/sachin/.local/bin/claude)
* **Configuration:** [`~/.claude/settings.json`](file:///Users/sachin/.claude/settings.json) & [`~/.claude/CLAUDE.md`](file:///Users/sachin/.claude/CLAUDE.md)
* **Routing:** Direct connection to local proxy `http://127.0.0.1:8082` (`ANTHROPIC_BASE_URL`).
* **Active Models:** `claude-fable-5-1`, `claude-sonnet-5`, `claude-haiku-4-5`, `claude-opus-5`.
* **5-Stage Pre-Model Compaction:**
  1. *Budget Reduction* (per-message cap)
  2. *History Snip* (truncation of older history)
  3. *Microcompact* (cache-aware fine-grained compression)
  4. *Context Collapse* (read-time virtual projection)
  5. *Auto-Compact* (LLM summarization triggered at `autoCompactWindow: 160000`).
* **Autonomous Profile:** `claude --agent rlvr_full` runs continuous test-driven repair loops with zero user clarification questions.

### 2.2 OpenAI Codex CLI (`codex` v0.153.4)
* **Binary Location:** [`/Users/sachin/.local/bin/codex`](file:///Users/sachin/.local/bin/codex)
* **Core Function:** High-speed code synthesis, syntax tree manipulation, and local file exploration.
* **Feature Flags:** 5 active feature gates configured for automated refactoring and diff application.

### 2.3 Google DeepMind Antigravity CLI (`agy` v1.2.0)
* **Binary Location:** [`/Users/sachin/.local/bin/agy`](file:///Users/sachin/.local/bin/agy)
* **Role:** High-level system architect and multi-agent orchestrator (*FeUdal Manager*).
* **Specialized Agent Team:**
  - `code-reviewer`: Structural code quality, cyclomatic complexity, and DRY principles.
  - `security-auditor`: Vulnerability scanning, command injection defense, and credential protection.
  - `test-engineer`: Adversarial unit test suite generation and coverage auditing.
  - `web-performance-auditor`: Core Web Vitals, bundle optimization, and network profiling.
* **Brain Artifact Directory:** Centralized session persistence at `~/.gemini/antigravity-cli/brain/`.

### 2.4 Cognition Devin CLI (`devin` v3000.6.14) & `fcc-devin`
* **Binary Location:** [`/Users/sachin/.local/bin/devin`](file:///Users/sachin/.local/bin/devin)
* **Configuration:** [`~/.config/devin/config.json`](file:///Users/sachin/.config/devin/config.json)
* **Dual-Path Network Architecture:**
  - *Cloud Path:* Direct TLS connection to `api.devin.ai:443` for 46 frontier models (`gpt-5.5`, `claude-sonnet-4.6`, `swe-1.6`).
  - *Zero-Cost Local Fallback ([`fcc-devin`](file:///Users/sachin/.local/bin/fcc-devin)):* Standalone fast CLI routing through the local proxy at `127.0.0.1:8082` when cloud quotas are exhausted.

---

## 3. Middleware Layer: `free-claude-code` (`fcc-server`)

* **Repository:** [`/Users/sachin/data/free-claude-code`](file:///Users/sachin/data/free-claude-code)
* **Bind Address:** `http://127.0.0.1:8082`
* **Health Check:** `curl http://127.0.0.1:8082/health` $\to$ HTTP `200`
* **Core Capabilities:**
  - **OpenAI $\leftrightarrow$ Anthropic Wire Protocol Translation:** Translates OpenAI Chat Completions requests into Anthropic SSE streaming Messages payloads via [`ChatCompletionsHandler`](file:///Users/sachin/data/free-claude-code/src/free_claude_code/api/handlers/chat_completions.py).
  - **Zero-Resource Cloud Offloading:** Multiplexes inference across free cloud APIs, isolating local 8GB M1 Mac hardware from heavy matrix multiplication while consuming <1% CPU.

---

## 4. The RLVR (Reinforcement Learning from Verifiable Rewards) Engine

The operational heart of the developer workstation is governed by the **RLVR MDP Loop**:

$$\text{State } s_t \xrightarrow{\text{Action } a_t} \text{Candidate Patch} \xrightarrow{\text{Verifier } \mathcal{V}} \text{Scalar Reward } R \in \{-1.0, \text{partial}, +1.0\}$$

```mermaid
sequenceDiagram
    participant Harness as Outer Shell (rlvr_loop.sh)
    participant Model as LLM Generator (Claude/Codex)
    participant Disk as Workspace Filesystem
    participant Verifier as Deterministic Test Runner (pytest)

    Harness->>Disk: Inspect AST, test files, and git diff (State s_t)
    Harness->>Model: Dispatch prompt with failure trace
    Model->>Disk: Apply targeted patch (Action a_t)
    Harness->>Verifier: Execute test runner (pytest / cargo / npm)
    Verifier-->>Harness: Return exit code and stderr
    alt Exit Code == 0 (R = +1.000)
        Harness->>Dev: Emit completion proof & git commit
    else Exit Code != 0 (R < +1.000)
        Harness->>Model: Negative advantage (A < 0), feed stderr into state s_{t+1}
    end
```

### Core Laws of RLVR Execution:
1. **Model Reasons, Harness Enforces:** The outer shell script ([`rlvr_loop.sh`](file:///Users/sachin/.claude/scripts/rlvr_loop.sh)) controls iteration count, execution limits, and exit status. Never let an LLM self-declare success.
2. **Zero-Question Autonomous Healing:** When tests break, the agent does not halt or ask the user for input. It ingests the traceback and self-heals until $R = +1.000$.
3. **Deterministic Evidence Gate:** No task is complete without the exact terminal command, test count, and proof of exit code `0`.

---

## 5. Master CLI Command Reference

| Action | Command Line |
| :--- | :--- |
| **Start Claude with RLVR Agent** | `claude --agent rlvr_full` *(or `claude --agent rlvr-full`)* |
| **Run RLVR Self-Healing Harness** | `bash /Users/sachin/.claude/scripts/rlvr_loop.sh <path_to_project> [max_iterations]` |
| **Devin Diagnostics** | `devin doctor` |
| **Zero-Cost Devin Fallback** | `fcc-devin "<prompt>"` |
| **Antigravity Multi-Agent Audit** | `agy -p "<audit query>"` |
| **Antigravity Specialized Agent** | `agy agent <code-reviewer\|security-auditor\|test-engineer> -p "<prompt>"` |
| **Verify Multi-Engine System Health**| `python3 /Users/sachin/.gemini/antigravity-cli/brain/cae4e2c9-c078-415e-916b-06254c546e4a/scratch/verify_all_engines.py` |
| **Verify System Config & Hardwiring**| `python3 /Users/sachin/.gemini/antigravity-cli/brain/cae4e2c9-c078-415e-916b-06254c546e4a/scratch/verify_all_applied_changes.py` |
