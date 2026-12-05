# Unquant.io Security Threat Model

**Version**: 1.0
**Date**: 2026-11-16
**Classification**: Internal — Defensive Analysis Only
**Scope**: Documented architecture from public guides, docs, and passive recon
**Methodology**: STRIDE + MITRE ATT&CK mapping

---

## 1. Architecture Overview (Documented)

```
┌─────────────┐     ┌──────────────────┐     ┌──────────────┐     ┌─────────────────┐     ┌──────────────────┐
│   User      │────▶│  Client App      │────▶│ API Gateway  │────▶│ Auth &         │────▶│ Model Router     │
│  (Human)    │     │  (Claude Code,   │     │ api.unquant.io│     │ Subscription   │     │ (GLM/Qwen/      │
│             │     │   Open WebUI,    │     │ /v1           │     │ Validation     │     │  DeepSeek)      │
│             │     │   SillyTavern,   │     │ (Istio/Envoy) │     │ (Bearer token, │     │                 │
│             │     │   OpenAI SDK)    │     │               │     │  tier limits)  │     │                 │
└─────────────┘     └──────────────────┘     └──────────────┘     └─────────────────┘     └────────┬─────────┘
                                                                                                    │
                                                                                                    ▼
                                                            ┌─────────────────┐     ┌──────────────────┐
                                                            │ Usage/Logging   │◀────│ Inference        │
                                                            │ (35-day retain,  │     │ Provider(s)      │
                                                            │  no prompt log) │     │ (MoE models)     │
                                                            └─────────────────┘     └──────────────────┘
```

---

## 2. Trust Boundaries

| ID | Boundary | Description | Controls Documented |
|----|----------|-------------|---------------------|
| TB-1 | User ↔ Client | Local machine; user controls client config | None (user responsibility) |
| TB-2 | Client ↔ API Gateway | Public internet; TLS 1.2+/1.3 | Cloudflare (site), Istio/Envoy (API), mTLS implied |
| TB-3 | API Gateway ↔ Auth | Internal service mesh | Istio mTLS, Envoy authz filters |
| TB-4 | Auth ↔ Model Router | Internal | Istio mTLS |
| TB-5 | Model Router ↔ Provider | Internal or external inference | Unknown |
| TB-6 | Provider ↔ Response | Return path | Same as TB-5 |
| TB-7 | API Gateway ↔ Usage API | Internal | Istio, rate-limited (120/min) |

---

## 3. Data Flow Summary

| Flow | Data | Classification | Retention |
|------|------|----------------|-----------|
| Request | Prompt, messages, images (base64), tools, model params | **High** (user content) | **Not stored** (claimed) |
| Auth | API key (Bearer) | **Critical** | Key stored hashed (implied) |
| Response | Completion, usage tokens, reasoning | **High** | **Not stored** (claimed) |
| Usage Log | Counts, timings, model, key ID, outcome | **Medium** | 35 days |
| Billing | Subscription, invoices, payment | **Critical** | Standard financial |

---

## 4. STRIDE Analysis

### TB-1: User ↔ Client (Local)

| Threat | Scenario | Likelihood | Impact | Mitigations (Documented) | Gaps |
|--------|----------|------------|--------|--------------------------|------|
| **Spoofing** | Malicious config impersonates legitimate client | Medium | High | None documented | No client attestation |
| **Tampering** | Local config modified to leak keys | Medium | High | None | Keys in plaintext files (`~/.claude/settings.json`) |
| **Repudiation** | User denies actions taken by agent | Low | Medium | None | No local audit log |
| **Info Disclosure** | API key in shell history, process list, logs | **High** | **High** | "Store in env/secret manager" (advisory only) | **Claude Code guide puts key in settings.json**; SillyTavern/Open WebUI paste in UI |
| **DoS** | Local resource exhaustion | Low | Low | N/A | — |
| **Elevation** | Client runs with excess privileges | Medium | High | None documented | Agents often run with full user perms |

### TB-2: Client ↔ API Gateway (Internet)

