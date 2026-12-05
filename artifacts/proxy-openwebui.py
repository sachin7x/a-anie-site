#!/usr/bin/env python3
"""
Open WebUI → Unquant Proxy with Per-User JWT Authentication

Provides:
- Per-user API keys (each user gets their own tier/limits)
- JWT-based authentication
- Rate limiting per user
- Model allowlist per user
- Audit logging
- Upstream connection pooling

Usage:
  1. pip install fastapi uvicorn openai python-jwt python-dotenv httpx
  2. cp .env.example .env  # Configure secrets
  3. python proxy-openwebui.py
  4. In Open WebUI: Base URL = http://localhost:8000/v1, API Key = <user's JWT>
"""

import os
import json
import time
import uuid
import logging
from contextlib import asynccontextmanager
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import jwt
import httpx
from fastapi import FastAPI, Request, Response, Depends, HTTPException, Header, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from openai import AsyncOpenAI
from dotenv import load_dotenv

load_dotenv()

# ─── Configuration ────────────────────────────────────────────────

# CORS origins - set via env var CORS_ORIGINS (comma-separated) or default to localhost
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")

@dataclass
class UserConfig:
    """Per-user configuration (in production, load from DB)"""
    user_id: str
    email: str
    unquant_api_key: str  # Could be shared master key or per-user key
    tier: str = "standard"  # standard, pro, ultra
    allowed_models: List[str] = field(default_factory=lambda: [
        "glm-5.3-flash", "qwen-3.8-flash-next", "deepseek-v4.1-flash-1017"
    ])
    max_tokens_per_request: int = 262144
    max_concurrent_requests: int = 4
    rate_limit_rpm: int = 60  # requests per minute
    rate_limit_tpm: int = 100000  # tokens per minute

# Demo users (replace with DB in production)
USERS: Dict[str, UserConfig] = {
    "user_001": UserConfig(
        user_id="user_001",
        email="alice@example.com",
        unquant_api_key=os.getenv("UNQUANT_MASTER_KEY", ""),
        tier="pro",
        max_concurrent_requests=8,
        rate_limit_rpm=120,
    ),
    "user_002": UserConfig(
        user_id="user_002",
        email="bob@example.com",
        unquant_api_key=os.getenv("UNQUANT_MASTER_KEY", ""),
        tier="standard",
        max_concurrent_requests=4,
        rate_limit_rpm=60,
    ),
}

JWT_SECRET = os.getenv("JWT_SECRET", "change-me-in-production")
JWT_ALGORITHM = "HS256"
JWT_EXPIRY_HOURS = 24

UNQUANT_BASE_URL = "https://api.unquant.io/v1"

# Rate limiting (in-memory, use Redis in production)
request_counts: Dict[str, List[float]] = {}
token_counts: Dict[str, List[tuple]] = {}  # (timestamp, tokens)
active_requests: Dict[str, int] = {}

# ─── Logging ──────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
)
logger = logging.getLogger("unquant-proxy")

# Audit logger (immutable append-only in production)
audit_logger = logging.getLogger("audit")
audit_handler = logging.FileHandler("audit.log")
audit_handler.setFormatter(logging.Formatter('%(message)s'))
audit_logger.addHandler(audit_handler)
audit_logger.setLevel(logging.INFO)
audit_logger.propagate = False

def audit_log(event: str, user_id: str, **kwargs):
    """Structured audit logging"""
    entry = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "event": event,
        "user_id": user_id,
        **kwargs
    }
    audit_logger.info(json.dumps(entry))

# ─── Models ───────────────────────────────────────────────────────

class TokenRequest(BaseModel):
    grant_type: str = "password"
    username: str
    password: str  # In production: use proper auth (OIDC, API key, etc.)

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = JWT_EXPIRY_HOURS * 3600

class ChatCompletionRequest(BaseModel):
    model: str
    messages: List[Dict[str, Any]]
    stream: bool = False
    stream_options: Optional[Dict[str, bool]] = None
    max_tokens: Optional[int] = None
    max_completion_tokens: Optional[int] = None
    temperature: Optional[float] = None
    top_p: Optional[float] = None
    top_k: Optional[int] = None
    min_p: Optional[float] = None
    seed: Optional[int] = None
    stop: Optional[List[str]] = None
    frequency_penalty: Optional[float] = None
    presence_penalty: Optional[float] = None
    repetition_penalty: Optional[float] = None
    tools: Optional[List[Dict]] = None
    tool_choice: Optional[Any] = None
    parallel_tool_calls: Optional[bool] = None
    response_format: Optional[Dict] = None
    logprobs: Optional[bool] = None
    top_logprobs: Optional[int] = None
    n: Optional[int] = 1
    reasoning_effort: Optional[str] = None
    chat_template_kwargs: Optional[Dict] = None
    prompt_cache_key: Optional[str] = None

