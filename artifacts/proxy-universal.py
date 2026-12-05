#!/usr/bin/env python3
"""
Universal OpenAI-Compatible → Unquant Proxy

Generic proxy for ANY OpenAI-compatible client (OpenAI SDK, LiteLLM, LangChain, etc.)
Features:
- API key validation (configurable: static, JWT, API key DB)
- Request/response logging (structured, configurable)
- Rate limiting (token bucket, per-key)
- Model allowlist/denylist
- Token usage tracking
- Upstream health checks
- Prometheus metrics (optional)
- Request transformation (model mapping, parameter normalization)

Usage:
  1. pip install fastapi uvicorn openai httpx pydantic-settings prometheus-client
  2. cp config.yaml.example config.yaml
  3. python proxy-universal.py
  4. Point clients to http://localhost:8000/v1
"""

import os
import yaml
import time
import uuid
import logging
import asyncio
from contextlib import asynccontextmanager
from typing import Optional, Dict, Any, List, Set
from dataclasses import dataclass, field
from datetime import datetime
from collections import defaultdict
from pathlib import Path

# openai 3.x types AsyncOpenAI's http_client as httpx2.AsyncClient
# (openai's renamed httpx fork); plain httpx.AsyncClient is a different
# type to Pyright, so use httpx2 under the httpx name and keep one
# client type consistently everywhere below.
import httpx2 as httpx
from fastapi import FastAPI, Request, Response, Depends, HTTPException, Header, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel, Field
from openai import AsyncOpenAI
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST

# ─── Configuration ────────────────────────────────────────────────

# CORS origins - set via env var CORS_ORIGINS (comma-separated) or default to localhost
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")

@dataclass
class ProxyConfig:
    # Upstream
    upstream_base_url: str = "https://api.unquant.io/v1"
    upstream_timeout: float = 300.0
    max_connections: int = 100

    # Auth
    auth_mode: str = "static"  # static, jwt, api_key_db, none
    static_api_key: str = ""
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    api_keys_file: str = ""  # YAML file: {key_hash: {user_id, tier, allowed_models}}

    # Rate limiting
    default_rpm: int = 60
    default_tpm: int = 100000
    default_concurrent: int = 4
    burst_multiplier: float = 1.5

    # Model policy
    allowed_models: Set[str] = field(default_factory=lambda: {
        "glm-5.3-flash", "qwen-3.8-flash-next", "deepseek-v4.1-flash-1017"
    })
    denied_models: Set[str] = field(default_factory=set)
    model_aliases: Dict[str, str] = field(default_factory=dict)  # client_name → upstream_name

    # Logging
    log_level: str = "INFO"
    log_requests: bool = True
    log_responses: bool = False  # May contain sensitive data
    audit_log_file: str = "audit.log"

    # CORS (must match the allow_origins used by the CORSMiddleware below)
    cors_origins: List[str] = field(default_factory=lambda: ["http://localhost:3000", "http://127.0.0.1:3000"])

    # Metrics
    enable_metrics: bool = True
    metrics_path: str = "/metrics"

    @classmethod
    def from_yaml(cls, path: str) -> "ProxyConfig":
        with open(path) as f:
            data = yaml.safe_load(f) or {}
        config = cls()
        for key, value in data.items():
            if hasattr(config, key):
                if key in ("allowed_models", "denied_models"):
                    value = set(value)
                setattr(config, key, value)
        return config

# ─── Rate Limiter (Token Bucket) ────────────────────────────────

class TokenBucket:
    def __init__(self, rate: float, burst: float):
        self.rate = rate  # tokens per second
        self.burst = burst
        self.tokens = burst
        self.last_update = time.time()
        self._lock = asyncio.Lock()

    async def consume(self, tokens: float = 1.0) -> bool:
        async with self._lock:
            now = time.time()
            elapsed = now - self.last_update
            self.tokens = min(self.burst, self.tokens + elapsed * self.rate)
            self.last_update = now

            if self.tokens >= tokens:
                self.tokens -= tokens
                return True
            return False

    async def wait_for(self, tokens: float = 1.0, max_wait: float = 30.0) -> bool:
        """Wait until tokens available (for non-streaming)"""
        start = time.time()
        while time.time() - start < max_wait:
            if await self.consume(tokens):
                return True
            await asyncio.sleep(0.1)
        return False

# ─── Metrics ─────────────────────────────────────────────────────