| Threat | Scenario | Likelihood | Impact | Mitigations (Documented) | Gaps |
|--------|----------|------------|--------|--------------------------|------|
| **Spoofing** | MITM presents fake API endpoint | Low | High | TLS (Cloudflare/LE), HSTS, CSP | No cert pinning in guides |
| **Tampering** | Request/response modified in transit | Low | High | TLS | — |
| **Repudiation** | Request origin disputed | Low | Medium | `request_id` in errors | No request signing |
| **Info Disclosure** | Key in Referer, logs, browser history | **Medium** | **High** | `referrer-policy: no-referrer` | Keys in URL params? (not documented) |
| **DoS** | Connection exhaustion | Low | Medium | Cloudflare WAF, Istio rate limits | — |
| **Elevation** | N/A (client→server) | — | — | — | — |

### TB-3: API Gateway ↔ Auth (Internal)

| Threat | Scenario | Likelihood | Impact | Mitigations (Documented) | Gaps |
|--------|----------|------------|--------|--------------------------|------|
| **Spoofing** | Fake auth service | Low | Critical | Istio mTLS | Not verified |
| **Tampering** | Auth decision altered | Low | Critical | Istio mTLS | — |
| **Repudiation** | Auth decision not logged | Medium | Medium | Unknown | No audit trail documented |
| **Info Disclosure** | Key material in logs | Low | Critical | "Never logs prompts" | Key validation may log key ID |
| **DoS** | Auth service overwhelmed | Medium | High | Istio circuit breakers? | Not documented |
| **Elevation** | Auth bypass via header injection | Low | Critical | Envoy validation | Not tested |

### TB-4/5: Auth ↔ Model Router ↔ Provider

| Threat | Scenario | Likelihood | Impact | Mitigations (Documented) | Gaps |
|--------|----------|------------|--------|--------------------------|------|
| **Spoofing** | Malicious model registered | Low | High | Unknown | No model integrity verification documented |
| **Tampering** | Request routed to wrong model | Medium | High | Unknown | **Model alias confusion risk** (GLM/Qwen/DeepSeek IDs) |
| **Repudiation** | Routing decision not audited | Medium | Medium | Unknown | — |
| **Info Disclosure** | Prompt sent to unauthorized model | Low | High | Unknown | **Cross-model leakage risk** |
| **DoS** | Provider exhaustion | Medium | High | Concurrent stream limits (tier) | Per-account only, not per-key |
| **Elevation** | Low-tier key accesses high-tier model | Medium | High | 403 on model mismatch | Tier enforcement at auth layer only? |

### TB-6: Provider ↔ Response

| Threat | Scenario | Likelihood | Impact | Mitigations (Documented) | Gaps |
|--------|----------|------------|--------|--------------------------|------|
| **Spoofing** | Fake response injected | Low | High | Istio mTLS | — |
| **Tampering** | Response modified (tool calls, content) | Low | High | Istio mTLS | **Streaming response integrity?** |
| **Repudiation** | Response source disputed | Low | Medium | `request_id` | — |
| **Info Disclosure** | Other user's completion in stream | Low | Critical | Unknown | **Stream isolation?** |
| **DoS** | Slowloris on streaming | Medium | Medium | Envoy timeouts | Not documented |
| **Elevation** | N/A | — | — | — | — |

### TB-7: Usage API

| Threat | Scenario | Likelihood | Impact | Mitigations (Documented) | Gaps |
|--------|----------|------------|--------|--------------------------|------|
| **Spoofing** | Fake usage data | Low | Medium | Auth required | — |
| **Tampering** | Usage records altered | Low | Medium | Append-only implied | — |
| **Repudiation** | Usage disputed | Medium | Medium | `request_id` correlation | — |
| **Info Disclosure** | Other account's usage via IDOR | **Medium** | **Medium** | Key reads whole account | **Key ID filter (`key=key.id`) — test for IDOR** |
| **DoS** | Usage API exhaustion | Medium | Low | 120/min/account | — |
| **Elevation** | Read usage beyond scope | Low | Medium | Account-scoped | — |

---

## 5. MITRE ATT&CK Mapping

