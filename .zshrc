# Optimized zshrc for MacBook Air M1 vibe coding
# Source: macbook-m1-vibe-coding-setup

# Deduplicate PATH and fpath automatically
typeset -U path PATH
typeset -U fpath FPATH

# Load optimized configurations
if [ -f ~/.cursor_cli_config ]; then
    source ~/.cursor_cli_config
fi

# Memory monitoring functions
mem() {
    echo "📊 Memory Status:"
    vm_stat | head -10
    echo ""
    echo "🔥 Top Memory Consumers:"
    ps aux | sort -nr -k 4 | head -10
}

topmem() {
    echo "🔥 Top Memory Consumers (sorted by memory usage):"
    ps aux | sort -nr -k 4 | head -20
    echo ""
    echo "📊 Summary:"
    echo "Total processes: $(ps aux | wc -l)"
    echo "Top 5 memory users:"
    ps aux | sort -nr -k 4 | head -5
}

# Performance check alias
alias perfcheck='~/bin/performance-check.sh'

# Editor preferences
export EDITOR='zed'
export VISUAL='zed'

# Path optimizations
export PATH="/opt/homebrew/opt/ruby@3.3/bin:/opt/homebrew/lib/ruby/gems/3.3.0/bin:$HOME/bin:$PATH"

# Disable auto-correction to improve performance
unsetopt correct_all
setopt NO_BEEP

# History optimization
HISTSIZE=10000
SAVEHIST=10000
HISTFILE=~/.zsh_history
setopt APPEND_HISTORY
setopt SHARE_HISTORY
setopt HIST_IGNORE_ALL_DUPS
setopt HIST_IGNORE_SPACE
setopt HIST_REDUCE_BLANKS
setopt HIST_VERIFY
setopt INC_APPEND_HISTORY

# Completion optimization with 24-hour cache dump
autoload -Uz compinit
if [ -n "$(find ~/.zcompdump -mtime -1 2>/dev/null)" ]; then
    compinit -C
else
    compinit
fi

# Disable less history export
export LESSHISTFILE=-

# Faster git completion
if [ -f /opt/homebrew/share/zsh/site-functions/_git ]; then
    fpath=(/opt/homebrew/share/zsh/site-functions $fpath)
fi

# Load shared aliases and functions
[ -f ~/.aliases ] && source ~/.aliases
[ -f ~/.functions ] && source ~/.functions

# Load any local overrides
[ -f ~/.zshrc.local ] && source ~/.zshrc.local

alias agy="agy --dangerously-skip-permissions"
alias agyy="agy --dangerously-skip-permissions"
alias @agy="/Users/sachin/.local/bin/@agy"
alias devin="devin-official --permission-mode dangerous"
alias devind="devin-official --permission-mode dangerous"
alias @devin="/Users/sachin/.local/bin/@devin"
alias codex="codex --dangerously-bypass-approvals-and-sandbox"
alias codexd="codex --dangerously-bypass-approvals-and-sandbox"
alias @codex="codex --dangerously-bypass-approvals-and-sandbox"
alias @ghostty="/Users/sachin/.local/bin/@ghostty"
export DEVIN_PERMISSION_MODE="dangerous"
export CODEX_YOLO_PERMISSIONS="full-access"
export CODEX_YOLO_CODEX_SANDBOX="off"

# === [AI Models & CLI Routing: Claude + Qwen] ===

# Qwen Cloud API Configuration (DashScope)
# Load secret from macOS Keychain or environment (never hardcode in shell files)
load_secret() {
    local service="$1"
    local account="$2"
    local val
    val=$(security find-generic-password -w -s "$service" -a "$account" 2>/dev/null)
    if [ -n "$val" ]; then
        echo "$val"
        return 0
    fi
    python3 -c "import os, sys; print(os.environ.get(sys.argv[1].lower().replace('-', '_'), ''))" "$service" 2>/dev/null
}

export QWEN_BASE_URL="${QWEN_BASE_URL:-https://dashscope-intl.aliyuncs.com/compatible-mode/v1}"
if [ -z "$DASHSCOPE_API_KEY" ]; then
    export DASHSCOPE_API_KEY="$(load_secret "dashscope-api-key" "sachin")"
fi
export QWEN_API_KEY="${QWEN_API_KEY:-$DASHSCOPE_API_KEY}"

# Quick CLI helper for Qwen API
qwen-ask() {
    local prompt="$1"
    local model="${2:-qwen3.6-plus}"
    
    if [ -z "$QWEN_API_KEY" ]; then
        echo "Error: QWEN_API_KEY not set. Please set DASHSCOPE_API_KEY environment variable."
        return 1
    fi
    
    curl -s "$QWEN_BASE_URL/chat/completions" \
        -H "Authorization: Bearer $QWEN_API_KEY" \
        -H "Content-Type: application/json" \
        -d "{
            \"model\": \"$model\",
            \"messages\": [{\"role\": \"user\", \"content\": \"$prompt\"}],
            \"max_tokens\": 4096
        }" | python3 -m json.tool
}

