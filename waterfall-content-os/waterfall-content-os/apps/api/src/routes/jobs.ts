import type { FastifyInstance } from 'fastify';
import { pool } from '../db.js';
import { v4 as uuidv4 } from 'uuid';

export async function jobRoutes(app: FastifyInstance) {
  app.get('/', async () => {
    const { rows } = await pool.query(`SELECT * FROM jobs ORDER BY created_at DESC LIMIT 100`);
    return rows;
  });

  app.get('/:jobId', async (req) => {
    const { jobId } = req.params as { jobId: string };
    const job = await pool.query(`SELECT * FROM jobs WHERE id::text = $1 OR thread_id = $1`, [jobId]);
    const fieldValues = await pool.query(`SELECT * FROM field_values WHERE job_id = (SELECT id FROM jobs WHERE id::text = $1 OR thread_id = $1) ORDER BY started_at NULLS LAST, completed_at NULLS LAST`, [jobId]);
    const context = await pool.query(`SELECT * FROM runtime_context WHERE job_id = (SELECT id FROM jobs WHERE id::text = $1 OR thread_id = $1) ORDER BY context_key`, [jobId]);
    return { job: job.rows[0] ?? null, field_values: fieldValues.rows, runtime_context: context.rows };
  });

  app.get('/:jobId/events', async (req) => {
    const { jobId } = req.params as { jobId: string };
    const { rows } = await pool.query(
      `SELECT * FROM job_events WHERE job_id = (SELECT id FROM jobs WHERE id::text = $1 OR thread_id = $1) ORDER BY created_at DESC`,
      [jobId]
    );
    return rows;
  });

  app.post('/', async (req, reply) => {
    const body = req.body as Record<string, any>;
    const id = uuidv4();
    const threadId = id;
    const contentType = String(body.content_type || 'local_service');
    await pool.query(`INSERT INTO jobs (id, thread_id, content_type, entity, location, service, status, input_payload_json) VALUES ($1,$2,$3,$4,$5,$6,'pending',$7)`, [
      id,
      threadId,
      contentType,
      body.keyword || null,
      body.location || null,
      body.service || null,
      JSON.stringify(body)
    ]);

    const seedEntries = new Map<string, any>();
    for (const [key, value] of Object.entries(body)) {
      if (value === undefined || value === null) continue;
      if (key === 'content_type' || key === 'service') continue;
      seedEntries.set(key, value);
    }
    if (body.persona_bio !== undefined && body.persona_bio !== null && !seedEntries.has('persona_profile')) {
      seedEntries.set('persona_profile', body.persona_bio);
    }
    if (!seedEntries.has('site_base_url')) {
      seedEntries.set('site_base_url', process.env.SITE_BASE_URL || 'https://example.com');
    }

    const { rows: inputFields } = await pool.query(
      `SELECT field_id, field_name
       FROM (
         SELECT DISTINCT ON (field_id) *
         FROM field_library
         WHERE is_active = true AND valid_to IS NULL AND field_mode = 'input'
         ORDER BY field_id, valid_from DESC
       ) current_fields`
    );

    for (const field of inputFields) {
      const fieldName = String(field.field_name || '').trim();
      if (fieldName && seedEntries.has(fieldName) && !seedEntries.has(field.field_id)) {
        seedEntries.set(field.field_id, seedEntries.get(fieldName));
      }
    }

    for (const [key, value] of seedEntries.entries()) {
      await pool.query(`INSERT INTO runtime_context (job_id, context_key, context_value) VALUES ($1,$2,$3) ON CONFLICT (job_id, context_key) DO UPDATE SET context_value = EXCLUDED.context_value, updated_at = now()`, [id, key, JSON.stringify(value)]);
    }

    reply.code(201);
    return { job_id: id, thread_id: threadId, status: 'pending' };
  });

  app.post('/:jobId/pause', async (req) => {
    const { jobId } = req.params as { jobId: string };
    await pool.query(`UPDATE jobs SET status = 'paused', updated_at = now() WHERE id::text = $1 OR thread_id = $1`, [jobId]);
    return { ok: true, status: 'paused' };
  });

  app.post('/:jobId/resume', async (req) => {
    const { jobId } = req.params as { jobId: string };
    await pool.query(`UPDATE jobs SET status = 'pending', updated_at = now() WHERE id::text = $1 OR thread_id = $1`, [jobId]);
    return { ok: true, status: 'pending' };
  });

  app.post('/:jobId/retry', async (req) => {
    const { jobId } = req.params as { jobId: string };
    const { rows: inputFields } = await pool.query(
      `SELECT field_id, field_name
       FROM (
         SELECT DISTINCT ON (field_id) *
         FROM field_library
         WHERE is_active = true AND valid_to IS NULL AND field_mode = 'input'
         ORDER BY field_id, valid_from DESC
       ) current_fields`
    );
    const preserveKeys = new Set<string>(['persona_bio']);
    for (const field of inputFields) {
      if (field.field_id) preserveKeys.add(String(field.field_id));
      if (field.field_name) preserveKeys.add(String(field.field_name));
    }
    await pool.query(`DELETE FROM field_values WHERE job_id = (SELECT id FROM jobs WHERE id::text = $1 OR thread_id = $1)`, [jobId]);
    await pool.query(
      `DELETE FROM runtime_context
       WHERE job_id = (SELECT id FROM jobs WHERE id::text = $1 OR thread_id = $1)
       AND NOT (context_key = ANY($2::text[]))`,
      [jobId, Array.from(preserveKeys)]
    );
    await pool.query(`UPDATE jobs SET status = 'pending', updated_at = now() WHERE id::text = $1 OR thread_id = $1`, [jobId]);
    return { ok: true, status: 'pending' };
  });
}
