import { timingSafeEqual } from 'node:crypto';
import Fastify, { type FastifyReply, type FastifyRequest } from 'fastify';
import cors from '@fastify/cors';
import { fieldRoutes } from './routes/fields.js';
import { jobRoutes } from './routes/jobs.js';
import { experimentRoutes } from './routes/experiments.js';
import { registryRoutes } from './routes/registries.js';

const DEFAULT_ALLOWED_ORIGINS = [
  'http://localhost:3000',
  'http://127.0.0.1:3000',
  'http://localhost:5173',
  'http://127.0.0.1:5173',
];

function parseAllowedOrigins(raw: string | undefined): Set<string> {
  if (!raw || !raw.trim()) {
    return new Set(DEFAULT_ALLOWED_ORIGINS);
  }
  const origins = raw
    .split(',')
    .map((origin) => origin.trim())
    .filter((origin) => Boolean(origin) && origin !== '*');
  return new Set(origins.length > 0 ? origins : DEFAULT_ALLOWED_ORIGINS);
}

function tokensMatch(expected: string, provided: string): boolean {
  const expectedBuf = Buffer.from(expected, 'utf8');
  const providedBuf = Buffer.from(provided, 'utf8');
  if (expectedBuf.length !== providedBuf.length) {
    timingSafeEqual(expectedBuf, expectedBuf);
    return false;
  }
  return timingSafeEqual(expectedBuf, providedBuf);
}

export async function buildApp() {
  const app = Fastify({ logger: false });
  const allowedOrigins = parseAllowedOrigins(process.env.ALLOWED_ORIGINS);

  await app.register(cors, {
    origin: (origin, cb) => {
      if (!origin) {
        cb(null, false);
        return;
      }
      cb(null, allowedOrigins.has(origin));
    },
    credentials: false,
    methods: ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'OPTIONS'],
    allowedHeaders: ['Content-Type', 'Authorization'],
  });

  app.addHook('onRequest', async (request: FastifyRequest, reply: FastifyReply) => {
    if (request.method.toUpperCase() === 'OPTIONS') {
      return;
    }

    const path = request.url.split('?')[0];
    if (path === '/health') {
      return;
    }

    const expectedToken =
      process.env.WATERFALL_API_TOKEN?.trim() ||
      process.env.API_AUTH_TOKEN?.trim() ||
      '';
    if (!expectedToken) {
      return reply.code(503).send({ error: 'WATERFALL_API_TOKEN is not configured' });
    }

    const authHeader = request.headers.authorization;
    const match = typeof authHeader === 'string' ? /^Bearer\s+(.+)$/i.exec(authHeader.trim()) : null;
    if (!match) {
      return reply.code(401).send({ error: 'Missing bearer token' });
    }
    const providedToken = match[1].trim();
    if (!providedToken || !tokensMatch(expectedToken, providedToken)) {
      return reply.code(401).send({ error: 'Invalid bearer token' });
    }
  });

  app.get('/health', async () => ({ status: 'ok' }));
  await app.register(fieldRoutes, { prefix: '/api/fields' });
  await app.register(jobRoutes, { prefix: '/api/jobs' });
  await app.register(experimentRoutes, { prefix: '/api/experiments' });
  await app.register(registryRoutes, { prefix: '/api/registries' });

  return app;
}
