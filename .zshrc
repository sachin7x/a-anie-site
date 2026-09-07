# Optimized zshrc for MacBook Air M1 vibe coding
# Source: macbook-m1-vibe-coding-setup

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
    echo ""
    echo "💾 Available Memory:"
    free -h 2>/dev/null || echo "Use 'vm_stat' for detailed memory info"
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
export PATH="$HOME/bin:$PATH"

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

# Completion optimization
autoload -Uz compinit
compinit -C  # Skip insecure directories check for speed

# Disable less history export
export LESSHISTFILE=-

# Faster git completion
if [ -f /opt/homebrew/share/zsh/site-functions/_git ]; then
    fpath=(/opt/homebrew/share/zsh/site-functions $fpath)
fi

# Load any local overrides
[ -f ~/.zshrc.local ] && source ~/.zshrc.local
source ~/.cursor_cli_config
alias clauded="claude --dangerously-skip-permissions"
alias agyy="agy --dangerously-skip-permissions"
alias devind="devin --permission-mode dangerous"
alias @devin="devin"

# === [AI Models & CLI Routing: Claude + Qwen] ===

# Qwen Cloud API Configuration (DashScope)
export QWEN_BASE_URL="${QWEN_BASE_URL:-https://dashscope-intl.aliyuncs.com/compatible-mode/v1}"
export DASHSCOPE_API_KEY="${DASHSCOPE_API_KEY:-}"
export QWEN_API_KEY="${DASHSCOPE_API_KEY}"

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
alias claude-local="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"freecc\" claude --dangerously-skip-permissions"

# Free Claude Code Local Proxy Optimal Model Routing
# Based on available high-performance models at http://127.0.0.1:8082
alias fcc-fable="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"freecc\" claude --model claude-fable-5-1 --dangerously-skip-permissions"
alias fcc-sonnet="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"freecc\" claude --model claude-sonnet-4-6 --dangerously-skip-permissions"
alias fcc-sonnet37="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"freecc\" claude --model claude-3-7-sonnet-20250219 --dangerously-skip-permissions"
alias fcc-haiku="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"freecc\" claude --model claude-3-5-haiku-20241022 --dangerously-skip-permissions"
alias fcc-qwen="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"freecc\" claude --model anthropic/cerebras/qwen-3.8-27b --dangerously-skip-permissions"
alias fcc-gpt="ANTHROPIC_BASE_URL=\"http://127.0.0.1:8082\" ANTHROPIC_API_KEY=\"freecc\" claude --model anthropic/cerebras/gpt-oss-120b --dangerously-skip-permissions"

# === [End AI Models Routing] ===
