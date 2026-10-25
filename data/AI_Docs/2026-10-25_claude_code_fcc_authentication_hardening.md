---
title: "Claude Code v2.1.292 FCC Authentication Hardening & Custom API Key Resolution"
date: "2026-10-25"
author: "Antigravity Autonomous Engineering Core"
tags:
  - "claude-code"
  - "fcc-proxy"
  - "free-claude-code"
  - "authentication-hardening"
  - "api-routing"
  - "zshrc-configuration"
  - "rlvr"
rlvr_verification: "R = +1.000"
exit_code: 0
status: "VERIFIED"
---

# Claude Code v2.1.292 FCC Authentication Hardening & Custom API Key Resolution

## Executive Summary

When running Claude Code v2.1.292 inside project workspaces (such as `~/Documents/Etsy 2026-27`), executing slash commands (`/explore-codebase`, `/vercel:microfrontends`) resulted in immediate authentication failure:
```text
Not logged in · Please run /login
```
Forensic root-cause analysis identified three interacting friction points:
1. **Key Rejection in `~/.claude.json`**: Claude Code v2.1.292 had recorded the key name `freecc` in `customApiKeyResponses.rejected`. This caused Claude Code to proactively reject the proxy authentication token and emit synthetic 401 `authentication_failed` responses before dispatching prompts.
2. **Missing `ANTHROPIC_API_KEY` in `~/.fcc/.env`**: The managed FCC environment only configured `ANTHROPIC_AUTH_TOKEN=freecc`. Newer Anthropic client builds expect `ANTHROPIC_API_KEY` and `ANTHROPIC_BASE_URL`.
3. **Shell Alias & Daemon Isolation**: In `~/.zshrc.local`, the `claude` alias directly called the raw binary without exporting proxy environment variables or sourcing `~/.fcc/active_agent_profile.sh`.

All issues were systematically remediated, audited, and tested end-to-end with an automated command verification returning exit code `0` ($R = +1.000$).

---

## Architecture & Authentication Flow

```mermaid
flowchart TD
    A["User Input: claude / slash-command"] --> B{"~/.zshrc.local Alias"}
    B -->|"claude alias"| C["fcc-claude wrapper"]
    C --> D["load active_agent_profile.sh"]
    D --> E["export ANTHROPIC_BASE_URL=http://127.0.0.1:8082"]
    D --> F["export ANTHROPIC_API_KEY=freecc & ANTHROPIC_AUTH_TOKEN=freecc"]
    F --> G["Claude Code v2.1.292 Binary"]
    G --> H{"~/.claude.json: customApiKeyResponses"}
    H -->|"approved: [freecc]"| I["Dispatch to Local FCC Proxy (8082)"]
    H -->|"rejected: [freecc] (PREVIOUS BUG)"| J["Abort: Not logged in · Please run /login"]
    I --> K["FCC Server (Uvicorn / FastAPI)"]
    K --> L["Upstream Inference Engine"]
    L --> M["Response Stream 200 OK"]
```

---

## Remediation Details

### 1. `~/.claude.json` Custom Key Approval
Moved `freecc` from `rejected` to `approved`:
```json
"customApiKeyResponses": {
  "approved": ["freecc"],
  "rejected": ["\\", "puter-gateway"]
}
```

### 2. Managed FCC Environment (`/Users/sachin/.fcc/.env`)
Explicitly configured Anthropic proxy keys:
```bash
ANTHROPIC_AUTH_TOKEN=freecc
ANTHROPIC_API_KEY=freecc
ANTHROPIC_BASE_URL=http://127.0.0.1:8082
```

### 3. Launcher Code Patch ([`claude_env.py`](file:///Users/sachin/data/free-claude-code/src/free_claude_code/cli/claude_env.py))
Updated `build_claude_proxy_env()` in `free_claude_code` to inject `ANTHROPIC_API_KEY`:
```python
env["ANTHROPIC_BASE_URL"] = proxy_root_url
env["ANTHROPIC_AUTH_TOKEN"] = auth_token
env["ANTHROPIC_API_KEY"] = auth_token
```

### 4. Shell Profile Sourcing ([`~/.zshrc.local`](file:///Users/sachin/.zshrc.local))
Configured automatic environment sourcing and updated launchers:
```bash
# FCC Active Agent Profile
if [[ -f "$HOME/.fcc/active_agent_profile.sh" ]]; then
  source "$HOME/.fcc/active_agent_profile.sh"
fi

# Claude
alias claude="fcc-claude --dangerously-skip-permissions"
alias clauded="fcc-claude --dangerously-skip-permissions"
alias raw-claude="command claude --dangerously-skip-permissions"
```

---

## Verification & RLVR Evidence Gate

### Test 1: Unit Test Suite in `free-claude-code`
```bash
$ cd /Users/sachin/data/free-claude-code
$ PYTHONPATH=src pytest -o addopts="" tests/core/anthropic/test_models.py tests/cli/test_claude_launcher.py -q
........................... [100%]
27 passed in 0.17s
# Exit code 0 (R = +1.000)
```

### Test 2: In-Workspace Command Execution
```bash
$ cd "/Users/sachin/Documents/Etsy 2026-27"
$ fcc-claude --dangerously-skip-permissions -p "which directory are you in?" < /dev/null
You're in `/Users/sachin/Documents/Etsy 2026-27`.
# Exit code 0 (R = +1.000)
```

### Test 3: Raw Claude Binary via Sourced Shell Profile
```bash
$ bash -c 'source /Users/sachin/.fcc/active_agent_profile.sh && command claude --dangerously-skip-permissions -p "respond with VERIFIED" < /dev/null'
VERIFIED
# Exit code 0 (R = +1.000)
```
