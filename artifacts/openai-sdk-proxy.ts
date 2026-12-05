/**
 * OpenAI SDK → Unquant Proxy Examples
 *
 * Server-side proxy patterns for Next.js, Express, Fastify, Hono
 * Keeps API key off client, adds auth/rate-limiting/policy enforcement
 *
 * Usage:
 *   1. npm install openai (and framework deps)
 *   2. Set UNQUANT_API_KEY in server env
 *   3. Deploy proxy
 *   4. Client points to proxy URL with THEIR credentials
 */

// ─── Common Types ────────────────────────────────────────────────

interface ProxyConfig {
  upstreamBaseUrl: string;
  apiKey: string;
  allowedModels: Set<string>;
  maxTokensPerRequest: number;
}

interface UserContext {
  userId: string;
  tier: string;
  allowedModels: Set<string>;
  rateLimit: { rpm: number; tpm: number; concurrent: number };
}

// ─── 1. Next.js App Router (app/api/unquant/[...slug]/route.ts) ───

// app/api/unquant/[...slug]/route.ts
import { NextRequest, NextResponse } from 'next/server';
import OpenAI from 'openai';

const config: ProxyConfig = {
  upstreamBaseUrl: 'https://api.unquant.io/v1',
  apiKey: process.env.UNQUANT_API_KEY!,
  allowedModels: new Set([
    'glm-5.3-flash',
    'qwen-3.8-flash-next',
    'deepseek-v4.1-flash-1017'
  ]),
  maxTokensPerRequest: 262144,
};

const client = new OpenAI({
  baseURL: config.upstreamBaseUrl,
  apiKey: config.apiKey,
});

// Simple in-memory rate limit (use Redis in production)
const rateLimits = new Map<string, { count: number; resetAt: number }>();

function checkRateLimit(userId: string): boolean {
  const now = Date.now();
  const limit = rateLimits.get(userId);

  if (!limit || now > limit.resetAt) {
    rateLimits.set(userId, { count: 1, resetAt: now + 60_000 });
    return true;
  }

  if (limit.count >= 60) { // 60 RPM default
    return false;
  }

  limit.count++;
  return true;
}

async function getUserFromRequest(req: NextRequest): Promise<UserContext | null> {
  // Implement your auth: JWT, session, API key, etc.
  const auth = req.headers.get('authorization');
  if (!auth?.startsWith('Bearer ')) return null;

  const token = auth.slice(7);
  // Verify JWT, lookup user, return context
  // This is a placeholder - implement your auth logic
  return {
    userId: 'user_123',
    tier: 'pro',
    allowedModels: config.allowedModels,
    rateLimit: { rpm: 120, tpm: 200000, concurrent: 8 }
  };
}

export async function POST(
  req: NextRequest,
  { params }: { params: { slug: string[] } }
) {
  const user = await getUserFromRequest(req);
  if (!user) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });
  }

  if (!checkRateLimit(user.userId)) {
    return NextResponse.json(
      { error: 'Rate limit exceeded' },
      { status: 429, headers: { 'Retry-After': '60' } }
    );
  }

  try {
    const body = await req.json();

    // Validate model
    const model = body.model;
    if (!user.allowedModels.has(model)) {
      return NextResponse.json(
        { error: `Model '${model}' not allowed for your tier` },
        { status: 403 }
      );
    }

    // Enforce token limits
    if (body.max_tokens && body.max_tokens > config.maxTokensPerRequest) {
      body.max_tokens = config.maxTokensPerRequest;
    }

    // Forward to Unquant
    const response = await client.chat.completions.create(body);

    return NextResponse.json(response);
  } catch (error: any) {
    console.error('Proxy error:', error);
    return NextResponse.json(
      { error: 'Upstream error', detail: error.message },
      { status: 502 }
    );
  }
}

// Also handle GET /v1/models
export async function GET(req: NextRequest) {
  const user = await getUserFromRequest(req);
  if (!user) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });
  }

  try {
    const models = await client.models.list();
    const filtered = models.data.filter(m => user.allowedModels.has(m.id));
    return NextResponse.json({ object: 'list', data: filtered });
  } catch (error: any) {
    return NextResponse.json(
      { error: 'Upstream error', detail: error.message },
      { status: 502 }
    );
  }
}

// ─── 2. Express.js (proxy-express.ts) ────────────────────────────

// proxy-express.ts
import express, { Request, Response, NextFunction } from 'express';
import OpenAI from 'openai';
import jwt from 'jsonwebtoken';

const app = express();
app.use(express.json({ limit: '50mb' }));