# ─── Rate Limiting ────────────────────────────────────────────────

def check_rate_limit(user: UserConfig) -> tuple[bool, Optional[str]]:
    """Check RPM and TPM limits. Returns (allowed, error_message)"""
    now = time.time()
    minute_ago = now - 60

    # Clean old entries
    if user.user_id in request_counts:
        request_counts[user.user_id] = [t for t in request_counts[user.user_id] if t > minute_ago]
    if user.user_id in token_counts:
        token_counts[user.user_id] = [(t, tok) for t, tok in token_counts[user.user_id] if t > minute_ago]

    # Check RPM
    current_rpm = len(request_counts.get(user.user_id, []))
    if current_rpm >= user.rate_limit_rpm:
        return False, f"Rate limit exceeded: {current_rpm}/{user.rate_limit_rpm} RPM"

    # Check TPM (estimated from max_tokens or default)
    # Actual tokens counted after request
    current_tpm = sum(tok for _, tok in token_counts.get(user.user_id, []))
    if current_tpm >= user.rate_limit_tpm:
        return False, f"Token rate limit exceeded: {current_tpm}/{user.rate_limit_tpm} TPM"

    # Check concurrent
    current_concurrent = active_requests.get(user.user_id, 0)
    if current_concurrent >= user.max_concurrent_requests:
        return False, f"Concurrent limit exceeded: {current_concurrent}/{user.max_concurrent_requests}"

    return True, None

def record_request(user_id: str, estimated_tokens: int = 0):
    """Record request for rate limiting"""
    now = time.time()
    request_counts.setdefault(user_id, []).append(now)
    if estimated_tokens > 0:
        token_counts.setdefault(user_id, []).append((now, estimated_tokens))

def record_completion(user_id: str, actual_tokens: int):
    """Update with actual token count"""
    # Replace last estimate with actual
    if user_id in token_counts and token_counts[user_id]:
        timestamp, _ = token_counts[user_id][-1]
        token_counts[user_id][-1] = (timestamp, actual_tokens)

# ─── Authentication ───────────────────────────────────────────────

def create_access_token(user_id: str) -> str:
    """Create JWT for user"""
    payload = {
        "sub": user_id,
        "iat": datetime.utcnow(),
        "exp": datetime.utcnow() + timedelta(hours=JWT_EXPIRY_HOURS),
        "type": "access"
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

def verify_token(token: str) -> Optional[str]:
    """Verify JWT and return user_id"""
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload.get("sub")
    except jwt.PyJWTError:
        return None

async def get_current_user(authorization: str = Header(None)) -> UserConfig:
    """FastAPI dependency for authenticated user"""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")

    token = authorization[7:]
    user_id = verify_token(token)

    if not user_id or user_id not in USERS:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    return USERS[user_id]

# ─── Lifespan ─────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    logger.info("Starting Unquant Proxy for Open WebUI")
    # Initialize shared HTTP client for connection pooling
    app.state.http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(300.0),  # 5 min for long generations
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20)
    )
    yield
    # Shutdown
    await app.state.http_client.aclose()
    logger.info("Proxy shutdown complete")

# ─── App ──────────────────────────────────────────────────────────

app = FastAPI(
    title="Unquant Proxy for Open WebUI",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)

# ─── Routes ───────────────────────────────────────────────────────

@app.post("/auth/token", response_model=TokenResponse)
async def login(request: TokenRequest):
    """Issue JWT for user (demo: username/password)"""
    # In production: integrate with your auth system (OIDC, LDAP, etc.)
    user = None
    for u in USERS.values():
        if u.email == request.username:
            user = u
            break

    if not user:
        raise HTTPException(401, "Invalid credentials")

    # Demo: accept any password (replace with real verification)
    token = create_access_token(user.user_id)
    audit_log("token_issued", user.user_id, email=user.email)
    return TokenResponse(access_token=token)

@app.get("/v1/models")
async def list_models(user: UserConfig = Depends(get_current_user)):
    """Proxy model list (filtered by user's allowed models)"""
    audit_log("models_listed", user.user_id)

    try:
        client = AsyncOpenAI(
            base_url=UNQUANT_BASE_URL,
            api_key=user.unquant_api_key,
            http_client=app.state.http_client
        )
        models = await client.models.list()
        # Filter to user's allowed models
        filtered = [m for m in models.data if m.id in user.allowed_models]
        return {"object": "list", "data": filtered}
    except Exception as e:
        logger.error(f"Models list failed: {e}")
        raise HTTPException(502, "Upstream error")

