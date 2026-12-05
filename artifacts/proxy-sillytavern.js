#!/usr/bin/env node
/**
 * SillyTavern → Unquant Local Proxy
 *
 * Keeps API key off-browser. Run locally, point SillyTavern to http://localhost:3000/v1
 *
 * Usage:
 *   1. npm install express node-fetch cors csurf helmet
 *   2. UNQUANT_API_KEY=sk-... node proxy-sillytavern.js
 *   3. In SillyTavern: Base URL = http://localhost:3000/v1, API Key = "dummy"
 */

const express = require('express');
const fetch = require('node-fetch');
const cors = require('cors');
const csrf = require('csurf');
const helmet = require('helmet');
const cookieParser = require('cookie-parser');

const app = express();
const PORT = process.env.PORT || 3000;
const UNQUANT_API_KEY = process.env.UNQUANT_API_KEY;
const UNQUANT_BASE_URL = 'https://api.unquant.io';

if (!UNQUANT_API_KEY) {
  console.error('ERROR: UNQUANT_API_KEY environment variable required');
  process.exit(1);
}

// Security headers
app.use(helmet({
  contentSecurityPolicy: {
    directives: {
      defaultSrc: ["'self'"],
      connectSrc: ["'self'", 'https://api.unquant.io'],
    },
  },
}));

// CORS for SillyTavern (typically runs on localhost:8080 or file://)
const allowedOrigins = [
  'http://localhost:8080',
  'http://127.0.0.1:8080',
  'tauri://localhost',
];
app.use(cors({
  origin: (origin, callback) => {
    if (!origin || allowedOrigins.includes(origin)) {
      callback(null, true);
    } else {
      callback(new Error('Not allowed by CORS'));
    }
  },
  credentials: true,
  methods: ['GET', 'POST', 'OPTIONS'],
  allowedHeaders: ['Content-Type', 'Authorization'],
}));

// csurf with cookie tokens requires cookie-parser
app.use(cookieParser());

// CSRF protection
const csrfProtection = csrf({
  cookie: {
    httpOnly: true,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'strict',
  },
});
// SillyTavern API clients don't send CSRF tokens — apply CSRF only to
// browser-facing routes, not the proxied /v1/* API paths.
app.use((req, res, next) => (req.path.startsWith('/v1/') ? next() : csrfProtection(req, res, next)));

app.use(express.json({ limit: '50mb' })); // Large requests (base64 images)

// Health check
app.get('/health', (req, res) => {
  res.json({ status: 'ok', service: 'unquant-proxy', upstream: UNQUANT_BASE_URL });
});

// CSRF token endpoint for clients
app.get('/csrf-token', (req, res) => {
  res.json({ csrfToken: req.csrfToken() });
});

// Proxy all /v1/* paths
app.all('/v1/*', async (req, res) => {
  const startTime = Date.now();
  const requestId = `req_${Date.now()}_${Math.random().toString(36).slice(2)}`;

  try {
    // Build upstream request
    const upstreamUrl = `${UNQUANT_BASE_URL}${req.originalUrl}`;

    // Filter headers: remove host, inject auth
    const headers = {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${UNQUANT_API_KEY}`,
      'X-Request-ID': requestId,
      'X-Forwarded-For': req.ip || req.connection.remoteAddress,
    };

    // Forward relevant headers (preserve streaming, etc.) - use allowlist to prevent prototype pollution
    const forwardedHeaders = ['accept', 'cache-control', 'if-none-match'];
    for (const h of forwardedHeaders) {
      const value = req.headers[h];
      if (typeof value === 'string') {
        headers[h] = value;
      }
    }

    // Handle streaming responses
    const isStreaming = req.body?.stream === true;

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 300000); // 5 min timeout

    const response = await fetch(upstreamUrl, {
      method: req.method,
      headers,
      body: req.method !== 'GET' ? JSON.stringify(req.body) : undefined,
      signal: controller.signal,
      // Don't follow redirects automatically
      redirect: 'manual'
    });

    clearTimeout(timeout);

    // Copy response headers
    response.headers.forEach((value, key) => {
      // Skip hop-by-hop headers
      if (!['connection', 'transfer-encoding', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te', 'trailers', 'upgrade'].includes(key.toLowerCase())) {
        res.setHeader(key, value);
      }
    });

    res.status(response.status);

    if (isStreaming) {
      // Stream response body
      if (!response.body) {
        return res.status(502).json({ error: 'No response body from upstream' });
      }

      // Pipe stream with error handling
      const reader = response.body.getReader();

      try {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          res.write(value);
        }
        res.end();
      } catch (streamError) {
        console.error('[%s] Stream error: %s', requestId, streamError.message);
        if (!res.headersSent) {
          res.status(502).json({ error: 'Stream interrupted' });
        } else {
          res.destroy();
        }
      }
    } else {
      // Buffer and send non-streaming response
      const data = await response.buffer();
      res.setHeader('Content-Type', 'application/json');
      res.send(data);
    }

    const duration = Date.now() - startTime;
    console.log('[%s] %s %s -> %d (%dms)', requestId, req.method, req.originalUrl, response.status, duration);

  } catch (error) {
    const duration = Date.now() - startTime;
    console.error('[%s] %s %s -> ERROR (%dms): %s', requestId, req.method, req.originalUrl, duration, error.message);

    if (!res.headersSent) {
      if (error.name === 'AbortError') {
        res.status(504).json({ error: 'Upstream timeout' });
      } else if (error.code === 'ECONNREFUSED') {
        res.status(503).json({ error: 'Upstream unavailable' });
      } else {
        res.status(502).json({ error: 'Proxy error', detail: error.message });
      }
    }
  }
});

// Graceful shutdown
process.on('SIGTERM', () => {
  console.log('SIGTERM received, shutting down gracefully...');
  process.exit(0);
});

process.on('SIGINT', () => {
  console.log('SIGINT received, shutting down gracefully...');
  process.exit(0);
});

app.listen(PORT, () => {
  console.log('Unquant Proxy running on http://localhost:%d', PORT);
  console.log('Upstream: %s', UNQUANT_BASE_URL);
  console.log('SillyTavern config: Base URL = http://localhost:%d/v1, API Key = "dummy"', PORT);
  console.log('Health: http://localhost:%d/health', PORT);
});