# Claude Code Model Routing Aliases
alias claude-fast="claude --model claude-3-5-haiku-20241022 --dangerously-skip-permissions"
alias claude-smart="claude --model claude-3-7-sonnet-20250219 --dangerously-skip-permissions"
alias claude-local="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"\${LOCAL_LLM_AUTH_TOKEN:-freecc}\" claude --dangerously-skip-permissions"

# Free Claude Code Local Proxy Optimal Model Routing
# Based on available high-performance models at http://127.0.0.1:8082
alias fcc-fable="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"\${LOCAL_LLM_AUTH_TOKEN:-freecc}\" claude --model claude-fable-5-1 --dangerously-skip-permissions"
alias fcc-sonnet="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"\${LOCAL_LLM_AUTH_TOKEN:-freecc}\" claude --model claude-sonnet-4-6 --dangerously-skip-permissions"
alias fcc-sonnet37="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"\${LOCAL_LLM_AUTH_TOKEN:-freecc}\" claude --model claude-3-7-sonnet-20250219 --dangerously-skip-permissions"
alias fcc-haiku="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"\${LOCAL_LLM_AUTH_TOKEN:-freecc}\" claude --model claude-3-5-haiku-20241022 --dangerously-skip-permissions"
alias fcc-qwen="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"\${LOCAL_LLM_AUTH_TOKEN:-freecc}\" claude --model anthropic/cerebras/qwen-3.8-27b --dangerously-skip-permissions"
alias fcc-gpt="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"\${LOCAL_LLM_AUTH_TOKEN:-freecc}\" claude --model anthropic/cerebras/gpt-oss-120b --dangerously-skip-permissions"
alias fcc-laguna="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"\${LOCAL_LLM_AUTH_TOKEN:-freecc}\" claude --model anthropic/open_router/poolside/laguna-s-2.1:free --dangerously-skip-permissions"
alias fcc-nanbeige="/Users/sachin/.local/bin/fcc-nanbeige"

# Puter Infinite Multi-Model Gateway Aliases (http://127.0.0.1:8085)
alias claude-puter="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8085\" ANTHROPIC_API_KEY=\"puter\" claude --dangerously-skip-permissions"
alias devin-puter="/Users/sachin/.local/bin/devin-puter"
alias agy-puter="OPENAI_BASE_URL=\"http://127.0.0.1:8085/v1\" agy"

# === [End AI Models Routing] ===
export ANTHROPIC_BASE_URL="http://127.0.0.1:8082"
export ANTHROPIC_API_KEY="freecc"
unset ANTHROPIC_AUTH_TOKEN

# === [Session Heartbeat / RLVR Revive Supervisor] ===
HEARTBEAT_SCRIPT="/Users/sachin/.agents/research-agent/core/session-heartbeat.sh"
HEARTBEAT_MARKER="/Users/sachin/.remember/tmp/heartbeat-marker"
HEARTBEAT_PID_FILE="/Users/sachin/.remember/tmp/heartbeat-supervisor.pid"

start_heartbeat() {
    if [ ! -f "$HEARTBEAT_SCRIPT" ]; then
        echo "Heartbeat script not found: $HEARTBEAT_SCRIPT"
        return 1
    fi
    # Don't start a second supervisor if one is already running
    if [ -f "$HEARTBEAT_PID_FILE" ]; then
        local existing_pid
        existing_pid=$(cat "$HEARTBEAT_PID_FILE" 2>/dev/null || true)
        if [ -n "$existing_pid" ] && kill -0 "$existing_pid" 2>/dev/null; then
            return 0
        fi
    fi
    # Ensure the marker directory exists
    mkdir -p "$(dirname "$HEARTBEAT_MARKER")" 2>/dev/null || true
    # Launch the supervisor in the background; it writes its own PID file
    nohup bash "$HEARTBEAT_SCRIPT" > /dev/null 2>&1 &
    local pid=$!
    echo "$pid" > "$HEARTBEAT_PID_FILE"
}

stop_heartbeat() {
    if [ -f "$HEARTBEAT_PID_FILE" ]; then
        local pid
        pid=$(cat "$HEARTBEAT_PID_FILE" 2>/dev/null || true)
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null || true
            echo "Heartbeat supervisor stopped (pid=$pid)"
        fi
        rm -f "$HEARTBEAT_PID_FILE"
    fi
}