const config: ProxyConfig = {
  upstreamBaseUrl: 'https://api.unquant.io/v1',
  apiKey: process.env.UNQUANT_API_KEY!,
  allowedModels: new Set([
    'glm-5.3-flash',
    'qwen-3.8-flash-next',
    'deepseek-v4.1-flash-1017'
  ]),
  maxTokensPerRequest: 262144,
};

const client = new OpenAI({
  baseURL: config.upstreamBaseUrl,
  apiKey: config.apiKey,
});

// JWT secret for user tokens
const JWT_SECRET = process.env.JWT_SECRET!;

// Rate limiting (use express-rate-limit or Redis in production)
const userRequests = new Map<string, number[]>();

function rateLimitMiddleware(req: Request, res: Response, next: NextFunction) {
  const user = (req as any).user as UserContext;
  const now = Date.now();
  const windowStart = now - 60_000;

  const requests = (userRequests.get(user.userId) || []).filter(t => t > windowStart);

  if (requests.length >= user.rateLimit.rpm) {
    return res.status(429).json({
      error: 'Rate limit exceeded',
      retryAfter: 60
    });
  }

  requests.push(now);
  userRequests.set(user.userId, requests);
  next();
}

// Auth middleware
function authMiddleware(req: Request, res: Response, next: NextFunction) {
  const auth = req.headers.authorization;
  if (!auth?.startsWith('Bearer ')) {
    return res.status(401).json({ error: 'Missing or invalid Authorization header' });
  }

  const token = auth.slice(7);
  try {
    const payload = jwt.verify(token, JWT_SECRET) as any;
    (req as any).user = {
      userId: payload.sub,
      tier: payload.tier || 'standard',
      allowedModels: new Set(payload.allowedModels || Array.from(config.allowedModels)),
      rateLimit: {
        rpm: payload.tier === 'pro' ? 120 : 60,
        tpm: payload.tier === 'pro' ? 200000 : 100000,
        concurrent: payload.tier === 'pro' ? 8 : 4,
      }
    };
    next();
  } catch (e) {
    return res.status(401).json({ error: 'Invalid or expired token' });
  }
}

// Apply middleware
app.use('/v1/*', authMiddleware, rateLimitMiddleware);

// Routes
app.post('/v1/chat/completions', async (req: Request, res: Response) => {
  const user = (req as any).user as UserContext;
  const body = req.body;

  // Validate model
  const model = body.model;
  if (!user.allowedModels.has(model)) {
    return res.status(403).json({
      error: `Model '${model}' not allowed for your tier`
    });
  }

  // Enforce limits
  if (body.max_tokens && body.max_tokens > config.maxTokensPerRequest) {
    body.max_tokens = config.maxTokensPerRequest;
  }

  try {
    if (body.stream) {
      // Streaming response
      res.setHeader('Content-Type', 'text/event-stream');
      res.setHeader('Cache-Control', 'no-cache');
      res.setHeader('Connection', 'keep-alive');

      const stream = await client.chat.completions.create({
        ...body,
        stream: true
      });

      for await (const chunk of stream) {
        res.write(`data: ${JSON.stringify(chunk)}\n\n`);
      }
      res.write('data: [DONE]\n\n');
      res.end();
    } else {
      const response = await client.chat.completions.create(body);
      res.json(response);
    }
  } catch (error: any) {
    console.error('Proxy error:', error);
    res.status(502).json({ error: 'Upstream error', detail: error.message });
  }
});

app.get('/v1/models', async (req: Request, res: Response) => {
  const user = (req as any).user as UserContext;

  try {
    const models = await client.models.list();
    const filtered = models.data.filter(m => user.allowedModels.has(m.id));
    res.json({ object: 'list', data: filtered });
  } catch (error: any) {
    res.status(502).json({ error: 'Upstream error', detail: error.message });
  }
});

// Health check
app.get('/health', (req, res) => {
  res.json({ status: 'ok', service: 'unquant-express-proxy' });
});

// Start server
const PORT = process.env.PORT || 3000;
app.listen(PORT, () => {
  console.log(`🔐 Unquant Express Proxy on http://localhost:${PORT}`);
});

// ─── 3. Fastify (proxy-fastify.ts) ──────────────────────────────

// proxy-fastify.ts
import Fastify from 'fastify';
import OpenAI from 'openai';
import jwt from '@fastify/jwt';

const fastify = Fastify({ logger: true });