@app.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    body: ChatCompletionRequest,
    user: UserConfig = Depends(get_current_user)
):
    """Proxy chat completions with policy enforcement"""
    request_id = f"req_{uuid.uuid4().hex[:12]}"
    start_time = time.time()

    # 1. Validate model
    if body.model not in user.allowed_models:
        audit_log("model_denied", user.user_id, model=body.model, request_id=request_id)
        raise HTTPException(403, f"Model '{body.model}' not allowed for your tier")

    # 2. Validate token limits
    max_tokens = body.max_tokens or body.max_completion_tokens or user.max_tokens_per_request
    if max_tokens > user.max_tokens_per_request:
        max_tokens = user.max_tokens_per_request

    # 3. Check rate limits
    allowed, error = check_rate_limit(user)
    if not allowed:
        audit_log("rate_limited", user.user_id, error=error, request_id=request_id)
        raise HTTPException(429, error)

    # 4. Check concurrent
    active_requests[user.user_id] = active_requests.get(user.user_id, 0) + 1

    # 5. Record request (estimate tokens)
    estimated_input = sum(len(str(m.get("content", ""))) for m in body.messages) // 4
    record_request(user.user_id, estimated_input)

    audit_log("request_started", user.user_id,
              model=body.model, stream=body.stream,
              est_input_tokens=estimated_input, request_id=request_id)

    try:
        # Create user-specific client
        client = AsyncOpenAI(
            base_url=UNQUANT_BASE_URL,
            api_key=user.unquant_api_key,
            http_client=app.state.http_client
        )

        # Prepare request
        req_dict = body.model_dump(exclude_none=True)
        req_dict["max_tokens"] = max_tokens

        if body.stream:
            # Streaming response
            async def stream_generator():
                try:
                    stream = await client.chat.completions.create(**req_dict, stream=True)
                    total_tokens = 0
                    async for chunk in stream:
                        # Track usage if included
                        if chunk.usage:
                            total_tokens = chunk.usage.total_tokens
                        yield f"data: {chunk.model_dump_json(exclude_none=True)}\n\n"
                    yield "data: [DONE]\n\n"

                    # Record actual usage
                    if total_tokens > 0:
                        record_completion(user.user_id, total_tokens)
                    record_request(user.user_id, total_tokens - estimated_input)

                except Exception as e:
                    logger.error(f"[{request_id}] Stream error: {e}")
                    yield f"data: {json.dumps({'error': str(e)})}\n\n"
                finally:
                    active_requests[user.user_id] -= 1
                    duration = time.time() - start_time
                    audit_log("request_completed", user.user_id,
                              duration_ms=int(duration * 1000),
                              tokens=total_tokens, request_id=request_id)

            return StreamingResponse(
                stream_generator(),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "X-Request-ID": request_id,
                }
            )
        else:
            # Non-streaming response
            response = await client.chat.completions.create(**req_dict)

            # Record usage
            total_tokens = 0
            if response.usage:
                total_tokens = response.usage.total_tokens
                record_completion(user.user_id, total_tokens)
            record_request(user.user_id, total_tokens - estimated_input)

            active_requests[user.user_id] -= 1
            duration = time.time() - start_time
            audit_log("request_completed", user.user_id,
                      duration_ms=int(duration * 1000),
                      tokens=total_tokens, request_id=request_id)

            return response.model_dump()

    except Exception as e:
        active_requests[user.user_id] = max(0, active_requests.get(user.user_id, 1) - 1)
        duration = time.time() - start_time
        logger.error(f"[{request_id}] Request failed: {e}")
        audit_log("request_failed", user.user_id,
                  duration_ms=int(duration * 1000),
                  error=str(e), request_id=request_id)
        raise HTTPException(502, f"Upstream error: {str(e)}")

@app.get("/health")
async def health():
    return {"status": "ok", "service": "unquant-openwebui-proxy", "users": len(USERS)}

@app.get("/admin/stats")
async def admin_stats(user: UserConfig = Depends(get_current_user)):
    """Admin endpoint: view stats (restrict to admin users in production)"""
    if user.user_id != "user_001":  # Demo: only first user is admin
        raise HTTPException(403, "Admin only")

    return {
        "users": {uid: {
            "email": u.email,
            "tier": u.tier,
            "active_requests": active_requests.get(uid, 0),
            "rpm_used": len(request_counts.get(uid, [])),
            "tpm_used": sum(tok for _, tok in token_counts.get(uid, [])),
        } for uid, u in USERS.items()},
        "uptime_seconds": time.time() - app.state.start_time if hasattr(app.state, 'start_time') else 0,
    }

# ─── Main ─────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    app.state.start_time = time.time()
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")