| Technique | Tactic | Applicable Boundaries | Documented Evidence |
|-----------|--------|----------------------|---------------------|
| **T1552.001** Credentials in Files | Credential Access | TB-1 | `~/.claude/settings.json`, SillyTavern config |
| **T1552.003** Credentials in Shell History | Credential Access | TB-1 | `export ANTHROPIC_AUTH_TOKEN=...` |
| **T1552.004** Credentials in Config | Credential Access | TB-1 | Open WebUI admin panel, VS Code settings |
| **T1040** Network Sniffing | Credential Access | TB-2 | TLS mitigates; no cert pinning |
| **T1557.001** LLMNR/NBT-NS Poisoning | Credential Access | TB-2 | Unlikely on TLS |
| **T1190** Exploit Public-Facing App | Initial Access | TB-2 | Istio/Envoy reduces surface |
| **T1199** Trusted Relationship | Initial Access | TB-3, TB-4 | Supply chain via model providers |
| **T1583.006** API Gateway Compromise | Resource Development | TB-2 | Not observed |
| **T1210** Exploitation of Remote Services | Lateral Movement | TB-3, TB-4, TB-5 | Service mesh limits |
| **T1530** Data from Cloud Storage | Collection | TB-7 | Usage API only |
| **T1020** Automated Exfiltration | Exfiltration | TB-2, TB-6 | Streaming could be abused |
| **T1485** Data Destruction | Impact | TB-5 | Not applicable (stateless inference) |
| **T1499.004** Stack Exhaustion | Impact | TB-5 | Context window limits (262K) |
| **T1589.002** Gather Victim Identity Info | Reconnaissance | All | Model IDs via `/v1/models`, tier via 429 |

---

## 6. Attack Trees (High-Value Targets)

### Target 1: API Key Theft (Client-Side)

```
API Key Theft
├── Local File Access (TB-1)
│   ├── Read ~/.claude/settings.json
│   ├── Read SillyTavern config
│   ├── Read Open WebUI DB
│   └── Read shell history (.bash_history, .zsh_history)
├── Process Memory (TB-1)
│   ├── `ps aux | grep ANTHROPIC_AUTH_TOKEN`
│   └── Debugger attachment
├── Network Interception (TB-2)
│   ├── MITM (TLS bypass)
│   ├── Referer header leakage
│   └── Browser devtools / HAR export
├── Log Injection (TB-1, TB-2)
│   ├── Client logs key
│   ├── Proxy logs key
│   └── Server logs key (claimed no)
└── Supply Chain (TB-1)
    ├── Malicious plugin/extension
    ├── Compromised client binary
    └── Typosquat package (unquant-sdk)
```

### Target 2: Cross-Account Data Access

```
Cross-Account Access
├── IDOR on Usage API (TB-7)
│   ├── Enumerate key.id values
│   └── Filter `?key=<other_key_id>`
├── Model Routing Confusion (TB-4/5)
│   ├── Request model A, get model B's context
│   └── Stream hijacking
├── Auth Bypass (TB-3)
│   ├── Token replay
│   ├── Token prediction
│   └── Header injection
└── Subscription Confusion (TB-3)
    ├── Tier downgrade/upgrade race
    └── Concurrent limit bypass
```

### Target 3: Model Integrity / Supply Chain

```
Model Compromise
├── Provider Compromise (TB-5)
│   ├── Malicious weights served
│   └── Backdoored inference
├── Routing Subversion (TB-4)
│   ├── Route to unauthorized model
│   └── Route to attacker-controlled endpoint
├── Tensor-Level Uncensoring (Claimed)
│   ├── Weight modification unverified
│   ├── No reproducibility artifact
│   └── Capability loss unmeasured
└── Dependency Chain
    ├── Base model supply chain
    ├── Abliteration tooling
    └── Deployment pipeline
```

---

## 7. Risk Register (Passive Assessment)

