import type { FastifyInstance } from 'fastify';
import { v4 as uuidv4 } from 'uuid';
import { pool } from '../db.js';
import { FieldCompiler } from '@waterfall/field-compiler';

async function getExperiment(experimentId: string) {
  const experiment = await pool.query(`SELECT * FROM experiments WHERE id = $1`, [experimentId]);
  const variants = await pool.query(`SELECT * FROM experiment_variants WHERE experiment_id = $1 ORDER BY variant_name`, [experimentId]);
  const runs = await pool.query(`SELECT * FROM experiment_runs WHERE experiment_id = $1 ORDER BY created_at DESC`, [experimentId]);
  return { experiment: experiment.rows[0] ?? null, variants: variants.rows, runs: runs.rows };
}

async function resolveExperimentTarget(body: Record<string, any>) {
  const baseTargetType = String(body.base_target_type || 'field');
  const baseTargetId = String(body.base_target_id || body.base_field_id || '');
  if (!baseTargetId) {
    throw new Error('base_target_id is required');
  }
  if (baseTargetType === 'field') {
    return {
      base_field_id: baseTargetId,
      base_target_type: 'field',
      base_target_id: baseTargetId
    };
  }
  if (baseTargetType !== 'execution_group') {
    throw new Error(`Unsupported base_target_type: ${baseTargetType}`);
  }
  const { rows } = await pool.query(
    `SELECT * FROM (
       SELECT DISTINCT ON (field_id) *
       FROM field_library
       WHERE is_active = true AND valid_to IS NULL
       ORDER BY field_id, valid_from DESC
     ) current_fields
     ORDER BY waterfall_level, field_id`
  );
  const compiled = FieldCompiler.compileFields(rows);
  const group = FieldCompiler.getExecutionGroups(compiled).find((entry) => entry.group_id === baseTargetId);
  if (!group) {
    throw new Error(`Execution group not found: ${baseTargetId}`);
  }
  return {
    base_field_id: group.leader_field_id,
    base_target_type: 'execution_group',
    base_target_id: baseTargetId
  };
}

export async function experimentRoutes(app: FastifyInstance) {
  app.get('/', async () => {
    const { rows } = await pool.query(`SELECT * FROM experiments ORDER BY created_at DESC LIMIT 100`);
    return rows;
  });

  app.get('/:experimentId', async (req) => {
    const { experimentId } = req.params as { experimentId: string };
    return getExperiment(experimentId);
  });

  app.post('/', async (req) => {
    const body = req.body as Record<string, any>;
    const id = uuidv4();
    const target = await resolveExperimentTarget(body);
    await pool.query(
      `INSERT INTO experiments (id, experiment_name, base_field_id, base_target_type, base_target_id, status) VALUES ($1,$2,$3,$4,$5,'draft')`,
      [id, body.experiment_name, target.base_field_id, target.base_target_type, target.base_target_id]
    );
    return { experiment_id: id, ok: true };
  });

  app.post('/:experimentId/variants', async (req) => {
    const { experimentId } = req.params as { experimentId: string };
    const body = req.body as Record<string, any>;
    const id = uuidv4();
    await pool.query(
      `INSERT INTO experiment_variants (id, experiment_id, variant_name, si_objective, dp_template, model_id, temperature, max_tokens, validation_rule_ids, hard_fail_rule_ids)
       VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)`,
      [
        id,
        experimentId,
        body.variant_name,
        body.si_objective ?? null,
        body.dp_template ?? null,
        body.model_id ?? null,
        body.temperature ?? null,
        body.max_tokens ?? null,
        Array.isArray(body.validation_rule_ids) ? body.validation_rule_ids : [],
        Array.isArray(body.hard_fail_rule_ids) ? body.hard_fail_rule_ids : []
      ]
    );
    return { variant_id: id, ok: true };
  });

  app.post('/:experimentId/launch', async (req) => {
    const { experimentId } = req.params as { experimentId: string };
    const body = (req.body as Record<string, any> | undefined) ?? {};
    const dataset = Array.isArray(body.dataset) && body.dataset.length ? body.dataset : [{ keyword: 'boiler repair', location: 'Kensington, London' }];
    const variants = await pool.query(`SELECT id FROM experiment_variants WHERE experiment_id = $1 ORDER BY variant_name`, [experimentId]);
    const runIds: string[] = [];
    for (const variant of variants.rows) {
      for (const inputPayload of dataset) {
        const runId = uuidv4();
        await pool.query(
          `INSERT INTO experiment_runs (id, experiment_id, variant_id, input_payload_json, status)
           VALUES ($1,$2,$3,$4,'queued')`,
          [runId, experimentId, variant.id, JSON.stringify(inputPayload)]
        );
        runIds.push(runId);
      }
    }
    await pool.query(`UPDATE experiments SET status = 'running' WHERE id = $1`, [experimentId]);
    return { ok: true, run_ids: runIds, queued_runs: runIds.length };
  });

  app.post('/:experimentId/promote-winner', async (req) => {
    const { experimentId } = req.params as { experimentId: string };
    const body = req.body as Record<string, any>;
    const variantId = String(body.variant_id);
    await pool.query(`UPDATE experiment_variants SET is_winner = (id = $2) WHERE experiment_id = $1`, [experimentId, variantId]);
    await pool.query(`UPDATE experiments SET status = 'completed' WHERE id = $1`, [experimentId]);
    return { ok: true, winner_variant_id: variantId };
  });
}