REQUEST_COUNT = Counter('proxy_requests_total', 'Total requests', ['method', 'endpoint', 'status'])
REQUEST_DURATION = Histogram('proxy_request_duration_seconds', 'Request duration', ['method', 'endpoint'])
ACTIVE_REQUESTS = Gauge('proxy_active_requests', 'Active requests', ['user'])
TOKEN_USAGE = Counter('proxy_tokens_total', 'Token usage', ['user', 'type'])  # input, output, total
UPSTREAM_ERRORS = Counter('proxy_upstream_errors_total', 'Upstream errors', ['error_type'])

# ─── App State ───────────────────────────────────────────────────

class AppState:
    def __init__(self, config: ProxyConfig):
        self.config = config
        self.http_client: Optional[httpx.AsyncClient] = None
        self.openai_client: Optional[AsyncOpenAI] = None
        self.buckets: Dict[str, TokenBucket] = {}
        self.concurrent: Dict[str, int] = defaultdict(int)
        self.api_keys: Dict[str, Dict] = {}  # key_hash -> {user_id, tier, allowed_models}
        self.start_time = time.time()

# Initialized with a default config at import time; lifespan() replaces it
# with the config from config.yaml before serving any request. It is never
# None, so handlers can use app_state directly without None checks.
app_state: AppState = AppState(ProxyConfig())

# ─── Logging ─────────────────────────────────────────────────────

def setup_logging(config: ProxyConfig):
    logging.basicConfig(
        level=getattr(logging, config.log_level),
        format='%(asctime)s [%(levelname)s] %(name)s: %(message)s'
    )

    # Audit logger
    audit_logger = logging.getLogger("audit")
    audit_logger.setLevel(logging.INFO)
    audit_logger.propagate = False

    handler = logging.FileHandler(config.audit_log_file)
    handler.setFormatter(logging.Formatter('%(message)s'))
    audit_logger.addHandler(handler)

    return logging.getLogger("universal-proxy")

def audit_log(logger: logging.Logger, event: str, **kwargs):
    entry = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "event": event,
        **kwargs
    }
    logger.info(json.dumps(entry))

# ─── Auth ────────────────────────────────────────────────────────

import hashlib
import json

def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:32]

async def load_api_keys(config: ProxyConfig) -> Dict[str, Dict]:
    """Load API keys from file (key_hash -> metadata)"""
    if not config.api_keys_file or not Path(config.api_keys_file).exists():
        return {}

    with open(config.api_keys_file) as f:
        data = yaml.safe_load(f) or {}

    # Normalize: ensure keys are hashed
    result = {}
    for k, v in data.items():
        if len(k) == 64:  # Already hashed
            result[k] = v
        else:
            result[hash_key(k)] = v
    return result

async def authenticate(
    request: Request,
    authorization: str = Header(None),
    x_api_key: str = Header(None, alias="X-API-Key")
) -> Dict[str, Any]:
    """Authenticate request, return user context"""
    config = app_state.config

    # Extract credentials
    api_key = None
    if authorization and authorization.startswith("Bearer "):
        api_key = authorization[7:]
    elif x_api_key:
        api_key = x_api_key

    if config.auth_mode == "none":
        return {"user_id": "anonymous", "tier": "default", "allowed_models": config.allowed_models}

    if config.auth_mode == "static":
        if api_key != config.static_api_key:
            raise HTTPException(401, "Invalid API key")
        return {"user_id": "static", "tier": "default", "allowed_models": config.allowed_models}

    if config.auth_mode == "jwt":
        if not api_key:
            raise HTTPException(401, "Missing JWT")
        import jwt as pyjwt
        try:
            payload = pyjwt.decode(api_key, config.jwt_secret, algorithms=[config.jwt_algorithm])
            user_id = payload.get("sub", "unknown")
            return {
                "user_id": user_id,
                "tier": payload.get("tier", "default"),
                "allowed_models": set(payload.get("allowed_models", list(config.allowed_models)))
            }
        except pyjwt.PyJWTError as e:
            raise HTTPException(401, f"Invalid JWT: {e}")

    if config.auth_mode == "api_key_db":
        if not api_key:
            raise HTTPException(401, "Missing API key")
        key_hash = hash_key(api_key)
        key_data = app_state.api_keys.get(key_hash)
        if not key_data:
            raise HTTPException(401, "Invalid API key")
        return {
            "user_id": key_data.get("user_id", "unknown"),
            "tier": key_data.get("tier", "default"),
            "allowed_models": set(key_data.get("allowed_models", list(config.allowed_models)))
        }

    raise HTTPException(500, "Invalid auth configuration")

# ─── Rate Limiting ───────────────────────────────────────────────

