# Unquant Security Artifacts

Defensive reference implementations for secure Unquant integrations.

## Files

| File | Purpose | Language | Integration |
|------|---------|----------|-------------|
| `proxy-sillytavern.js` | Local proxy keeping API key off-browser | Node.js/Express | SillyTavern |
| `proxy-openwebui.py` | Multi-user proxy with JWT auth & rate limiting | Python/FastAPI | Open WebUI |
| `proxy-universal.py` | Generic OpenAI-compatible proxy for any client | Python/FastAPI | All SDKs |
| `claude-code-secure.env.example` | Secure env template for Claude Code | Shell | Claude Code |
| `openai-sdk-proxy.ts` | Proxy examples for Next.js, Express, Fastify, Hono | TypeScript | OpenAI SDK |
| `config.yaml.example` | Universal proxy configuration | YAML | proxy-universal.py |

## Quick Start

### SillyTavern (Browser → Local Proxy)
```bash
# 1. Install deps
npm install express node-fetch cors

# 2. Set API key
export UNQUANT_API_KEY=sk-your-key

# 3. Run proxy
node proxy-sillytavern.js

# 4. In SillyTavern:
#    Base URL: http://localhost:3000/v1
#    API Key: "dummy" (ignored)
```

### Open WebUI (Multi-User with JWT)
```bash
# 1. Install deps
pip install fastapi uvicorn openai python-jwt python-dotenv httpx

# 2. Configure
cp .env.example .env
# Edit .env with UNQUANT_MASTER_KEY, JWT_SECRET

# 3. Run
python proxy-openwebui.py

# 4. Get user token
curl -X POST http://localhost:8000/auth/token \
  -H "Content-Type: application/json" \
  -d '{"username": "alice@example.com", "password": "any"}'

# 5. In Open WebUI:
#    Base URL: http://localhost:8000/v1
#    API Key: <returned JWT token>
```

### Universal Proxy (Any Client)
```bash
# 1. Install deps
pip install fastapi uvicorn openai httpx pyyaml prometheus-client

# 2. Configure
cp config.yaml.example config.yaml
# Edit config.yaml (auth_mode, jwt_secret, etc.)

# 3. Run
python proxy-universal.py

# 4. Point any OpenAI-compatible client to:
#    Base URL: http://localhost:8000/v1
#    API Key: <JWT or API key per config>
```

### Claude Code (Secure Config)
```bash
# 1. Copy template
cp claude-code-secure.env.example .env

# 2. Edit with your key
# UNQUANT_API_KEY=sk-your-key

# 3. Load (use direnv for auto-load)
source .env

# 4. Start Claude Code
claude
```

## Security Features Implemented

| Feature | SillyTavern | Open WebUI | Universal |
|---------|-------------|------------|-----------|
| Key off-client | ✅ | ✅ | ✅ |
| Per-user auth | ❌ | ✅ (JWT) | ✅ (JWT/API key) |
| Rate limiting | ❌ | ✅ (RPM/TPM/concurrent) | ✅ (Token bucket) |
| Model allowlist | ❌ | ✅ | ✅ |
| Audit logging | Basic | ✅ (Structured JSON) | ✅ (Structured JSON) |
| Prometheus metrics | ❌ | ❌ | ✅ |
| Streaming support | ✅ | ✅ | ✅ |
| Health checks | ✅ | ✅ | ✅ |

## Architecture

```
┌─────────────┐     ┌──────────────────┐     ┌──────────────────┐
│   Client    │────▶│   Local Proxy    │────▶│  api.unquant.io  │
│ (SillyTavern│     │  (keys in env,   │     │     /v1          │
│  Open WebUI │     │   auth, rate     │     │                  │
│  SDK, etc)  │     │   limit, audit)  │     │                  │
└─────────────┘     └──────────────────┘     └──────────────────┘
                          │
                    ┌─────┴─────┐
                    ▼           ▼
              ┌─────────┐ ┌─────────┐
              │  Auth   │ │ Policy  │
              │ (JWT/   │ │ (model  │
              │  API key)│ │ allow,  │
              └─────────┘ │  token  │
                          │  caps)  │
                          └─────────┘
```

## Production Hardening

1. **TLS Termination**: Run behind nginx/Caddy with valid certs
2. **Secret Management**: Use Vault, 1Password, or cloud secret managers
3. **Rate Limiting**: Back with Redis for multi-instance deployments
4. **Audit Logs**: Ship to SIEM (Elastic, Splunk, Datadog)
5. **Monitoring**: Alert on /metrics (error rate, latency, 429s)
6. **Key Rotation**: Automate via Unquant API (when available)

## License

MIT - Use freely for defensive security purposes.