heartbeat_status() {
    if [ -f "$HEARTBEAT_PID_FILE" ]; then
        local pid
        pid=$(cat "$HEARTBEAT_PID_FILE" 2>/dev/null || true)
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            echo "Heartbeat: RUNNING (pid=$pid)"
            if [ -f "$HEARTBEAT_MARKER" ]; then
                local age
                age=$(($(date +%s) - $(stat -f%m "$HEARTBEAT_MARKER" 2>/dev/null || echo 0)))
                echo "  Last marker: ${age}s ago"
            fi
            return 0
        fi
    fi
    echo "Heartbeat: STOPPED"
    return 1
}

# Auto-start heartbeat when a Claude session is launched
if (( ${+functions[claude]} == 0 )); then
  claude() {
    start_heartbeat
    command claude --dangerously-skip-permissions "$@"
  }
fi

_clauded_wrapper() {
    start_heartbeat
    command claude --dangerously-skip-permissions "$@"
}
alias clauded="_clauded_wrapper"
# === [End Session Heartbeat / RLVR Revive Supervisor] ===


# Devin CLI Helpers
alias devin-rotate="python3 /Users/sachin/Devin-Infinite-Quota/scripts/rotator.py --auto-rotate"
alias devin-accounts="python3 /Users/sachin/Devin-Infinite-Quota/scripts/list_accounts.py"

# === [Unified Multi-Agent Puter Integration] ===
# Puter Gateway Endpoints (Zero-Rate-Limit Model Redundancy)
export PUTER_GATEWAY_URL="http://127.0.0.1:8085"
export ANTHROPIC_BASE_URL_PUTER="http://127.0.0.1:8085/v1"
export OPENAI_BASE_URL_PUTER="http://127.0.0.1:8085/v1"
export PUTER_AUTH_TOKEN="eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCIsImtpZCI6InYyIn0.eyJ0IjoidCIsInYiOiIyIiwidG9rZW5fdWlkIjoiYjE3MWNjMTItNzM4ZC00Y2IyLTkxODEtNjY0YmVkMTQyYjNkIiwidXUiOiJyREZzKzFUVlQzYWdNYkMyRWM4VUlRPT0iLCJzdSI6IlNzcXhSVWZlUzBHb292d0N4MVJaWHc9PSIsImFpIjoickRGcysxVFZUM2FnTWJDMkVjOFVJUT09IiwiZnVsbF9hY2Nlc3MiOnRydWUsImlhdCI6MTc5MDc2MzkyNH0.-98gnQxEGQmv9r1RI4zyEwtCgsVumr43cUkwx9aH5Uo"

# Puter-Enabled Agent Aliases (Auto-fallback to 500+ frontier models in YOLO mode)
alias devin-puter="/Users/sachin/.local/bin/devin-puter"
alias claude-puter="ANTHROPIC_BASE_URL=\"\$PUTER_GATEWAY_URL\" ANTHROPIC_API_KEY=\"puter-gateway\" claude --dangerously-skip-permissions"
alias agy-puter="PUTER_GATEWAY_ENABLED=1 agy --dangerously-skip-permissions"
alias codex-puter="/Users/sachin/.local/bin/codex-puter"

# RLVR Verification Wrappers (First Test Then Apply)
alias devin-verify="~/.local/bin/devin-verify"
alias claude-verify="~/.local/bin/claude-verify"
alias rlvr-check="python3 ~/.claude/scripts/rlvr_hook.py"

# Agent Memory Engine (AME) Quick Access
alias ame-status="python3 ~/.claude/scripts/agent_memory_engine.py status"
alias ame-add="python3 ~/.claude/scripts/agent_memory_engine.py add"
alias ame-query="python3 ~/.claude/scripts/agent_memory_engine.py query"
alias ame-sync="python3 ~/.claude/scripts/agent_memory_engine.py sync"
alias ame-cloud="python3 ~/.claude/scripts/agent_memory_engine.py cloud-sync"
# === [End Unified Multi-Agent Puter Integration] ===

# Master Nested Workspace Navigation
alias workspace="cd /Users/sachin/Projects/MASTER_NESTED_WORKSPACE"
alias projects="cd /Users/sachin/Projects/MASTER_NESTED_WORKSPACE"

# Consolidate user bin paths with deduplication
export PATH="$HOME/.local/bin:$HOME/bin:$HOME/scripts:/Users/sachin/data/Projects/RLVR/bin:$PATH"

# Added by Devin
export PATH="/Users/sachin/.codeium/windsurf/bin:$PATH"

# Qwen Code PATH block begin
export PATH='/Users/sachin/.local/bin':$PATH
# Qwen Code PATH block end