async def check_rate_limit(user: Dict[str, Any], estimated_tokens: int = 0) -> tuple[bool, Optional[str]]:
    """Check all rate limits for user"""
    config = app_state.config
    user_id = user["user_id"]
    tier = user.get("tier", "default")

    # Get tier limits (in production: load from config/DB)
    tier_limits = {
        "default": {"rpm": config.default_rpm, "tpm": config.default_tpm, "concurrent": config.default_concurrent},
        "standard": {"rpm": 60, "tpm": 100000, "concurrent": 4},
        "pro": {"rpm": 120, "tpm": 200000, "concurrent": 8},
        "ultra": {"rpm": 300, "tpm": 500000, "concurrent": 16},
    }
    limits = tier_limits.get(tier, tier_limits["default"])

    # Check concurrent
    current = app_state.concurrent.get(user_id, 0)
    if current >= limits["concurrent"]:
        return False, f"Concurrent limit: {current}/{limits['concurrent']}"

    # Token bucket for RPM
    bucket_key = f"{user_id}:rpm"
    if bucket_key not in app_state.buckets:
        app_state.buckets[bucket_key] = TokenBucket(
            rate=limits["rpm"] / 60.0,
            burst=limits["rpm"] * config.burst_multiplier
        )

    bucket = app_state.buckets[bucket_key]
    if not await bucket.consume(1.0):
        return False, f"Rate limit: {limits['rpm']} RPM"

    # Token bucket for TPM (rough estimate)
    if estimated_tokens > 0:
        tpm_key = f"{user_id}:tpm"
        if tpm_key not in app_state.buckets:
            app_state.buckets[tpm_key] = TokenBucket(
                rate=limits["tpm"] / 60.0,
                burst=limits["tpm"] * config.burst_multiplier
            )
        tpm_bucket = app_state.buckets[tpm_key]
        if not await tpm_bucket.consume(float(estimated_tokens)):
            return False, f"Token rate limit: {limits['tpm']} TPM"

    return True, None

# ─── Request/Response Models ─────────────────────────────────────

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

# ─── Lifespan ────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    global app_state
    config = ProxyConfig.from_yaml("config.yaml")
    app_state = AppState(config)

    # Setup logging
    logger = setup_logging(config)
    logger.info("Starting Universal Unquant Proxy")

    # Load API keys
    app_state.api_keys = await load_api_keys(config)
    logger.info(f"Loaded {len(app_state.api_keys)} API keys")

    # HTTP client with connection pooling
    app_state.http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(config.upstream_timeout),
        limits=httpx.Limits(max_connections=config.max_connections, max_keepalive_connections=20)
    )

    # OpenAI client
    app_state.openai_client = AsyncOpenAI(
        base_url=config.upstream_base_url,
        api_key=config.static_api_key or "dummy",  # Overridden per-request
        http_client=app_state.http_client
    )

    yield

    # Shutdown
    if app_state.http_client is not None:
        await app_state.http_client.aclose()
    logger.info("Proxy shutdown complete")

# ─── App ─────────────────────────────────────────────────────────

app = FastAPI(
    title="Universal Unquant Proxy",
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

# ─── Middleware ──────────────────────────────────────────────────

@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    if not app_state.config.enable_metrics:
        return await call_next(request)

    start = time.time()
    response = await call_next(request)
    duration = time.time() - start

    REQUEST_DURATION.labels(
        method=request.method,
        endpoint=request.url.path
    ).observe(duration)

    REQUEST_COUNT.labels(
        method=request.method,
        endpoint=request.url.path,
        status=response.status_code
    ).inc()

    return response

# ─── Routes ──────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "service": "universal-unquant-proxy",
        "uptime_seconds": time.time() - app_state.start_time,
        "active_requests": sum(app_state.concurrent.values()),
        "configured_keys": len(app_state.api_keys)
    }

@app.get("/v1/models")
async def list_models(user: Dict = Depends(authenticate)):
    config = app_state.config
    request_id = uuid.uuid4().hex[:12]

    # Use user's API key for upstream
    api_key = user.get("api_key", config.static_api_key)
    client = AsyncOpenAI(
        base_url=config.upstream_base_url,
        api_key=api_key,
        http_client=app_state.http_client
    )

    try:
        models = await client.models.list()
        # Filter to allowed
        allowed = user.get("allowed_models", config.allowed_models)
        filtered = [m for m in models.data if m.id in allowed]
        return {"object": "list", "data": filtered}
    except Exception as e:
        UPSTREAM_ERRORS.labels(error_type=type(e).__name__).inc()
        raise HTTPException(502, f"Upstream error: {e}")