| ID | Risk | STRIDE | ATT&CK | Likelihood | Impact | Current Controls | Recommended |
|----|------|--------|--------|------------|--------|------------------|-------------|
| R-01 | API key exposure via client config files | I | T1552.001/.004 | **High** | **High** | Advisory only ("use env vars") | **Enforce**: secret manager integration, config encryption, key rotation UI |
| R-02 | API key in shell history / process list | I | T1552.003 | **High** | **High** | None | **Document**: `export` anti-patterns; provide `.env` loaders |
| R-03 | IDOR on usage API (`key=` filter) | I | T1020 | **Medium** | **Medium** | Account-scoped auth | **Test**: verify key isolation; add per-key RBAC |
| R-04 | Model routing confusion / cross-model leak | T/E | T1199 | **Medium** | **High** | Unknown | **Verify**: request-model binding; response integrity checks |
| R-05 | Streaming response integrity / hijack | T/I | T1020 | **Low** | **High** | Istio mTLS | **Test**: stream isolation; SSE auth validation |
| R-06 | Unverified "tensor-level uncensoring" claim | T | T1199 | **Medium** | **Medium** | Marketing only | **Demand**: technical whitepaper, reproducible weights, third-party audit |
| R-07 | Subscription tier bypass / concurrent limit evasion | E | T1589 | **Low** | **Medium** | 403/429 enforcement | **Test**: race conditions; per-key limits |
| R-08 | No security.txt / responsible disclosure | I | — | **High** | **Low** | None | **Add**: `/.well-known/security.txt` with PGP key |
| R-09 | Client-side key handling in 3/4 integrations | I | T1552 | **High** | **High** | Warning only | **Provide**: proxy patterns, server-side SDK examples |
| R-10 | Model ID enumeration via `/v1/models` | I | T1589.002 | **Low** | **Low** | Implied by 404 guidance | **Accept**: not sensitive; document |

---

## 8. Recommended Security Enhancements

### Priority 1 (Critical Risks)
1. **Mandate server-side key storage** — Provide official proxy/reference implementation for each integration
2. **Add `security.txt`** — With PGP key, disclosure policy, Hall of Fame
3. **Implement per-key RBAC on Usage API** — Prevent `key=` filter crossing account boundaries
4. **Publish model integrity verification** — SHA256 of served weights, reproducible build attestation

### Priority 2 (High Risks)
5. **Streaming response authentication** — Signed SSE chunks or per-chunk MAC
6. **Request-model binding** — Cryptographic binding of request to selected model
7. **Audit logging for auth decisions** — Immutable log of key validation, tier checks, routing
8. **Cert pinning guidance** — For high-security integrations

### Priority 3 (Medium Risks)
9. **Rate limit per-key (not just per-account)** — Prevent noisy neighbor
10. **Key rotation API** — Programmatic revoke/create
11. **Usage API pagination security** — Cursor validation, no offset-based enumeration
12. **Integration security checklist** — Published for each guide

---

## 9. Testing Priorities (If Authorized)

| Priority | Test | Boundary | Technique |
|----------|------|----------|-----------|
| P0 | IDOR on `GET /v1/usage/requests?key=` | TB-7 | Enumerate key IDs across accounts |
| P0 | Concurrent stream limit bypass | TB-3/4 | Race condition on tier upgrade |
| P0 | Model routing integrity | TB-4/5 | Request model A, verify response source |
| P1 | Streaming auth validation | TB-6 | Inject auth header mid-stream |
| P1 | Key revocation propagation latency | TB-3 | Revoke key, measure reject time |
| P2 | CORS on API endpoints | TB-2 | Origin reflection, credentialed requests |
| P2 | Error message information disclosure | TB-2/3 | Fuzz inputs, analyze 400/500 responses |
| P3 | TLS configuration | TB-2 | Cipher suites, cert validation, OCSP |

---

## 10. Appendix: Integration-Specific Threats

### Claude Code (`ANTHROPIC_AUTH_TOKEN` in `settings.json`)
- Plaintext key in JSON config (world-readable by default)
- Shell history exposure via `export`
- Subagent stream consumption (DoS on low-tier plans)

### OpenAI SDK (Python/JS)
- `api_key` in code → GitHub leakage risk
- Browser bundle exposure (explicitly warned)
- No official server-side proxy pattern provided

### SillyTavern
- Key stored in browser localStorage / IndexedDB
- No encryption at rest
- Direct client→API (no proxy option)

### Open WebUI
- Admin panel key → all users share tier
- Team sharing = shared blast radius
- Document upload within 262K context (data exfil risk)

---

**End of Threat Model**

*This analysis is based solely on public documentation and passive reconnaissance. No active testing was performed. Findings are hypotheses requiring validation under authorized engagement.*