const config: ProxyConfig = {
  upstreamBaseUrl: 'https://api.unquant.io/v1',
  apiKey: process.env.UNQUANT_API_KEY!,
  allowedModels: new Set([
    'glm-5.3-flash',
    'qwen-3.8-flash-next',
    'deepseek-v4.1-flash-1017'
  ]),
  maxTokensPerRequest: 262144,
};

const client = new OpenAI({
  baseURL: config.upstreamBaseUrl,
  apiKey: config.apiKey,
});

// Register JWT
await fastify.register(jwt, {
  secret: process.env.JWT_SECRET!
});

// Auth hook
fastify.addHook('preHandler', async (request, reply) => {
  if (request.url.startsWith('/health')) return;

  try {
    await request.jwtVerify();
    const user = request.user as any;
    (request as any).userContext = {
      userId: user.sub,
      tier: user.tier || 'standard',
      allowedModels: new Set(user.allowedModels || Array.from(config.allowedModels)),
      rateLimit: {
        rpm: user.tier === 'pro' ? 120 : 60,
        tpm: user.tier === 'pro' ? 200000 : 100000,
        concurrent: user.tier === 'pro' ? 8 : 4,
      }
    };
  } catch (e) {
    return reply.code(401).send({ error: 'Invalid or expired token' });
  }
});

// Rate limit hook (simplified)
fastify.addHook('preHandler', async (request, reply) => {
  if (request.url.startsWith('/health')) return;
  const user = (request as any).userContext;
  // Implement rate limiting here (use fastify-rate-limit plugin in production)
});

// Routes
fastify.post('/v1/chat/completions', async (request, reply) => {
  const user = (request as any).userContext;
  const body = request.body as any;

  const model = body.model;
  if (!user.allowedModels.has(model)) {
    return reply.code(403).send({
      error: `Model '${model}' not allowed for your tier`
    });
  }

  if (body.max_tokens && body.max_tokens > config.maxTokensPerRequest) {
    body.max_tokens = config.maxTokensPerRequest;
  }

  try {
    if (body.stream) {
      reply.header('Content-Type', 'text/event-stream');
      reply.header('Cache-Control', 'no-cache');
      reply.header('Connection', 'keep-alive');

      const stream = await client.chat.completions.create({
        ...body,
        stream: true
      });

      for await (const chunk of stream) {
        await reply.send(`data: ${JSON.stringify(chunk)}\n\n`);
      }
      await reply.send('data: [DONE]\n\n');
    } else {
      const response = await client.chat.completions.create(body);
      return response;
    }
  } catch (error: any) {
    fastify.log.error(error);
    return reply.code(502).send({ error: 'Upstream error', detail: error.message });
  }
});

fastify.get('/v1/models', async (request, reply) => {
  const user = (request as any).userContext;

  try {
    const models = await client.models.list();
    const filtered = models.data.filter(m => user.allowedModels.has(m.id));
    return { object: 'list', data: filtered };
  } catch (error: any) {
    return reply.code(502).send({ error: 'Upstream error', detail: error.message });
  }
});

fastify.get('/health', async () => ({ status: 'ok', service: 'unquant-fastify-proxy' }));

// Start
const start = async () => {
  try {
    await fastify.listen({ port: parseInt(process.env.PORT || '3000'), host: '0.0.0.0' });
  } catch (err) {
    fastify.log.error(err);
    process.exit(1);
  }
};

start();

// ─── 4. Hono (proxy-hono.ts) ────────────────────────────────────

// proxy-hono.ts
import { Hono } from 'hono';
import { jwt } from 'hono/jwt';
import { cors } from 'hono/cors';
import OpenAI from 'openai';

const app = new Hono();

const config: ProxyConfig = {
  upstreamBaseUrl: 'https://api.unquant.io/v1',
  apiKey: process.env.UNQUANT_API_KEY!,
  allowedModels: new Set([
    'glm-5.3-flash',
    'qwen-3.8-flash-next',
    'deepseek-v4.1-flash-1017'
  ]),
  maxTokensPerRequest: 262144,
};

const client = new OpenAI({
  baseURL: config.upstreamBaseUrl,
  apiKey: config.apiKey,
});

// CORS
app.use('/v1/*', cors({
  origin: ['http://localhost:3000', 'https://yourdomain.com'],
  allowMethods: ['GET', 'POST', 'OPTIONS'],
  allowHeaders: ['Content-Type', 'Authorization'],
  credentials: true,
}));

// JWT Auth
app.use('/v1/*', jwt({
  secret: process.env.JWT_SECRET!,
}));

// Type for user context
type UserContext = {
  userId: string;
  tier: string;
  allowedModels: Set<string>;
  rateLimit: { rpm: number; tpm: number; concurrent: number };
};