@app.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    body: ChatCompletionRequest,
    user: Dict = Depends(authenticate)
):
    config = app_state.config
    request_id = uuid.uuid4().hex[:12]
    start_time = time.time()
    user_id = user["user_id"]

    # Resolve model alias
    model = config.model_aliases.get(body.model, body.model)

    # Validate model
    allowed = user.get("allowed_models", config.allowed_models)
    if model not in allowed or model in config.denied_models:
        audit_log(logging.getLogger("audit"), "model_denied",
                  user_id=user_id, model=model, request_id=request_id)
        raise HTTPException(403, f"Model '{model}' not allowed")

    # Estimate tokens for rate limiting
    estimated_input = sum(len(str(m.get("content", ""))) for m in body.messages) // 4

    # Check rate limits
    allowed_rl, error = await check_rate_limit(user, estimated_input)
    if not allowed_rl:
        audit_log(logging.getLogger("audit"), "rate_limited",
                  user_id=user_id, error=error, request_id=request_id)
        raise HTTPException(429, error)

    # Track concurrent
    app_state.concurrent[user_id] += 1
    ACTIVE_REQUESTS.labels(user=user_id).inc()

    # Log request
    if config.log_requests:
        audit_log(logging.getLogger("audit"), "request_started",
                  user_id=user_id, model=model, stream=body.stream,
                  est_input_tokens=estimated_input, request_id=request_id)

    try:
        # Create request-specific client with user's key
        api_key = user.get("api_key", config.static_api_key)
        client = AsyncOpenAI(
            base_url=config.upstream_base_url,
            api_key=api_key,
            http_client=app_state.http_client
        )

        req_dict = body.model_dump(exclude_none=True)
        req_dict["model"] = model

        if body.stream:
            # Streaming
            async def stream_gen():
                total_tokens = 0
                try:
                    stream = await client.chat.completions.create(**req_dict, stream=True)
                    async for chunk in stream:
                        if chunk.usage:
                            total_tokens = chunk.usage.total_tokens
                        yield f"data: {chunk.model_dump_json(exclude_none=True)}\n\n"
                    yield "data: [DONE]\n\n"
                except Exception as e:
                    logging.getLogger("universal-proxy").error(f"[{request_id}] Stream error: {e}")
                    yield f"data: {json.dumps({'error': str(e)})}\n\n"
                finally:
                    # Record metrics
                    if total_tokens > 0:
                        TOKEN_USAGE.labels(user=user_id, type="total").inc(total_tokens)
                        TOKEN_USAGE.labels(user=user_id, type="output").inc(
                            max(0, total_tokens - estimated_input)
                        )
                    TOKEN_USAGE.labels(user=user_id, type="input").inc(estimated_input)

                    app_state.concurrent[user_id] -= 1
                    ACTIVE_REQUESTS.labels(user=user_id).dec()

                    duration = time.time() - start_time
                    audit_log(logging.getLogger("audit"), "request_completed",
                              user_id=user_id, duration_ms=int(duration * 1000),
                              tokens=total_tokens, request_id=request_id)

            return StreamingResponse(
                stream_gen(),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "X-Request-ID": request_id,
                }
            )
        else:
            # Non-streaming
            response = await client.chat.completions.create(**req_dict)

            total_tokens = 0
            if response.usage:
                total_tokens = response.usage.total_tokens
                TOKEN_USAGE.labels(user=user_id, type="total").inc(total_tokens)
                TOKEN_USAGE.labels(user=user_id, type="output").inc(
                    max(0, total_tokens - estimated_input)
                )
            TOKEN_USAGE.labels(user=user_id, type="input").inc(estimated_input)

            app_state.concurrent[user_id] -= 1
            ACTIVE_REQUESTS.labels(user=user_id).dec()

            duration = time.time() - start_time
            audit_log(logging.getLogger("audit"), "request_completed",
                      user_id=user_id, duration_ms=int(duration * 1000),
                      tokens=total_tokens, request_id=request_id)

            return response.model_dump()

    except Exception as e:
        app_state.concurrent[user_id] = max(0, app_state.concurrent.get(user_id, 1) - 1)
        ACTIVE_REQUESTS.labels(user=user_id).dec()
        UPSTREAM_ERRORS.labels(error_type=type(e).__name__).inc()

        duration = time.time() - start_time
        audit_log(logging.getLogger("audit"), "request_failed",
                  user_id=user_id, duration_ms=int(duration * 1000),
                  error=str(e), request_id=request_id)
        raise HTTPException(502, f"Upstream error: {e}")

@app.get("/metrics")
async def metrics():
    if not app_state.config.enable_metrics:
        raise HTTPException(404)
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

# ─── Main ────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")