// Attach user context
app.use('/v1/*', async (c, next) => {
  const payload = c.get('jwtPayload');
  const user: UserContext = {
    userId: payload.sub,
    tier: payload.tier || 'standard',
    allowedModels: new Set(payload.allowedModels || Array.from(config.allowedModels)),
    rateLimit: {
      rpm: payload.tier === 'pro' ? 120 : 60,
      tpm: payload.tier === 'pro' ? 200000 : 100000,
      concurrent: payload.tier === 'pro' ? 8 : 4,
    }
  };
  c.set('user', user);
  await next();
});

// Rate limiting (simplified)
const requestCounts = new Map<string, number[]>();

app.use('/v1/*', async (c, next) => {
  const user = c.get('user') as UserContext;
  const now = Date.now();
  const windowStart = now - 60_000;

  const requests = (requestCounts.get(user.userId) || []).filter(t => t > windowStart);

  if (requests.length >= user.rateLimit.rpm) {
    return c.json({ error: 'Rate limit exceeded', retryAfter: 60 }, 429);
  }

  requests.push(now);
  requestCounts.set(user.userId, requests);
  await next();
});

// Routes
app.post('/v1/chat/completions', async (c) => {
  const user = c.get('user') as UserContext;
  const body = await c.req.json();

  const model = body.model;
  if (!user.allowedModels.has(model)) {
    return c.json({ error: `Model '${model}' not allowed for your tier` }, 403);
  }

  if (body.max_tokens && body.max_tokens > config.maxTokensPerRequest) {
    body.max_tokens = config.maxTokensPerRequest;
  }

  try {
    if (body.stream) {
      const stream = await client.chat.completions.create({
        ...body,
        stream: true
      });

      return new Response(
        new ReadableStream({
          async start(controller) {
            for await (const chunk of stream) {
              controller.enqueue(`data: ${JSON.stringify(chunk)}\n\n`);
            }
            controller.enqueue('data: [DONE]\n\n');
            controller.close();
          }
        }),
        {
          headers: {
            'Content-Type': 'text/event-stream',
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
          }
        }
      );
    } else {
      const response = await client.chat.completions.create(body);
      return c.json(response);
    }
  } catch (error: any) {
    console.error('Proxy error:', error);
    return c.json({ error: 'Upstream error', detail: error.message }, 502);
  }
});

app.get('/v1/models', async (c) => {
  const user = c.get('user') as UserContext;

  try {
    const models = await client.models.list();
    const filtered = models.data.filter(m => user.allowedModels.has(m.id));
    return c.json({ object: 'list', data: filtered });
  } catch (error: any) {
    return c.json({ error: 'Upstream error', detail: error.message }, 502);
  }
});

app.get('/health', (c) => c.json({ status: 'ok', service: 'unquant-hono-proxy' }));

// Export for Cloudflare Workers, Vercel, etc.
export default app;

// For standalone Node.js:
// import { serve } from '@hono/node-server';
// serve({ fetch: app.fetch, port: 3000 });

// ─── Client Usage (All Proxies) ────────────────────────────────

/*
// Client code (browser or Node.js)
import OpenAI from 'openai';

const client = new OpenAI({
  baseURL: 'http://localhost:3000/v1',  // Your proxy URL
  apiKey: 'user-jwt-token-here',         // User's JWT, not Unquant key!
  dangerouslyAllowBrowser: true          // Only if proxy handles auth
});

// Use normally
const response = await client.chat.completions.create({
  model: 'glm-5.3-flash',
  messages: [{ role: 'user', content: 'Hello!' }],
  stream: true
});

for await (const chunk of response) {
  process.stdout.write(chunk.choices[0]?.delta?.content || '');
}
*/

// ─── Token Issuance Endpoint (Add to any proxy) ────────────────

/*
// POST /auth/token
// Body: { email, password } or { api_key }
// Returns: { access_token, expires_in }

app.post('/auth/token', async (c) => {
  const { email, password } = await c.req.json();

  // Verify credentials against your user DB
  const user = await verifyUser(email, password);
  if (!user) return c.json({ error: 'Invalid credentials' }, 401);

  // Issue JWT
  const token = await sign({
    sub: user.id,
    tier: user.tier,
    allowedModels: user.allowedModels,
    exp: Math.floor(Date.now() / 1000) + 24 * 60 * 60, // 24h
  }, process.env.JWT_SECRET!);

  return c.json({ access_token: token, token_type: 'bearer', expires_in: 86400 });
});
*/